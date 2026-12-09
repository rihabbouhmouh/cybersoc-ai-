
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver

from agents.state import IncidentState
from agents.triage import triage_agent
from agents.investigation import investigation_agent
from agents.response import response_agent


def route_after_triage(state: IncidentState) -> str:
    severity = state.get("severity", "informational")

    if severity in ("medium", "high", "critical"):
        return "investigate"

    return "finish"


def route_after_investigation(state: IncidentState) -> str:
    """Stop response proposals when investigation fails."""

    if state.get("status") == "investigation_failed":
        return "stop"

    return "respond"


def build_graph(checkpointer=None):
    """Build the CyberSOC AI LangGraph workflow."""

    workflow = StateGraph(IncidentState)

    workflow.add_node("triage", triage_agent)
    workflow.add_node("investigation", investigation_agent)
    workflow.add_node("response", response_agent)

    workflow.add_edge(START, "triage")

    workflow.add_conditional_edges(
        "triage",
        route_after_triage,
        {
            "investigate": "investigation",
            "finish": END,
        },
    )

    workflow.add_conditional_edges(
        "investigation",
        route_after_investigation,
        {
            "respond": "response",
            "stop": END,
        },
    )

    workflow.add_edge("response", END)

    if checkpointer is None:
        checkpointer = InMemorySaver()

    return workflow.compile(checkpointer=checkpointer)
