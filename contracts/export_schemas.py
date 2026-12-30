"""Write one JSON Schema file per contract into contracts/jsonschema/.

Run from the repository root:  python -m contracts.export_schemas
Student 3's Retrieval* schemas are not touched (they come from rag/contracts.py).
"""
import json
from pathlib import Path

from .events import EVENT_SCHEMAS
from .models import SCHEMA_REGISTRY

ALL_SCHEMAS = {**SCHEMA_REGISTRY, **EVENT_SCHEMAS}

DRAFT = "https://json-schema.org/draft/2020-12/schema"
OUT_DIR = Path(__file__).resolve().parent / "jsonschema"


def build_schema(model) -> dict:
    schema = model.model_json_schema()
    schema["$schema"] = DRAFT
    return schema


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, model in ALL_SCHEMAS.items():
        path = OUT_DIR / f"{name}.json"
        path.write_text(json.dumps(build_schema(model), indent=2) + "\n", encoding="utf-8")
        print("wrote", path.name)


if __name__ == "__main__":
    main()
