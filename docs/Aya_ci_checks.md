# Student 3 automated checks

The `Student 3 checks` GitHub Actions workflow runs on pushes and pull requests
that touch retrieval, graph, enrichment, contracts, datasets, evaluation, tests or
the base requirements. It can also be started from GitHub's Actions tab using
Run workflow. GitHub Actions must be enabled for the repository.

It installs only `requirements-rag.txt`, runs the offline tests on Windows and
Linux with Python 3.11, then regenerates the JSON schemas and rejects differences
from the committed schemas. No credentials, Docker services or embedding model
downloads are required. Package installation and checkout still need internet.
The graph and cached-model integration tests are deliberately skipped here;
passing this workflow does not prove live database connectivity or model quality.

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
python -m pytest -q --basetemp=.cache/ci-local-tests -p no:cacheprovider -o faulthandler_timeout=30
python -m rag.export_schemas
git diff --exit-code -- contracts/jsonschema
```

These environment flags apply to the current terminal. To run the existing
optional integration tests later, explicitly set their flags back to `1` after
starting the services and verifying the cached model as described in the setup
and embedding guides.

Local Windows validation at this checkpoint: **148 passed, 3 skipped**; exported
schemas matched the committed files. The skips are the two live graph checks and
the cached embedding integration check. Validation used the existing development
environment; a fresh base-only installation and hosted Linux/Windows runs remain
to be confirmed by CI. Local temporary files live under the ignored `.cache/`.

## Team coordination

This is a module-level workflow for Student 1 to review alongside the future team
pipeline. It has read-only repository permissions and performs no deployment or
publishing. API routes and payloads are unchanged. Dependencies currently use the
existing version ranges; a complete dependency lock and commit-pinned Actions
review remain deployment work. The first hosted Linux/Windows run must be checked
after pushing; local verification cannot certify GitHub runners in advance.
