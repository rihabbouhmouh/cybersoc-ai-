"""Engine creation. SQLite is for tests and the zero-setup demo; PostgreSQL is for real use."""
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, NoSuchModuleError
from sqlalchemy.pool import StaticPool

DEFAULT_DEV_URL = "sqlite+pysqlite://"  # in-memory, gone when the server stops


def normalize_url(url: str) -> str:
    """Accept the common postgres:// and postgresql:// forms and use the psycopg 3 driver."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def is_memory_sqlite(engine: Engine) -> bool:
    return engine.url.get_backend_name() == "sqlite" and engine.url.database in (None, "", ":memory:")


class DatabaseConfigError(RuntimeError):
    """DATABASE_URL cannot be used at all (bad format, unknown or missing driver). Never contains the URL:
    it holds the password."""


EXAMPLE_URL = "postgresql+psycopg://user:password@127.0.0.1:5433/dbname"


def make_engine(url: str) -> Engine:
    url = normalize_url(url)
    try:
        backend = make_url(url).get_backend_name()
    except ArgumentError:
        raise DatabaseConfigError(
            f"DATABASE_URL is not a valid database address. Expected something like {EXAMPLE_URL} "
            "(a password with special characters such as @ : / must be percent-encoded).") from None
    if backend != "sqlite":
        try:
            return create_engine(url, pool_pre_ping=True)
        except (NoSuchModuleError, ModuleNotFoundError):
            raise DatabaseConfigError(
                f"The database driver for '{backend}' is not installed. Install the backend requirements: "
                "pip install -r backend/requirements.txt (PostgreSQL needs the 'psycopg' package).") from None

    kwargs: dict = {"connect_args": {"check_same_thread": False, "timeout": 30}}
    memory = make_url(url).database in (None, "", ":memory:")
    if memory:
        kwargs["poolclass"] = StaticPool  # one shared connection keeps the in-memory database alive
    engine = create_engine(url, **kwargs)

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):
        dbapi_connection.isolation_level = None  # we control transactions ourselves
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(connection):
        # Take the write lock up front: transactions run one at a time, like row locks in PostgreSQL.
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine
