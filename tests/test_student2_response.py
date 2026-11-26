
import pytest

from agents.response import response_agent


@pytest.mark.parametrize(
    "severity, expected_action",
    [
        ("high", "investigate_source_ip"),
        ("critical", "investigate_source_ip"),
        ("medium", "review_security_logs"),
    ],
)
def test_response_links_evidence(
    severity,
    expected_action,
):
    state = {
        "severity": severity,
        "evidence_ids": ["ev-001", "ev-002"],
    }

    result = response_agent(state)

    assert result["status"] == "response_proposed"
    assert len(result["recommended_actions"]) == 1

    action = result["recommended_actions"][0]

    assert action["action_type"] == expected_action
    assert action["evidence_ids"] == [
        "ev-001",
        "ev-002",
    ]
    assert action["approval_required"] is True


def test_response_without_evidence():
    state = {
        "severity": "high",
        "evidence_ids": [],
    }

    result = response_agent(state)

    action = result["recommended_actions"][0]

    assert action["evidence_ids"] == []
    assert action["approval_required"] is True


@pytest.mark.parametrize(
    "severity",
    ["low", "informational"],
)
def test_no_actions_for_low_severity(severity):
    state = {
        "severity": severity,
        "evidence_ids": ["ev-001"],
    }

    result = response_agent(state)

    assert result["recommended_actions"] == []


def test_response_does_not_modify_original_evidence():
    evidence = ["ev-001"]

    state = {
        "severity": "high",
        "evidence_ids": evidence,
    }

    result = response_agent(state)

    result["recommended_actions"][0][
        "evidence_ids"
    ].append("ev-002")

    assert evidence == ["ev-001"]
