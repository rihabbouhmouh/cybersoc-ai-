
"""Student 2 LangGraph runner for backend integration."""

import json
import math
import os

from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Optional

from agents.graph import build_graph
from agents.qwen_classifier import classify_with_qwen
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
# Qwen classification alone does not provide validated confidence.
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

        # ------------------------------------------
        # Optional Qwen activation
        # ------------------------------------------

        # Disabled by default to preserve existing behavior.
        self.enable_qwen = (
            os.getenv(
                "CYBERSOC_ENABLE_QWEN",
                "false",
            ).strip().lower() == "true"
        )

        # OpenAI-compatible chat completions endpoint.
        self.qwen_model_url = os.getenv(
            "QWEN_MODEL_URL",
            "http://127.0.0.1:8080/v1/chat/completions",
        )

        # Qwen timeout must be shorter than the
        # total backend investigation timeout.
        # Default: 60 seconds.
        try:
            self.qwen_timeout_seconds = float(
                os.getenv(
                    "QWEN_TIMEOUT_SECONDS",
                    "60",
                )
            )
        except ValueError as exc:
            raise ValueError(
                "QWEN_TIMEOUT_SECONDS must be a number"
            ) from exc

        if (
            not math.isfinite(self.qwen_timeout_seconds)
            or self.qwen_timeout_seconds <= 0
        ):
            raise ValueError(
                "QWEN_TIMEOUT_SECONDS must be "
                "a positive finite number"
            )

    def run(
        self,
        request: InvestigationRequest,
        alerts: list[AlertEvent],
        now: datetime,
        emit: Callable[[str, str], None],
    ) -> RunOutcome:
        """Run agents and return validated backend contracts."""

        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError(
                "Runner timestamp must be timezone-aware"
            )

        # ------------------------------------------
        # 1. Prepare LangGraph state
        # ------------------------------------------

        initial_state = prepare_runner_state(
            request,
            alerts,
        )

        # ------------------------------------------
        # 2. Build LangGraph workflow
        # ------------------------------------------

        if self.enable_qwen:
            # Qwen classifies the alert before investigation.
            # Model errors propagate to the backend.
            classifier_node = partial(
                classify_with_qwen,
                url=self.qwen_model_url,
                timeout=self.qwen_timeout_seconds,
            )

            graph = build_graph(
                classifier_node=classifier_node,
            )

        else:
            # Original workflow without Qwen.
            graph = build_graph()

        config = {
            "configurable": {
                "thread_id": request.investigation_id,
            }
        }

        # ------------------------------------------
        # 3. Execute workflow and stream progress
        # ------------------------------------------

        # Fixed, safe messages are sent to the frontend.
        # Qwen exceptions are not swallowed here.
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

        # ------------------------------------------
        # 4. Read final workflow state
        # ------------------------------------------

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

        # ------------------------------------------
        # 5. Revalidate Student 3 evidence
        # ------------------------------------------

        evidence = [
            Evidence.model_validate_json(
                json.dumps(item)
            )
            for item in state.get(
                "retrieved_evidence", []
            )
        ]

        evidence_ids = [
            item.evidence_id
            for item in evidence
        ]

        if state.get("evidence_ids", []) != evidence_ids:
            raise ValueError(
                "Evidence IDs do not match retrieved evidence"
            )

        # ------------------------------------------
        # 6. Validate action proposals
        # ------------------------------------------

        proposals = [
            ActionProposal.model_validate(item)
            for item in state.get(
                "recommended_actions", []
            )
        ]

        for proposal in proposals:
            if not set(
                proposal.evidence_ids
            ).issubset(set(evidence_ids)):
                raise ValueError(
                    "Action proposal references "
                    "unavailable evidence"
                )

        # ------------------------------------------
        # 7. Produce formal InvestigationResult
        # ------------------------------------------

        if workflow_status == "investigation_failed":
            result = build_investigation_result(
                state,
                investigation_id=request.investigation_id,
                model_id=request.model_id,
            )

        else:
            # Never invent classification or confidence.
            if self.metadata_provider is None:
                # Keep Qwen classification provisional.
                classification = (
                    state.get("classification")
                    if self.enable_qwen else None
                )

                if not classification:
                    raise ValueError(
                        "Verified investigation metadata is required"
                    )

                confidence = None
            else:
                classification, confidence = (
                    self.metadata_provider(state)
                )

            # If Qwen is enabled, verified metadata must
            # agree with the Qwen classification.
            if self.enable_qwen:
                qwen_classification = state.get(
                    "classification"
                )

                if (
                    qwen_classification is not None
                    and classification != qwen_classification
                ):
                    raise ValueError(
                        "Verified metadata classification "
                        "does not match Qwen classification"
                    )

            result = build_investigation_result(
                state,
                investigation_id=request.investigation_id,
                model_id=request.model_id,
                classification=classification,
                confidence=confidence,
                completed_at=now,
            )

        # ------------------------------------------
        # 8. Final contract consistency check
        # ------------------------------------------

        if result.action_proposal_ids != [
            proposal.action_id
            for proposal in proposals
        ]:
            raise ValueError(
                "InvestigationResult proposal IDs mismatch"
            )

        return RunOutcome(
            result=result,
            evidence=evidence,
            proposals=proposals,
        )
