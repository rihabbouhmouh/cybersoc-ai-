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
  9. (approval only) investigation reviewed, if needs_review   409 REVIEW_REQUIRED
The decision time is always the server time. Every refusal after step 3 is audited.
Step 9 (needs_review agreement with Student 2 and Student 3, 2026-12-07) applies only to an
APPROVAL: rejecting an action is always allowed, reviewed or not.
All of it runs with the proposal row locked (store.decision_scope), and the database itself
refuses a second decision for the same action or a decision with the wrong hash.
"""
import hmac

from contracts.hashing import compute_proposal_hash
from contracts.models import ActionDecision, ActionStatus, DecisionType, ErrorCode, IncidentStatus

from .auth import User, require_roles
from .errors import ApiError
from .store import DecisionScope, SqlStore

DECIDING_ROLES = {"analyst", "admin"}


def _refuse(scope: DecisionScope, user: User, correlation_id: str, code: ErrorCode) -> None:
    scope.audit("action.decision.refused", user.id, "refused", correlation_id, {"reason": code.value})


def decide(store: SqlStore, action_id: str, decision: ActionDecision, user: User,
           correlation_id: str) -> ActionDecision:
    require_roles(user, DECIDING_ROLES)
    with store.decision_scope(action_id) as scope:
        proposal = scope.proposal
        if proposal is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Action not found")
        if decision.action_id != action_id:
            raise ApiError(422, ErrorCode.VALIDATION_ERROR, "action_id in the path and in the body differ")
        if decision.approved_by != user.id:
            _refuse(scope, user, correlation_id, ErrorCode.FORBIDDEN)
            raise ApiError(403, ErrorCode.FORBIDDEN, "approved_by must be the authenticated user")

        previous = scope.previous(decision.decision_id)
        if previous is not None:
            received, stored = previous
            if received == decision:
                return stored
            _refuse(scope, user, correlation_id, ErrorCode.CONFLICT)
            raise ApiError(409, ErrorCode.CONFLICT, "decision_id was already used with a different body")

        if proposal.status != ActionStatus.pending_approval:
            _refuse(scope, user, correlation_id, ErrorCode.ACTION_ALREADY_DECIDED)
            raise ApiError(409, ErrorCode.ACTION_ALREADY_DECIDED, "Action is no longer pending approval",
                           {"status": proposal.status.value})

        now = store.now()
        if now >= proposal.expires_at:
            scope.mark_expired()
            _refuse(scope, user, correlation_id, ErrorCode.ACTION_EXPIRED)
            raise ApiError(409, ErrorCode.ACTION_EXPIRED, "The approval window has closed")

        expected = compute_proposal_hash(proposal)  # from the STORED proposal, never from the client
        if not hmac.compare_digest(expected, decision.proposal_hash):
            _refuse(scope, user, correlation_id, ErrorCode.ACTION_HASH_MISMATCH)
            raise ApiError(409, ErrorCode.ACTION_HASH_MISMATCH,
                           "The proposal changed or the hash does not match what was shown")

        approved = decision.decision == DecisionType.approved
        if approved:
            blocked, investigation_id = scope.review_status()
            if blocked:
                _refuse(scope, user, correlation_id, ErrorCode.REVIEW_REQUIRED)
                raise ApiError(409, ErrorCode.REVIEW_REQUIRED,
                               "This action's investigation needs analyst review before it can be approved",
                               {"investigation_id": investigation_id})

        stored = decision.model_copy(update={"decided_at": now})
        scope.record(decision, stored, ActionStatus.approved if approved else ActionStatus.rejected,
                     user.id, correlation_id)
        if approved:
            scope.touch_incident(IncidentStatus.responding, correlation_id)
        return stored
