"""Demo data (incident inc-001 with one pending action), built from contracts/examples.

    python -m backend.db.seed        # loads it into the database from DATABASE_URL

The action's approval window is fixed when it is stored and the database keeps it frozen,
so a seeded action expires after its time-to-live (24 hours by default). To get a fresh
action at any time, start an investigation on any incident.
"""
import json
from datetime import timedelta
from pathlib import Path

from contracts.models import ActionProposal, AlertEvent, Evidence, Incident, InvestigationResult

from ..api.models import InvestigationJob
from ..store import SqlStore
from . import models as m

EXAMPLES = Path(__file__).resolve().parents[2] / "contracts" / "examples"


def _example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def seed_demo(store: SqlStore, ttl: timedelta = timedelta(hours=24)) -> bool:
    """Returns False (and changes nothing) when the demo incident already exists."""
    now = store.now()
    with store.session() as s:
        if s.get(m.IncidentRow, "inc-001") is not None:
            return False

        event = AlertEvent.model_validate_json(json.dumps(_example("alert_event.json")))
        incident = Incident.model_validate(_example("incident.json") | {
            "created_at": now - timedelta(minutes=5), "updated_at": now, "status": "awaiting_approval"})
        store._put_incident(s, incident, new=True)
        s.flush()
        s.add(m.AlertRow(alert_id="alr-seed-001", event_id=event.event_id, source=event.source.value,
                         external_id=event.alert.external_id, incident_id="inc-001",
                         received_at=now, payload=json.loads(event.model_dump_json())))

        result = InvestigationResult.model_validate(_example("investigation_result.json") | {
            "completed_at": now - timedelta(minutes=1)})
        job = InvestigationJob(correlation_id=result.correlation_id, job_id="inv-001", incident_id="inc-001",
                               status=result.status, result=result)
        s.add(m.JobRow(job_id="inv-001", incident_id="inc-001", status=job.status.value, created_at=now,
                       payload=json.loads(job.model_dump_json())))

        evidence = Evidence.model_validate_json(json.dumps(
            _example("evidence.json") | {"retrieved_at": now.isoformat()}))
        store._insert_evidence(s, "inc-001", [evidence])

        proposal = ActionProposal.model_validate(_example("action_proposal.json") | {"expires_at": now + ttl})
        store._insert_proposal(s, proposal)
        for event_type, payload in [
            ("investigation.queued", {"investigation_id": "inv-001"}),
            ("investigation.started", {"investigation_id": "inv-001"}),
            ("investigation.agent_step.completed", {"investigation_id": "inv-001", "agent": "triage",
                                                    "status": "completed", "message": "Severity classified as high"}),
            ("investigation.agent_step.completed", {"investigation_id": "inv-001", "agent": "investigation",
                                                    "status": "completed", "message": "Retrieved 1 evidence item (MITRE ATT&CK T1110)"}),
            ("investigation.agent_step.completed", {"investigation_id": "inv-001", "agent": "response",
                                                    "status": "completed", "message": "Proposed 1 action(s), waiting for human approval"}),
            ("investigation.completed", {"investigation_id": "inv-001", "action_ids": ["act-001"]}),
            ("incident.status_changed", {"status": "awaiting_approval"}),
        ]:
            store._append_event(s, "inc-001", event_type, payload, "corr-seed")
        store._audit(s, "demo.seeded", "seed", "inc-001", "accepted", "corr-seed", {})
        return True


def main() -> None:
    from ..settings import get_settings
    from .engine import DEFAULT_DEV_URL, make_engine

    url = get_settings().database_url or DEFAULT_DEV_URL
    store = SqlStore(make_engine(url))
    store.check_schema()
    print("demo data loaded" if seed_demo(store) else "demo data already present, nothing changed")


if __name__ == "__main__":
    main()
