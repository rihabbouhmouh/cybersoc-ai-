"""Local commands: python -m rag.cli ingest | query 'text' | evaluate."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from rag.contracts import RetrievalRequest
from rag.service import retrieve


def query(text, top_k):
    return retrieve(RetrievalRequest(
        correlation_id=str(uuid4()), request_id=str(uuid4()), incident_id="local-demo",
        query=text, mode="vector", top_k=top_k))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ingest", help="Upsert only the bundled reviewed seed dataset")
    search = commands.add_parser("query")
    search.add_argument("text")
    search.add_argument("--top-k", type=int, default=3, choices=range(1, 51))
    evaluation = commands.add_parser("evaluate", help="Labeled development queries; not held-out evaluation")
    evaluation.add_argument("--mode", choices=["no_rag", "vector"], default="vector")
    evaluation.add_argument("--top-k", type=int, default=3, choices=range(1, 51))
    evaluation.add_argument("--output", type=Path, help="Optional JSON report file")
    args = parser.parse_args()
    if args.command == "ingest":
        from rag.vector import configured_store, load_seed
        # Validate all documents before initializing/downloading the embedding model.
        documents = load_seed()
        count = configured_store().ingest(documents)
        print(json.dumps({"upserted": count, "note": "Re-running updates the same source IDs"}))
    elif args.command == "query":
        print(query(args.text, args.top_k).model_dump_json(indent=2, exclude_unset=True))
    else:
        from evaluation.retrieval import evaluate
        report = json.dumps(evaluate(args.mode, args.top_k), indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(report, encoding="utf-8")
        print(report, end="")


if __name__ == "__main__":
    main()
