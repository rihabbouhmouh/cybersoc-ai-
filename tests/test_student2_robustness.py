
from agents import investigation
from agents.investigation import investigation_agent


def test_invalid_rag_json_requires_human_review(monkeypatch):

    def fake_rag_tool(request_json):
        return "INVALID JSON"

    monkeypatch.setattr(
        investigation,
        "rag_tool",
        fake_rag_tool,
    )

    state = {
        "incident_id": "INC-ROBUST-001",
        "severity": "high",
        "investigation_mode": "no_rag",
        "alert": {
            "title": "SSH brute force",
        },
    }

    result = investigation_agent(state)

    assert result["status"] == "investigation_failed"
    assert result["requires_human_review"] is True
    assert result["recommended_actions"] == [] if "recommended_actions" in result else True
