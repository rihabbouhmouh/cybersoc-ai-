
from agents.graph import build_graph


def test_high_severity_workflow():
    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-001",
        "alert": {"severity": "high"}
    })

    assert result["severity"] == "high"
    assert result["status"] == "response_proposed"
    assert "investigation_summary" in result
    assert len(result["recommended_actions"]) > 0


def test_low_severity_workflow():
    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-002",
        "alert": {"severity": "low"}
    })

    assert result["severity"] == "low"
    assert result["status"] == "triaged"
    assert "investigation_summary" not in result
    assert "recommended_actions" not in result
