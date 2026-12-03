import os

import pytest

from evaluation import live_retrieval_checks


def test_live_calls_require_explicit_operator_opt_in(monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["live-retrieval-checks", "--output", str(tmp_path / "report.json")])
    monkeypatch.setattr(live_retrieval_checks, "collect", lambda *args: pytest.fail("Live calls without opt-in"))
    with pytest.raises(SystemExit) as error:
        live_retrieval_checks.main()
    assert error.value.code == 2


@pytest.mark.skipif(os.getenv("CYBERSOC_LIVE_RUNNER_INTEGRATION") != "1", reason="Explicit real runner/service transport opt-in")
def test_real_four_mode_runner_and_sqlite_evidence_roundtrip():
    report = live_retrieval_checks.collect()
    assert report["all_checks_passed"], report["checks"]
    assert len(report["checks"]) == 8
    assert report["real_slm_called"] is False
    assert report["security_actions_executed"] is False
    assert report["source_approval_granted"] is False
