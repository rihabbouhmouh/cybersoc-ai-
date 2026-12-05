"""Synthetic fixture tests of the probe, not acceptance of the team integration."""
import json
from types import SimpleNamespace

import pytest

from evaluation import integration_checks as checks


def agent_module(lose_evidence=False):
    module = SimpleNamespace(rag_tool=lambda raw: None, knowledge_graph_tool=lambda raw: None)

    def agent(state):
        from rag.contracts import RetrievalRequest, RetrievalResult
        mode = {"no_rag": "no_rag", "vector_rag": "vector", "graph_rag": "graph", "hybrid_rag": "hybrid"}[state["investigation_mode"]]
        request = RetrievalRequest(correlation_id=state["correlation_id"], trace_id=state["trace_id"],
            request_id="synthetic-test", incident_id=state["incident_id"], query="synthetic query",
            mode=mode, include_provenance=True)
        tool = module.knowledge_graph_tool if mode == "graph" else module.rag_tool
        result = RetrievalResult.model_validate_json(tool(request.model_dump_json()))
        update = {"status": "investigated", "evidence_ids": [row.evidence_id for row in result.result.evidence]}
        if not lose_evidence:
            update["retrieved_evidence"] = [row.model_dump(mode="json") for row in result.result.evidence]
        return update

    module.investigation_agent = agent
    return module


def test_handoff_checks_full_evidence_provenance_modes_and_restores_tools():
    module = agent_module()
    original = module.rag_tool, module.knowledge_graph_tool
    result = checks.check_agent(module)
    assert result["status"] == "passed"
    assert len(result["modes"]) == 4
    assert (module.rag_tool, module.knowledge_graph_tool) == original


def test_ids_alone_are_not_a_successful_evidence_handoff():
    result = checks.check_agent(agent_module(lose_evidence=True))
    assert result["status"] == "failed"
    assert result["code"] == "AGENT_HANDOFF_INCOMPLETE"


def test_tool_patches_are_restored_on_failure_and_exception_text_is_not_reported(monkeypatch):
    module = agent_module()
    original = module.rag_tool, module.knowledge_graph_tool

    def broken(state):
        raise RuntimeError("password=do-not-echo-probe-secret")

    module.investigation_agent = broken
    monkeypatch.setattr(checks.importlib, "import_module", lambda name: module)
    result = checks.agent_check()
    assert result["status"] == "failed"
    assert "do-not-echo" not in json.dumps(result)
    assert (module.rag_tool, module.knowledge_graph_tool) == original


def test_missing_components_are_blocked_not_marked_passed(monkeypatch):
    def missing(*args):
        raise ModuleNotFoundError("fixture dependency absent")
    monkeypatch.setattr(checks, "_load_backend", missing)
    monkeypatch.setattr(checks.importlib, "import_module", missing)
    report = checks.collect()
    assert report["counts"] == {"passed": 0, "failed": 0, "blocked": 6}
    assert report["all_checks_passed"] is False
    assert checks.exit_code(report) == 2


def test_failure_takes_precedence_over_blocked_and_does_not_create_readiness(monkeypatch):
    monkeypatch.setattr(checks, "backend_checks", lambda: [checks.row("fixture", "failed", "FIXTURE_FAILURE")])
    monkeypatch.setattr(checks, "agent_check", lambda: checks.row("agent", "blocked", "FIXTURE_ABSENT"))
    report = checks.collect()
    assert not report["all_checks_passed"]
    assert checks.exit_code(report) == 1
    assert report["real_database_used"] is False
    assert report["real_retrieval_or_model_called"] is False


def test_incompatible_import_is_a_failure_and_does_not_echo_exception_text(monkeypatch):
    def broken_import(*args):
        raise ImportError("private fixture error must not appear")
    monkeypatch.setattr(checks, "_load_backend", broken_import)
    monkeypatch.setattr(checks.importlib, "import_module", broken_import)
    report = checks.collect()
    assert report["counts"]["failed"] == 6
    assert checks.exit_code(report) == 1
    assert "private fixture" not in json.dumps(report)


def test_backend_probes_ignore_real_database_environment(monkeypatch):
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("alembic")
    pytest.importorskip("pydantic_settings")
    from backend.db import engine as engine_module
    monkeypatch.setenv("DATABASE_URL", "postgresql://synthetic-invalid-host/must-not-be-used")
    original = engine_module.make_engine
    urls = []

    def temporary_only(url, *args, **kwargs):
        urls.append(url)
        assert url == "sqlite+pysqlite://"
        return original(url, *args, **kwargs)

    monkeypatch.setattr(engine_module, "make_engine", temporary_only)
    rows = checks.backend_checks()
    assert len(urls) == 5
    assert len(rows) == 5
    assert all(row["code"] != "PROBE_EXECUTION_ERROR" for row in rows)
