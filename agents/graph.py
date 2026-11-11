
from langgraph.graph import StateGraph, START, END

from agents.state import IncidentState
from agents.triage import triage_agent
from agents.investigation import investigation_agent
from agents.response import response_agent


def route_after_triage(state: IncidentState) -> str:
    """Choose investigation path based on severity."""

    severity = state.get("severity", "informational")

    if severity in ("medium", "high", "critical"):
        return "investigate"

    return "finish"


def build_graph():
    workflow = StateGraph(IncidentState)

    # Register the three agents
    workflow.add_node("triage", triage_agent)
    workflow.add_node("investigation", investigation_agent)
    workflow.add_node("response", response_agent)

    # Start with triage
    workflow.add_edge(START, "triage")

    # Conditional routing
    workflow.add_conditional_edges(
        "triage",
        route_after_triage,
        {
            "investigate": "investigation",
            "finish": END,
        },
    )

    # Continue from investigation to response
    workflow.add_edge("investigation", "response")

    # Finish after generating recommendations
    workflow.add_edge("response", END)

    return workflow.compile()
