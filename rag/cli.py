"""Local commands: python -m rag.cli ingest | query 'text' | evaluate."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from rag.contracts import RetrievalRequest, RetrievalFilters
from rag.service import retrieve


def query(text, top_k, mode="vector", incident_id="local-demo", filters=None, include_provenance=False):
    return retrieve(RetrievalRequest(
        correlation_id=str(uuid4()), request_id=str(uuid4()), incident_id=incident_id,
        query=text, mode=mode, top_k=top_k, filters=filters or RetrievalFilters(),
        include_provenance=include_provenance))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ingest", help="Upsert only the bundled reviewed seed dataset")
    commands.add_parser("graph-init", help="Apply proposed schema and upsert synthetic graph fixtures")
    commands.add_parser("graph-status", help="Read counts in the demo namespace")
    search = commands.add_parser("query")
    search.add_argument("text")
    search.add_argument("--top-k", type=int, default=3, choices=range(1, 51))
    search.add_argument("--mode", choices=["no_rag", "vector", "graph", "hybrid"], default="vector")
    search.add_argument("--incident-id", default="local-demo")
    search.add_argument("--source-type", action="append", choices=["mitre", "cve", "soc_log", "threat_intel"])
    search.add_argument("--source-ref", action="append")
    search.add_argument("--include-provenance", action="store_true")
    evaluation = commands.add_parser("evaluate", help="Labeled development queries; not held-out evaluation")
    evaluation.add_argument("--mode", choices=["no_rag", "vector", "graph", "hybrid"], default="vector")
    evaluation.add_argument("--top-k", type=int, default=3, choices=range(1, 51))
    evaluation.add_argument("--output", type=Path, help="Optional JSON report file")
    args = parser.parse_args()
    if args.command in ("graph-init", "graph-status"):
        from knowledge_graph.store import connect
        store = connect(write=args.command == "graph-init")
        try:
            print(json.dumps(store.ingest() if args.command == "graph-init" else store.stats(), indent=2))
        finally:
            store.driver.close()
    elif args.command == "ingest":
        from rag.vector import configured_store, load_seed
        # Validate all documents before initializing/downloading the embedding model.
        documents = load_seed()
        count = configured_store().ingest(documents)
        print(json.dumps({"upserted": count, "note": "Re-running updates the same source IDs"}))
    elif args.command == "query":
        filters = RetrievalFilters(source_types=args.source_type, source_refs=args.source_ref)
        print(query(args.text, args.top_k, args.mode, args.incident_id, filters,
                    args.include_provenance).model_dump_json(indent=2, exclude_unset=True))
    else:
        from evaluation.retrieval import evaluate
        report = json.dumps(evaluate(args.mode, args.top_k), indent=2) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(report, encoding="utf-8")
        print(report, end="")


if __name__ == "__main__":
    main()
