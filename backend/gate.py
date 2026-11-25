"""Security gate for human decisions on action proposals (agreement sections 6.7 and 9).

Order of checks (first failure wins):
  1. role is allowed                      403 FORBIDDEN
  2. action exists                        404 NOT_FOUND
  3. path action_id == body action_id     422 VALIDATION_ERROR
  4. approved_by == authenticated user    403 FORBIDDEN
  5. same decision_id, same body          replay: return the stored decision
     same decision_id, different body     409 CONFLICT
  6. action still pending                 409 ACTION_ALREADY_DECIDED
  7. not expired                          409 ACTION_EXPIRED
  8. proposal_hash == server-side hash    409 ACTION_HASH_MISMATCH
The decision time is always the server time. Every refusal after step 3 is audited.
"""
import hmac

from contracts.hashing import compute_proposal_hash
from contracts.models import ActionDecision, ActionStatus, DecisionType, ErrorCode, IncidentStatus

from .auth import User, require_roles
from .errors import ApiError
from .store import InMemoryStore

DECIDING_ROLES = {"analyst", "admin"}


def _refuse(store: InMemoryStore, user: User, action_id: str, correlation_id: str, code: ErrorCode) -> None:
    store.add_audit("action.decision.refused", user.id, action_id, "refused", correlation_id,
                    {"reason": code.value})


def decide(store: InMemoryStore, action_id: str, decision: ActionDecision, user: User,
           correlation_id: str) -> ActionDecision:
    require_roles(user, DECIDING_ROLES)
    with store.lock:
        proposal = store.proposals.get(action_id)
        if proposal is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Action not found")
        if decision.action_id != action_id:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR, "action_id in the path and in the body differ")
        if decision.approved_by != user.id:
            _refuse(store, user, action_id, correlation_id, ErrorCode.FORBIDDEN)
            raise ApiError(403, ErrorCode.FORBIDDEN, "approved_by must be the authenticated user")

        previous = store.decision_inputs.get(decision.decision_id)
        if previous is not None:
            if previous == decision:
                return store.decision_by_id[decision.decision_id]
            _refuse(store, user, action_id, correlation_id, ErrorCode.CONFLICT)
            raise ApiError(409, ErrorCode.CONFLICT, "decision_id was already used with a different body")

        if proposal.status != ActionStatus.pending_approval:
            _refuse(store, user, action_id, correlation_id, ErrorCode.ACTION_ALREADY_DECIDED)
            raise ApiError(409, ErrorCode.ACTION_ALREADY_DECIDED, "Action is no longer pending approval",
                           {"status": proposal.status.value})

        now = store.now()
        if now >= proposal.expires_at:
            store.proposals[action_id] = proposal.model_copy(update={"status": ActionStatus.expired})
            _refuse(store, user, action_id, correlation_id, ErrorCode.ACTION_EXPIRED)
            raise ApiError(409, ErrorCode.ACTION_EXPIRED, "The approval window has closed")

        expected = compute_proposal_hash(proposal)  # from the STORED proposal, never from the client
        if not hmac.compare_digest(expected, decision.proposal_hash):
            _refuse(store, user, action_id, correlation_id, ErrorCode.ACTION_HASH_MISMATCH)
            raise ApiError(409, ErrorCode.ACTION_HASH_MISMATCH,
                           "The proposal changed or the hash does not match what was shown")

        stored = decision.model_copy(update={"decided_at": now})
        approved = decision.decision == DecisionType.approved
        store.proposals[action_id] = proposal.model_copy(
            update={"status": ActionStatus.approved if approved else ActionStatus.rejected})
        store.decision_inputs[decision.decision_id] = decision
        store.decision_by_id[decision.decision_id] = stored
        store.decisions[action_id] = stored
        store.add_audit("action.decision.recorded", user.id, action_id, "accepted", correlation_id,
                        {"decision": decision.decision.value, "proposal_hash": decision.proposal_hash})
        incident = store.incidents.get(proposal.incident_id)
        if approved and incident is not None:
            store.touch(incident, status=IncidentStatus.responding)
        return stored
