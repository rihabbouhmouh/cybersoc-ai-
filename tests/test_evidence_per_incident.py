"""Evidence ids are unique per incident (migration 0003), and adding evidence is idempotent.

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from pathlib import Path

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from sqlalchemy.exc import IntegrityError  # noqa: E402

from backend.db import migrate  # noqa: E402
from backend.db import models as m  # noqa: E402
from backend.runner import MockRunner, RunOutcome  # noqa: E402
from contracts.models import InvestigationStatus  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


def new_incident(store, n: int) -> str:
    from contracts.models import AlertEvent
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-fix-{n}", f"ext-fix-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def evidence(evidence_id="ev-fix-1", score=0.5):
    from contracts.models import Evidence
    return Evidence.model_validate_json(json.dumps({
        "evidence_id": evidence_id, "source_type": "mitre", "source_ref": "T1110",
        "text_excerpt": "Brute Force technique", "score": score, "retrieved_at": "2026-11-12T10:00:00Z"}))


def run_job(store, runner, incident_id, key="key-fix-0001"):
    from backend.jobs import InvestigationService
    from contracts.models import InvestigationMode
    service = InvestigationService(store, runner, inline=True)
    try:
        return service.start(incident_id, key, InvestigationMode.hybrid_rag, None, "analyst-01", "corr-fix")
    finally:
        service.shutdown()


def event_types(store, incident_id):
    return [e.type for e in store.list_events(incident_id)]


def test_same_evidence_id_may_belong_to_two_incidents_but_only_once_to_one(store):
    first, second = new_incident(store, 1), new_incident(store, 2)
    assert store.add_evidence(first, [evidence()]) == 1
    assert store.add_evidence(second, [evidence()]) == 1  # was an IntegrityError before migration 0003
    assert [e.evidence_id for e in store.list_evidence(first)] == ["ev-fix-1"]
    assert [e.evidence_id for e in store.list_evidence(second)] == ["ev-fix-1"]
    with pytest.raises(IntegrityError):  # the database still refuses a duplicate inside one incident
        with store.session() as s:
            s.add(m.EvidenceRow(evidence_id="ev-fix-1", incident_id=first, retrieved_at=NOW, payload={}))


def test_adding_evidence_is_idempotent_and_the_first_copy_wins(store):
    incident_id = new_incident(store, 3)
    assert store.add_evidence(incident_id, [evidence(score=0.5), evidence(score=0.5)]) == 1  # repeated in one list
    assert store.add_evidence(incident_id, [evidence(score=0.9), evidence("ev-fix-2")]) == 1  # one new, one known
    stored = {e.evidence_id: e for e in store.list_evidence(incident_id)}
    assert set(stored) == {"ev-fix-1", "ev-fix-2"} and stored["ev-fix-1"].score == 0.5  # never rewritten
    assert store.add_evidence(incident_id, []) == 0


def test_migration_0003_can_be_reversed_when_ids_are_not_shared(empty_engine):
    migrate.upgrade(empty_engine, "0003")
    migrate.downgrade(empty_engine, "0002")
    assert migrate.current_revision(empty_engine) == "0002"
    migrate.upgrade(empty_engine)
    assert migrate.is_up_to_date(empty_engine)


def test_migration_0003_downgrade_is_refused_when_two_incidents_share_an_id(store):
    store.add_evidence(new_incident(store, 4), [evidence()])
    store.add_evidence(new_incident(store, 5), [evidence()])
    with pytest.raises(Exception, match="more than one incident"):
        migrate.downgrade(store.engine, "0002")
    assert migrate.is_up_to_date(store.engine)  # nothing changed


def test_two_investigations_with_the_same_evidence_id_both_complete(store):
    class FixedEvidenceRunner(MockRunner):
        def run(self, request, alerts, now, emit=lambda a, b: None):
            outcome = super().run(request, alerts, now, emit)
            fixed = outcome.evidence[0].model_copy(update={"evidence_id": "ev-shared-T1110"})
            proposals = [p.model_copy(update={"evidence_ids": ["ev-shared-T1110"]}) for p in outcome.proposals]
            result = outcome.result.model_copy(update={"evidence_ids": ["ev-shared-T1110"]})
            return RunOutcome(result=result, evidence=[fixed], proposals=proposals)

    first, second = new_incident(store, 6), new_incident(store, 7)
    for incident_id in (first, second):
        assert run_job(store, FixedEvidenceRunner(), incident_id).status == InvestigationStatus.completed
        assert [e.evidence_id for e in store.list_evidence(incident_id)] == ["ev-shared-T1110"]
