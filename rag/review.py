"""Offline review gate: python -m rag.review [candidate-json-file].

No data is ingested, approved or persisted by this command.
"""
import argparse
import json
from pathlib import Path

from rag.manifest import manifest_digest, load_manifest
from rag.vector import ROOT, load_seed


def review(path):
    try:
        documents = load_seed(Path(path))
    except (ValueError, OSError, TypeError):
        # Do not echo untrusted text, parser exception snippets or private paths.
        return {"accepted": False, "code": "REVIEW_REQUIRED_OR_INVALID_INPUT",
                "message": "Candidate does not match the reviewed corpus or failed input checks"}
    manifest = load_manifest()
    return {"accepted": True, "corpus_version": manifest.corpus_version,
            "document_count": len(documents), "manifest_sha256": manifest_digest(manifest),
            "message": "Matches the existing development baseline; no new approval was granted"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path, default=ROOT / "datasets/knowledge_seed.json")
    args = parser.parse_args()
    result = review(args.candidate)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["accepted"] else 1)


if __name__ == "__main__":
    main()
