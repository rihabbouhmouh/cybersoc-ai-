
"""Student 2 LangGraph runner for backend integration."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Optional

from agents.graph import build_graph
from agents.runner_inputs import prepare_runner_state
from agents.investigation_result_adapter import (
    build_investigation_result,
)
from agents.state import IncidentState

from backend.runner import RunOutcome
from contracts.models import (
    ActionProposal,
    AlertEvent,
    InvestigationRequest,
)
from rag.contracts import Evidence


# Only safe, fixed messages are sent to the frontend.
STEP_MESSAGES = {
    "triage": "Alert triage completed",
    "investigation": "Investigation step completed",
    "response": "Response proposal step completed",
}


# A verified model/classifier must supply these values.
MetadataProvider = Callable[
    [IncidentState],
    tuple[str, float],
]


class LangGraphRunner:
    """Run Student 2 agents without executing security actions."""

    def __init__(
        self,
        metadata_provider: Optional[MetadataProvider] = None,
    ):
        self.metadata_provider = metadata_provider

    def run(
        self,
        request: InvestigationRequest,
        alerts: list[AlertEvent],
        now: datetime,
        emit: Callable[[str, str], None],
    ) -> RunOutcome:
        """Run agents and return validated backend contracts."""

        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Runner timestamp must be timezone-aware")

        # 1. Convert backend input into LangGraph state.
        initial_state = prepare_runner_state(
            request,
            alerts,
        )

        # 2. Execute the LangGraph workflow.
        graph = build_graph()

        config = {
            "configurable": {
                "thread_id": request.investigation_id,
            }
        }

        # Stream steps so the backend can display progress.
        for update in graph.stream(
            initial_state,
            config=config,
            stream_mode="updates",
        ):
            for node_name in update:
                if node_name in STEP_MESSAGES:
                    emit(
                        node_name,
                        STEP_MESSAGES[node_name],
                    )

        # 3. Read the final workflow state.
        state = graph.get_state(config).values

        workflow_status = state.get("status")

        if workflow_status == "triaged":
            raise ValueError(
                "Investigation was skipped after triage"
            )

        if workflow_status not in (
            "investigation_failed",
            "investigated",
            "response_proposed",
            "response_review_required",
        ):
            raise ValueError(
                "Unexpected final workflow status"
            )

        # 4. Revalidate evidence returned by Student 3.
        evidence = [
            Evidence.model_validate_json(
                json.dumps(item)
            )
            for item in state.get("retrieved_evidence", [])
        ]

        evidence_ids = [
            item.evidence_id for item in evidence
        ]

        if state.get("evidence_ids", []) != evidence_ids:
            raise ValueError(
                "Evidence IDs do not match retrieved evidence"
            )

        # 5. Validate the proposed actions.
        proposals = [
            ActionProposal.model_validate(item)
            for item in state.get(
                "recommended_actions", []
            )
        ]

        for proposal in proposals:
            if not set(proposal.evidence_ids).issubset(
                set(evidence_ids)
            ):
                raise ValueError(
                    "Action proposal references unavailable evidence"
                )

        # 6. Produce a formal InvestigationResult.
        if workflow_status == "investigation_failed":
            result = build_investigation_result(
                state,
                investigation_id=request.investigation_id,
                model_id=request.model_id,
            )

        else:
            # Never invent classification or confidence.
            if self.metadata_provider is None:
                raise ValueError(
                    "Verified investigation metadata is required"
                )

            classification, confidence = (
                self.metadata_provider(state)
            )

            result = build_investigation_result(
                state,
                investigation_id=request.investigation_id,
                model_id=request.model_id,
                classification=classification,
                confidence=confidence,
                completed_at=now,
            )

        # 7. Final contract consistency check.
        if result.action_proposal_ids != [
            proposal.action_id for proposal in proposals
        ]:
            raise ValueError(
                "InvestigationResult proposal IDs mismatch"
            )

        return RunOutcome(
            result=result,
            evidence=evidence,
            proposals=proposals,
        )
