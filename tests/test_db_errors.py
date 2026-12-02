"""Database problems explained in plain words. Pure Python (no SQLAlchemy needed)."""
import pytest

from backend.db.errors import explain_connection_problem, explain_schema_state

HINT = "Run:  alembic -c backend/alembic.ini upgrade head"


def explain(reason, **changes):
    args = dict(host="127.0.0.1", port=5433, user="soc", database="soc") | changes
    return explain_connection_problem(reason, **args)


@pytest.mark.parametrize("reason,fragment", [
    ('FATAL:  password authentication failed for user "soc"', "refused the password for user 'soc' at 127.0.0.1:5433"),
    ('FATAL:  role "soc" does not exist', "user 'soc' does not exist"),
    ('FATAL:  database "soc" does not exist', "The database 'soc' does not exist at 127.0.0.1:5433"),
    ("Connection refused", "Cannot reach the database at 127.0.0.1:5433"),
    ("connection timeout expired", "Cannot reach the database"),
    ('FATAL:  no pg_hba.conf entry for host "10.0.0.5", user "soc", database "soc", no encryption', "pg_hba.conf"),
    ("could not translate host name \"db.internal\" to address", "Cannot find the host '127.0.0.1'"),
    ("FATAL:  sorry, too many clients already", "no free connection"),
    ("something unexpected", "Cannot use the database at 127.0.0.1:5433 (OperationalError)"),
])
def test_each_problem_has_its_own_message(reason, fragment):
    assert fragment in explain(reason)


def test_unreachable_message_asks_to_check_the_port_and_names_the_container():
    message = explain("Connection refused")
    assert "port" in message and "docker start soc-pg" in message


def test_password_problems_hint_that_another_server_may_own_the_port():
    assert "another PostgreSQL may be using it" in explain('password authentication failed for user "soc"')


def test_the_message_never_contains_the_driver_text():
    secret = 'FATAL: password authentication failed for user "soc" DETAIL: password=hunter2 for 10.9.8.7'
    assert "hunter2" not in explain(secret) and "10.9.8.7" not in explain(secret)


def test_missing_host_falls_back_to_the_database_name():
    assert "soc" in explain("something unexpected", host=None, port=None)


def test_schema_state_messages():
    assert "empty" in explain_schema_state(None, "0003", HINT) and "alembic" in explain_schema_state(None, "0003", HINT)
    older = explain_schema_state("0002", "0003", HINT)
    assert "0002" in older and "0003" in older and "alembic" in older
    newer = explain_schema_state("0004", "0003", HINT)
    assert "newer" in newer and "alembic" not in newer  # never suggest a migration that would be wrong
