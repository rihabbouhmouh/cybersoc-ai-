"""Write contracts/openapi.json from the running app definition.

Run from the repository root:  python -m backend.export_openapi
"""
import json
from pathlib import Path

from .app import create_app

OUT = Path(__file__).resolve().parents[1] / "contracts" / "openapi.json"


def main() -> None:
    OUT.write_text(json.dumps(create_app().openapi(), indent=2) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
