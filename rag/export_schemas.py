"""Run python -m rag.export_schemas from the repository root.

These schemas describe the proposed local adapter, pending team review.
"""
import json
from pathlib import Path

from rag.contracts import RetrievalRequest, RetrievalResult


def main() -> None:
    output = Path(__file__).resolve().parents[1] / "contracts" / "jsonschema"
    output.mkdir(parents=True, exist_ok=True)
    for model in (RetrievalRequest, RetrievalResult):
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        (output / f"{model.__name__}.json").write_text(
            json.dumps(schema, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
