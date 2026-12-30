"""Contract tests for the shared payloads (Student 4).

Run from the repository root:  python -m pytest -q
Rules covered (agreement section 10): valid + invalid fixtures, schema files kept
in sync with the models, enums identical to the agreement, approval hash rules.
"""
import copy
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contracts.export_schemas import ALL_SCHEMAS, build_schema  # noqa: E402
from contracts.hashing import canonical_proposal_json, compute_proposal_hash  # noqa: E402
from contracts.events import WsClientMessage, WsControl  # noqa: E402
from contracts.models import (  # noqa: E402
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    ActionStatus,
    ActionType,
    AlertEvent,
    BusEvent,
    ErrorResponse,
    Evidence,
    Incident,
    IncidentStatus,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    Severity,
    WsEvent,
)

EXAMPLES = ROOT / "contracts" / "examples"
INVALID = EXAMPLES / "invalid"
SCHEMAS = ROOT / "contracts" / "jsonschema"

MODEL_BY_FILE = {
    "alert_event": AlertEvent,
    "incident": Incident,
    "investigation_request": InvestigationRequest,
    "investigation_result": InvestigationResult,
    "investigation_result_needs_review": InvestigationResult,
    "action_proposal": ActionProposal,
    "action_proposal_with_hash": ActionProposal,
    "action_decision": ActionDecision,
    "action_execution_result": ActionExecutionResult,
    "ws_event": WsEvent,
    "bus_event": BusEvent,
    "error_response": ErrorResponse,
    "evidence": Evidence,
    "ws_client_subscribe": WsClientMessage,
    "ws_control_subscribed": WsControl,
    "ws_control_error": WsControl,
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def proposal_data(**changes) -> dict:
    data = load(EXAMPLES / "action_proposal.json")
    data.update(changes)
    return data


# --------------------------------------------------------------------------- #
# Valid and invalid fixtures
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("stem", sorted(MODEL_BY_FILE))
def test_valid_example_roundtrips(stem):
    model = MODEL_BY_FILE[stem]
    raw = load(EXAMPLES / f"{stem}.json")
    # JSON mode: Student 3's strict models only accept ISO date strings in JSON input.
    obj = model.model_validate_json((EXAMPLES / f"{stem}.json").read_text(encoding="utf-8"))
    assert model.model_validate_json(obj.model_dump_json()) == obj
    assert obj.model_dump(mode="json", exclude_none=True) == raw


INVALID_FILES = sorted(INVALID.glob("*.json"))


def test_invalid_fixtures_exist():
    assert len(INVALID_FILES) >= 20


@pytest.mark.parametrize("path", INVALID_FILES, ids=lambda p: p.stem)
def test_invalid_fixture_is_rejected(path):
    model = MODEL_BY_FILE[path.stem.split("__")[0]]
    with pytest.raises(ValidationError):
        model.model_validate_json(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Schema files stay in sync with the models
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", sorted(ALL_SCHEMAS))
def test_schema_file_is_up_to_date(name):
    path = SCHEMAS / f"{name}.json"
    assert path.exists(), f"missing {path.name}: run python -m contracts.export_schemas"
    assert load(path) == build_schema(ALL_SCHEMAS[name]), (
        f"{path.name} is stale: run python -m contracts.export_schemas"
    )


def test_evidence_is_student3_model_not_a_copy():
    from rag.contracts import Evidence as Student3Evidence

    assert Evidence is Student3Evidence


def test_evidence_with_provenance_is_accepted():
    import hashlib

    text = "Brute Force technique"
    data = load(EXAMPLES / "evidence.json")
    data["provenance"] = {
        "source_url": "https://attack.mitre.org/techniques/T1110/",
        "content_kind": "project_authored_summary",
        "corpus_version": "v1",
        "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "manifest_sha256": "0" * 64,
        "review_status": "development_source_checked",
        "validation_status": "manifest_matched",
        "reviewed_on": "2026-11-01",
    }
    obj = Evidence.model_validate_json(json.dumps(data))
    assert obj.provenance is not None
    assert json.loads(obj.model_dump_json())["provenance"]["source_url"].startswith("https://")


# --------------------------------------------------------------------------- #
# Enums must match the agreement (section 8)
# --------------------------------------------------------------------------- #
def test_enums_match_agreement():
    assert {s.value for s in Severity} == {"informational", "low", "medium", "high", "critical"}
    assert {s.value for s in IncidentStatus} == {
        "new", "investigating", "awaiting_approval", "responding", "resolved", "closed", "failed"
    }
    assert {s.value for s in InvestigationStatus} == {
        # needs_review: agreed with Student 2 and Student 3 (2026-12-07) for a completed
        # investigation with no calibrated confidence source yet (see InvestigationResult).
        "queued", "running", "completed", "needs_review", "failed", "cancelled"
    }
    assert {s.value for s in ActionStatus} == {
        "pending_approval", "approved", "rejected", "expired", "executing", "succeeded", "failed"
    }


# --------------------------------------------------------------------------- #
# Action proposals: allowlist and typed parameters
# --------------------------------------------------------------------------- #
VALID_ACTIONS = [
    ("block_ip_temporarily", {"ip": "2001:db8::1", "duration_minutes": 1}),
    ("block_ip_temporarily", {"ip": "203.0.113.10", "duration_minutes": 1440}),
    ("isolate_host", {"host_id": "host-01"}),
    ("disable_account", {"account_id": "user-7"}),
    ("create_ticket", {"title": "Review SSH noise", "description": "See incident inc-001", "severity": "low"}),
    ("add_to_watchlist", {"ip": "198.51.100.7", "duration_days": 7}),
]


@pytest.mark.parametrize("action_type,parameters", VALID_ACTIONS)
def test_every_allowlisted_action_validates(action_type, parameters):
    ActionProposal.model_validate(proposal_data(action_type=action_type, parameters=parameters))


def test_allowlist_has_exactly_five_actions():
    assert {a.value for a in ActionType} == {
        "block_ip_temporarily", "isolate_host", "disable_account", "create_ticket", "add_to_watchlist"
    }


@pytest.mark.parametrize("parameters", [
    {"ip": "203.0.113.10", "duration_minutes": 0},
    {"ip": "203.0.113.10", "duration_minutes": 1441},
    {"ip": "not-an-ip", "duration_minutes": 30},
    {"ip": "203.0.113.10"},
    {"ip": "203.0.113.10", "duration_minutes": 30, "extra": "x"},
])
def test_block_ip_parameter_limits(parameters):
    with pytest.raises(ValidationError):
        ActionProposal.model_validate(proposal_data(parameters=parameters))


# --------------------------------------------------------------------------- #
# Investigation result and execution result rules
# --------------------------------------------------------------------------- #
def test_failed_investigation_needs_no_findings():
    data = load(EXAMPLES / "investigation_result.json")
    for key in ("completed_at", "classification", "severity", "confidence", "summary"):
        data.pop(key)
    data["status"] = "failed"
    InvestigationResult.model_validate(data)


def test_running_execution_has_no_finish_time():
    data = load(EXAMPLES / "action_execution_result.json")
    data["status"] = "executing"
    data.pop("finished_at")
    ActionExecutionResult.model_validate(data)


def test_finished_execution_needs_finish_time():
    data = load(EXAMPLES / "action_execution_result.json")
    data.pop("finished_at")
    with pytest.raises(ValidationError):
        ActionExecutionResult.model_validate(data)


# --------------------------------------------------------------------------- #
# Proposal hash: approval is bound to the exact action and parameters
# --------------------------------------------------------------------------- #
def hash_of(**changes) -> str:
    return compute_proposal_hash(ActionProposal.model_validate(proposal_data(**changes)))


def test_hash_format_and_example_decision_uses_real_hash():
    h = hash_of()
    assert h.startswith("sha256:") and len(h) == len("sha256:") + 64
    assert load(EXAMPLES / "action_decision.json")["proposal_hash"] == h
    assert load(EXAMPLES / "action_proposal_with_hash.json")["proposal_hash"] == h


def test_hash_ignores_key_order():
    data = proposal_data()
    reordered = dict(reversed(list(data.items())))
    reordered["parameters"] = {"duration_minutes": 30, "ip": "203.0.113.10"}
    assert compute_proposal_hash(ActionProposal.model_validate(reordered)) == hash_of()


def test_hash_ignores_fields_outside_the_binding():
    base = hash_of()
    assert hash_of(reason="Different wording") == base
    assert hash_of(evidence_ids=["ev-001", "ev-002"]) == base
    assert hash_of(status="approved") == base
    assert hash_of(proposal_hash=base) == base


def test_hash_changes_when_the_action_changes():
    base = hash_of()
    assert hash_of(parameters={"ip": "203.0.113.11", "duration_minutes": 30}) != base
    assert hash_of(parameters={"ip": "203.0.113.10", "duration_minutes": 31}) != base
    assert hash_of(expires_at="2026-10-10T23:00:00Z") != base
    assert hash_of(action_id="act-002") != base
    assert hash_of(incident_id="inc-002") != base


def test_hash_is_the_same_for_the_same_instant_in_another_timezone():
    assert hash_of(expires_at="2026-10-10T23:00:00+01:00") == hash_of()


def test_canonical_json_is_compact_and_sorted():
    text = canonical_proposal_json(ActionProposal.model_validate(proposal_data()))
    assert " " not in text
    keys = list(json.loads(text).keys())
    assert keys == sorted(keys)


def test_proposal_hash_pattern_rejects_garbage():
    data = copy.deepcopy(load(EXAMPLES / "action_decision.json"))
    for bad in ["sha256:abc", "md5:" + "0" * 32, "sha256:" + "G" * 64, ""]:
        data["proposal_hash"] = bad
        with pytest.raises(ValidationError):
            ActionDecision.model_validate(data)
