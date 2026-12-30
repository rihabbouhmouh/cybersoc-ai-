import io
import json

from _backend_support import ROOT, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend.auth import User, get_current_user
from backend.db import models as m
from pypdf import PdfReader


def report_text(response):
    assert response.status_code == 200, response.text[:300] if response.status_code != 200 else ""
    assert response.content.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(response.content))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_report_is_a_read_only_pdf_of_current_findings(client, store):
    before = store.get_incident("inc-001")
    response = client.get("/api/v1/incidents/inc-001/report")
    text = report_text(response)
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == 'attachment; filename="cybersoc-report-inc-001.pdf"'
    assert response.headers["cache-control"] == "no-store"
    for expected in ("inc-001", "inv-001", "analyst-01", "suspected brute force", "86.0%",
                     "T1110", "89.0%", "No decision recorded", "No execution recorded",
                     "investigation.completed", "not independently verified threat remediation"):
        assert expected in text
    assert store.get_incident("inc-001") == before


def test_report_requires_role_and_existing_result(client, app):
    path = "/api/v1/incidents/inc-001/report"
    app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
    assert client.get(path).status_code == 403
    app.dependency_overrides.pop(get_current_user)
    assert client.get(path).status_code == 401
    app.dependency_overrides[get_current_user] = lambda: User(id="admin-01", role="admin")
    assert client.get("/api/v1/incidents/nonexistent/report").status_code == 404
    alert = json.loads((ROOT / "contracts/examples/alert_event.json").read_text())
    alert["event_id"] = "evt-report-new"
    alert["alert"]["external_id"] = "external-report-new"
    response = client.post("/api/v1/alerts", json=alert)
    assert response.status_code == 202
    assert client.get(f"/api/v1/incidents/{response.json()['incident_id']}/report").status_code == 409


def test_report_preserves_provisional_status_after_review(client, store):
    with store.session() as s:
        row = s.get(m.JobRow, "inv-001")
        row.status = "needs_review"
        row.payload = row.payload | {"status": "needs_review", "result": row.payload["result"] | {
            "status": "needs_review", "confidence": None}}
    path = "/api/v1/incidents/inc-001/report"
    assert "Pending review; approval is blocked" in report_text(client.get(path))
    store.review_investigation("inv-001", "analyst-01", "corr-report")
    text = report_text(client.get(path))
    assert "Reviewed by analyst-01" in text
    assert "Unknown (provisional; no calibrated score)" in text
    assert "86.0%" not in text


def test_untrusted_markup_is_printed_not_interpreted(client, store):
    title = '<a href="https://example.invalid">Untrusted title</a>'
    with store.session() as s:
        row = s.get(m.IncidentRow, "inc-001")
        row.title = title
        row.payload = row.payload | {"title": title}
    response = client.get("/api/v1/incidents/inc-001/report")
    assert title in report_text(response)
    assert all(not page.get("/Annots") for page in PdfReader(io.BytesIO(response.content)).pages)

def test_report_records_decision_and_sandbox_outcome(client):
    body = json.loads((ROOT / "contracts/examples/action_decision.json").read_text())
    body["proposal_hash"] = client.get("/api/v1/actions/act-001").json()["proposal"]["proposal_hash"]
    assert client.post("/api/v1/actions/act-001/decisions", json=body).status_code == 202
    text = report_text(client.get("/api/v1/incidents/inc-001/report"))
    assert "approved by analyst-01" in text
    assert "succeeded in sandbox" in text
    assert "RESOLVED" in text
    assert "No execution recorded" not in text
