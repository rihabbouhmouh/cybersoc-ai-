# Student 3 automated checks

The `Student 3 checks` GitHub Actions workflow runs on pushes and pull requests
that touch retrieval, graph, enrichment, contracts, datasets, evaluation, tests or
the base requirements. It can also be started from GitHub's Actions tab using
Run workflow. GitHub Actions must be enabled for the repository.

It installs only `requirements-rag.txt`, runs Student 3's offline tests on Windows
and Linux with Python 3.11, then regenerates the JSON schemas and rejects differences
from the committed schemas. No credentials, Docker services or embedding model
downloads are required. Package installation and checkout still need internet.
The graph and cached-model integration tests are deliberately skipped here;
passing this workflow does not prove live database connectivity or model quality.

## Test ownership and collection

The workflow explicitly uses `pytest-student3.ini`. Its `python_files` allowlist
names the Student 3 test modules: retrieval contracts/tools, vector/graph/hybrid
retrieval, ingestion/source imports, CVE/CWE enrichment, embedding guards,
telemetry/status, evaluation, and the CI scope regression itself. The configuration
is the authoritative list; add new Student 3 test modules there when introducing
them. Listed modules absent on an older integration branch are not discovered.

The test root remains `tests`, but other filenames are excluded **before import**.
In particular, `tests/test_agents_workflow.py` and backend-only tests are not part
of this suite. A deselection expression such as `-k` is insufficient: pytest may
already import an out-of-scope module and fail on its missing dependency.

This is an opt-in configuration, not the repository's default pytest.ini. It
does not change Student 2's discovery or tests. Student 2 owns its own workflow
and LangGraph dependencies; installing the full project's requirements here
would hide the ownership mismatch and add unnecessary model/agent dependencies.
The workflow's path triggers still include `tests/**`, so a teammate's test change
may trigger this module check, but it will only collect Student 3 tests. Changes
to `pytest-student3.ini` also trigger both push and PR checks.

`tests/test_student3_ci_scope.py` creates isolated dummy retrieval/foreign tests.
It demonstrates that broad discovery reproduces an import failure while the
Student 3 configuration collects only the owned test. The two cases cover agent
and backend filenames. It never modifies the real Student 2/backend tests.

If a contract check fails, review the Python model change with its consumers
before regenerating and committing schemas with `python -m rag.export_schemas`.
Never update schemas merely to silence an unexplained failure. A changed contract
still requires team agreement even when every automated check passes.

Local equivalent, from the repository root in the activated environment:

```powershell
$env:CYBERSOC_GRAPH_INTEGRATION = '0'
$env:CYBERSOC_EMBEDDING_INTEGRATION = '0'
$env:TI_ENABLE_LIVE = '0'
$env:HF_HUB_OFFLINE = '1'
python -m pytest -c pytest-student3.ini -q --basetemp=.cache/ci-local-tests -p no:cacheprovider -o faulthandler_timeout=30
python -m rag.export_schemas
git diff --exit-code -- contracts/jsonschema
```

These environment flags apply to the current terminal. To run the existing
optional integration tests later, explicitly set their flags back to `1` after
starting the services and verifying the cached model as described in the setup
and embedding guides.

For a clean dependency-boundary check, create a disposable Python 3.11 environment
under `.cache`, install only `requirements-rag.txt`, and run the same command.
LangGraph and embedding runtime packages are not needed for this offline suite.
The optional live graph/cached embedding checks remain skipped; the Windows-only
worker-descendant regression is additionally skipped on Linux. Tokenizer-specific
tests also skip when the optional embedding dependencies are absent. Local temporary
files live under ignored `.cache/`. Hosted Ubuntu and Windows results must be
checked on the specific fix commit's Actions run, separately from local results.

The 2026-11-25 collection fix was verified locally in a fresh Windows Python 3.11
environment with only `requirements-rag.txt`: **326 passed, 12 skipped**, with
LangGraph absent and exported schemas unchanged. On an isolated copy of Student
2's `eaad7ee` branch, adding only this CI fix collected **290 Student 3 tests**
successfully while leaving the actual agent files/tests byte-identical. The lower
count reflects that branch's earlier Student 3 checkpoint; agent tests were not
imported. These local results are distinct from the hosted matrix results.

## Team coordination

This is a module-level workflow for Student 1 to review alongside the future team
pipeline. It has read-only repository permissions and performs no deployment or
publishing. API routes and payloads are unchanged. Dependencies currently use the
existing version ranges; a complete dependency lock and commit-pinned Actions
review remain deployment work. The first hosted Linux/Windows run must be checked
after pushing; local verification cannot certify GitHub runners in advance.
