"""Proposal hash: binds a human approval to the exact action and parameters.

PROPOSAL (the agreement leaves the rule open). Rule:
  1. Take: schema_version, action_id, incident_id, action_type, parameters, expires_at.
  2. parameters are dumped in JSON mode (IP addresses as strings).
  3. expires_at is converted to UTC, written as ISO 8601 with a trailing Z.
  4. Serialize as canonical JSON: sorted keys, no spaces, ASCII only.
  5. Result is "sha256:" + hex digest.

Reason, evidence_ids, status and the proposal_hash field itself are NOT hashed.
The backend computes the hash when it stores a proposal, shows it to the UI,
and recomputes it from the stored proposal when a decision arrives.
"""
import hashlib
import json
from datetime import timezone

from .models import ActionProposal


def _utc_text(value) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_proposal_json(proposal: ActionProposal) -> str:
    body = {
        "schema_version": proposal.schema_version,
        "action_id": proposal.action_id,
        "incident_id": proposal.incident_id,
        "action_type": proposal.action_type.value,
        "parameters": proposal.parameters.model_dump(mode="json"),
        "expires_at": _utc_text(proposal.expires_at),
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_proposal_hash(proposal: ActionProposal) -> str:
    digest = hashlib.sha256(canonical_proposal_json(proposal).encode("ascii")).hexdigest()
    return f"sha256:{digest}"
