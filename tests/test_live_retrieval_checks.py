import os

import pytest

from evaluation import live_retrieval_checks


def test_live_calls_require_explicit_operator_opt_in(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["live-retrieval-checks", "--output", str(tmp_path / "report.json")])
    monkeypatch.setattr(live_retrieval_checks, "collect", lambda *args: pytest.fail("Live calls without opt-in"))
    with pytest.raises(SystemExit) as error:
        live_retrieval_checks.main()
    assert error.value.code == 2


@pytest.mark.parametrize("initial_qwen", [None, "true", "false"])
def test_transport_probe_disables_qwen_and_restores_operator_configuration(monkeypatch, initial_qwen):
    if initial_qwen is None:
        monkeypatch.delenv("CYBERSOC_ENABLE_QWEN", raising=False)
    else:
        monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", initial_qwen)
    monkeypatch.setenv("RETRIEVAL_CORPUS", "operator-selected-profile")

    def inspect_configuration(profile):
        assert os.environ["CYBERSOC_ENABLE_QWEN"] == "false"
        assert os.environ["RETRIEVAL_CORPUS"] == profile == "development"
        return {"scope": "configuration-only-test"}

    monkeypatch.setattr(live_retrieval_checks, "_collect", inspect_configuration)
    assert live_retrieval_checks.collect() == {"scope": "configuration-only-test"}
    assert os.getenv("CYBERSOC_ENABLE_QWEN") == initial_qwen
    assert os.environ["RETRIEVAL_CORPUS"] == "operator-selected-profile"


def test_transport_probe_restores_qwen_configuration_when_collection_fails(monkeypatch):
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "true")

    def fail_collection(profile):
        assert os.environ["CYBERSOC_ENABLE_QWEN"] == "false"
        raise RuntimeError("Synthetic configuration test failure")

    monkeypatch.setattr(live_retrieval_checks, "_collect", fail_collection)
    with pytest.raises(RuntimeError, match="Synthetic configuration test failure"):
        live_retrieval_checks.collect()
    assert os.environ["CYBERSOC_ENABLE_QWEN"] == "true"


@pytest.mark.skipif(os.getenv("CYBERSOC_LIVE_RUNNER_INTEGRATION") != "1", reason="Explicit real runner/service transport opt-in")
def test_real_four_mode_runner_and_sqlite_evidence_roundtrip():
    report = live_retrieval_checks.collect()
    assert report["all_checks_passed"], report["checks"]
    assert len(report["checks"]) == 8
    assert report["real_slm_called"] is False
    assert report["security_actions_executed"] is False
    assert report["source_approval_granted"] is False
