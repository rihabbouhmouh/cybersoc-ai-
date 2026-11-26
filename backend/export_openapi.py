"""Write contracts/openapi.json from the app definition.

Run from the repository root:  python -m backend.export_openapi
It never touches your real database: the app is built on a throw-away in-memory one.
"""
import json
from pathlib import Path

from .app import create_app
from .db.engine import make_engine
from .store import SqlStore

OUT = Path(__file__).resolve().parents[1] / "contracts" / "openapi.json"


def main() -> None:
    app = create_app(SqlStore(make_engine("sqlite+pysqlite://")))
    OUT.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
