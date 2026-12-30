"""Run python -m rag.export_schemas from the repository root.

These schemas describe the proposed local adapter, pending team review.
"""
import json
from pathlib import Path
from pydantic import TypeAdapter

from rag.contracts import RetrievalRequest, RetrievalResult
from knowledge_graph.view_contracts import IncidentGraphResult
from rag.tool_contracts import ToolError, ToolResult
from threat_intel.contracts import (EnrichmentRequest, EnrichmentResult,
                                   EnrichmentError, EnrichmentToolResult)


def main() -> None:
    output = Path(__file__).resolve().parents[1] / "contracts" / "jsonschema"
    output.mkdir(parents=True, exist_ok=True)
    for model in (RetrievalRequest, RetrievalResult, ToolError, EnrichmentRequest, EnrichmentResult, EnrichmentError, IncidentGraphResult):
        schema = model.model_json_schema()
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        (output / f"{model.__name__}.json").write_text(
            json.dumps(schema, indent=2) + "\n", encoding="utf-8"
        )
    schema = TypeAdapter(ToolResult).json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    (output / "RetrievalToolResult.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    schema = TypeAdapter(EnrichmentToolResult).json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    (output / "EnrichmentToolResult.json").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
