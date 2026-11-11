"""Citation/quotation diagnostics, NOT automatic semantic faithfulness scoring."""
import argparse
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
from rag.contracts import Evidence


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evidence_id: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=16000)

    @field_validator("quote")
    @classmethod
    def meaningful_quote(cls, value):
        if not value.strip():
            raise ValueError("Citation quote cannot be blank")
        return value


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claim_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=16000)
    citations: list[Citation] = Field(max_length=50)


class GroundingSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    submission_id: str = Field(min_length=1, max_length=200)
    evidence: list[Evidence] = Field(max_length=50)
    claims: list[Claim] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_ids(self):
        for rows, key in ((self.evidence, "evidence_id"), (self.claims, "claim_id")):
            ids = [getattr(row, key) for row in rows]
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate IDs make grounding ambiguous")
        for claim in self.claims:
            citations = [(citation.evidence_id, citation.quote) for citation in claim.citations]
            if len(citations) != len(set(citations)):
                raise ValueError("Duplicate citations would inflate diagnostic rates")
        return self


class SupportAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    claim_id: str = Field(min_length=1, max_length=200)
    assessor_id: str = Field(min_length=1, max_length=200)
    assessment: Literal["supported", "unsupported", "uncertain"]
    rationale: str = Field(min_length=1, max_length=2000)

    @field_validator("assessor_id", "rationale")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("Reviewer identity and rationale cannot be blank")
        return value


class SupportReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    submission_id: str
    assessments: list[SupportAssessment] = Field(min_length=1, max_length=100)


def score_review(submission, review):
    expected = {claim.claim_id for claim in submission.claims}
    actual = [row.claim_id for row in review.assessments]
    if (review.submission_id != submission.submission_id or set(actual) != expected or
        len(actual) != len(expected)):
        raise ValueError("Review must assess exactly the claims in this submission")
    counts = {label: sum(row.assessment == label for row in review.assessments)
              for label in ("supported", "unsupported", "uncertain")}
    return {"method": "supplied_reviewer_labels", "counts": counts,
            "reviewer_assessed_support_rate": counts["supported"] / len(expected),
            "independent_review_verified": False,
            "warning": "This aggregates supplied judgments; reviewer identity/independence and correctness are not automatically verified."}


def diagnose(submission):
    evidence = {row.evidence_id: row for row in submission.evidence}
    rows = []
    for claim in submission.claims:
        citations = []
        for citation in claim.citations:
            source = evidence.get(citation.evidence_id)
            citations.append({"evidence_id": citation.evidence_id,
                "evidence_id_valid": source is not None,
                "quote_present_exactly": source is not None and citation.quote in source.text_excerpt})
        rows.append({"claim_id": claim.claim_id, "citations": citations,
                     "has_valid_exact_quote": any(c["quote_present_exactly"] for c in citations),
                     "semantic_support": "not_evaluated"})
    all_citations = [citation for row in rows for citation in row["citations"]]
    return {"submission_id": submission.submission_id,
        "diagnostic_version": "1.0", "claims": rows,
        "citation_count": len(all_citations),
        "valid_citation_id_rate": sum(c["evidence_id_valid"] for c in all_citations) / len(all_citations) if all_citations else None,
        "exact_quote_rate": sum(c["quote_present_exactly"] for c in all_citations) / len(all_citations) if all_citations else None,
        "quoted_evidence_coverage": sum(row["has_valid_exact_quote"] for row in rows) / len(rows),
        "semantic_faithfulness": "not_evaluated",
        "evidence_authenticity": "not_evaluated_by_this_diagnostic",
        "warning": "A real citation or verbatim quote does not establish that evidence supports the claim. Independent semantic review is required."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--review-template", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    if args.submission.stat().st_size > 2_000_000:
        raise ValueError("Submission too large")
    submission = GroundingSubmission.model_validate_json(args.submission.read_text(encoding="utf-8"))
    report = diagnose(submission)
    if args.review:
        if args.review.stat().st_size > 500_000:
            raise ValueError("Review too large")
        review = SupportReview.model_validate_json(args.review.read_text(encoding="utf-8"))
        report["reviewer_assessment"] = score_review(submission, review)
        report["semantic_faithfulness"] = "reviewer_labels_supplied_not_independently_verified"
    if args.review_template:
        args.review_template.parent.mkdir(parents=True, exist_ok=True)
        template = {"submission_id": submission.submission_id,
                    "assessments": [{"claim_id": claim.claim_id, "assessor_id": None,
                                     "assessment": None, "rationale": None} for claim in submission.claims]}
        args.review_template.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
    text = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
