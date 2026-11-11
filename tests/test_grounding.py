from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from rag.contracts import Evidence
from evaluation.grounding import Claim, Citation, GroundingSubmission, diagnose
from evaluation.grounding import SupportReview, SupportAssessment, score_review


def submission(text="Passwords can be guessed.", citations=None):
    evidence = Evidence(evidence_id="ev-1", source_type="mitre", source_ref="T1110",
        text_excerpt="Passwords can be guessed.", score=.9, retrieved_at=datetime.now(timezone.utc))
    return GroundingSubmission(submission_id="test", evidence=[evidence], claims=[
        Claim(claim_id="claim-1", text=text, citations=citations if citations is not None else [
            Citation(evidence_id="ev-1", quote="Passwords can be guessed.")])])


def test_exact_quote_is_not_reported_as_semantic_faithfulness():
    result = diagnose(submission(text="Passwords can NEVER be guessed."))
    assert result["exact_quote_rate"] == 1
    assert result["semantic_faithfulness"] == "not_evaluated"
    assert result["claims"][0]["semantic_support"] == "not_evaluated"


def test_unknown_evidence_id_and_fabricated_quote_are_rejected():
    for citation in (Citation(evidence_id="fake", quote="Passwords can be guessed."),
                     Citation(evidence_id="ev-1", quote="A fabricated quote")):
        result = diagnose(submission(citations=[citation]))
        assert result["exact_quote_rate"] == 0
        assert result["quoted_evidence_coverage"] == 0


def test_no_citations_has_undefined_citation_rates_not_fake_perfect_score():
    result = diagnose(submission(citations=[]))
    assert result["valid_citation_id_rate"] is None
    assert result["exact_quote_rate"] is None
    assert result["quoted_evidence_coverage"] == 0


def test_duplicate_ids_make_evaluation_ambiguous():
    data = submission().model_dump(mode="json")
    data["evidence"].append(data["evidence"][0])
    import json
    with pytest.raises(ValidationError):
        GroundingSubmission.model_validate_json(json.dumps(data))


def test_manual_review_is_explicitly_an_aggregation_not_verified_truth():
    review = SupportReview(submission_id="test", assessments=[SupportAssessment(
        claim_id="claim-1", assessor_id="test-reviewer", assessment="uncertain", rationale="Insufficient context")])
    result = score_review(submission(), review)
    assert result["counts"]["uncertain"] == 1
    assert result["reviewer_assessed_support_rate"] == 0
    assert result["independent_review_verified"] is False


def test_reviews_cannot_skip_duplicate_or_invent_claims():
    row = SupportAssessment(claim_id="claim-1", assessor_id="test-reviewer", assessment="supported", rationale="Test judgment")
    for rows in ([row, row], [row.model_copy(update={"claim_id": "other"})]):
        with pytest.raises(ValueError, match="exactly"):
            score_review(submission(), SupportReview(submission_id="test", assessments=rows))


def test_unfilled_review_template_cannot_generate_a_score():
    from pathlib import Path
    with pytest.raises(ValidationError):
        SupportReview.model_validate_json(Path("evaluation/fixtures/grounding_review_template.json").read_text())


def test_blank_quotes_and_duplicate_citations_cannot_inflate_metrics():
    with pytest.raises(ValidationError):
        Citation(evidence_id="ev-1", quote="   ")
    citation = Citation(evidence_id="ev-1", quote="Passwords can be guessed.")
    with pytest.raises(ValidationError, match="inflate"):
        submission(citations=[citation, citation])
