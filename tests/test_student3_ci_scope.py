"""CI must exclude foreign test modules before importing optional dependencies."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("foreign_name", ["test_agents_workflow.py", "test_backend_api.py"])
def test_ci_excludes_foreign_tests_before_module_import(tmp_path, foreign_name):
    # Use isolated dummy modules, never modify teammates' actual test files.
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_retrieval_contract.py").write_text("def test_owned():\n    pass\n", encoding="utf-8")
    (tests / foreign_name).write_text(
        "raise ImportError('foreign tests must not be imported by Student 3 CI')\n", encoding="utf-8")
    config = tmp_path / "pytest-student3.ini"
    config.write_bytes((Path(__file__).resolve().parents[1] / "pytest-student3.ini").read_bytes())
    legacy = tmp_path / "unscoped.ini"
    legacy.write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")

    def collect(config_path):
        return subprocess.run([sys.executable, "-m", "pytest", "-c", str(config_path),
            "--collect-only", "-q", "-p", "no:cacheprovider"], cwd=tmp_path,
            env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "",
                 "PYTHONIOENCODING": "utf-8"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", timeout=20, check=False)

    unscoped = collect(legacy)
    assert unscoped.returncode != 0
    assert "foreign tests must not be imported" in unscoped.stdout
    scoped = collect(config)
    assert scoped.returncode == 0, scoped.stdout
    assert "test_retrieval_contract.py::test_owned" in scoped.stdout
    assert foreign_name not in scoped.stdout
    assert "1 test collected" in scoped.stdout
