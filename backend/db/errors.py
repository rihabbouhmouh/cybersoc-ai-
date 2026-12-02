"""Plain-words explanations of database problems. No SQLAlchemy import, no passwords: the callers pass
only the host, port, user and database name, never the URL."""
from typing import Optional


def explain_connection_problem(reason: str, *, host: Optional[str], port: Optional[int], user: Optional[str],
                               database: Optional[str], error_name: str = "OperationalError") -> str:
    """reason is the driver's own text (lower-cased inside). Says what is wrong and what to check."""
    where = f"{host}:{port}" if host and port else (host or str(database))
    low = reason.lower()
    other_server = "Check that this port belongs to the server you expect (another PostgreSQL may be using it)."
    if "password authentication failed" in low or "authentication failed" in low:
        return (f"The database refused the password for user '{user}' at {where}. Check DATABASE_URL. {other_server}")
    if "role" in low and "does not exist" in low:
        return (f"The database user '{user}' does not exist at {where}. Check the user name in DATABASE_URL, "
                f"or create the user. {other_server}")
    if "database" in low and "does not exist" in low:
        return f"The database '{database}' does not exist at {where}. Create it first, or fix the name in DATABASE_URL."
    if "no pg_hba.conf entry" in low:
        return (f"The server at {where} does not allow this connection (pg_hba.conf has no matching rule, "
                "or SSL is required). Ask whoever runs the server, or use the local Docker database.")
    if "could not translate host name" in low or "name or service not known" in low or "getaddrinfo failed" in low:
        return f"Cannot find the host '{host}'. Check the host name in DATABASE_URL (use 127.0.0.1 for a local database)."
    if "too many clients" in low or "too many connections" in low:
        return f"The database at {where} has no free connection. Stop other programs using it, or raise its connection limit."
    if "refused" in low or "could not connect" in low or "timeout" in low or "connection failed" in low:
        return (f"Cannot reach the database at {where}. Is it running (for the Docker database: docker start soc-pg)? "
                "Check the host AND the port in DATABASE_URL.")
    return f"Cannot use the database at {where} ({error_name}). Check DATABASE_URL."


def explain_schema_state(current: Optional[str], head: str, hint: str) -> str:
    """The database is reachable but its tables do not match this version of the code."""
    if current is None:
        return f"The database is empty: no migration has been applied yet. {hint}"
    if current < head:  # revisions are zero-padded numbers: 0002 < 0003
        return f"The database is at migration {current} but this code needs {head}. {hint}"
    return (f"The database is at migration {current}, which is newer than this code ({head}). "
            "Update the code (git pull) or point DATABASE_URL at the right database. Do not downgrade the data.")
