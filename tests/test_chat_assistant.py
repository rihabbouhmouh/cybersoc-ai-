"""Read-only assistant API and model transport; all inference is mocked."""
import json

import httpx
import pytest

from _backend_support import app, client, store, empty_engine, db_kind, clock  # noqa: F401
from backend import chat_service
from backend.auth import get_current_user, create_access_token
from backend.errors import ApiError

CHAT = "/api/v1/chat"


@pytest.fixture
def fake_answer(monkeypatch):
    calls = []

    def answer(question, context):
        calls.append((question, context))
        return "This is a provisional finding. Human review is required."

    monkeypatch.setattr(chat_service, "answer_question", answer)
    return calls


def token(app, user):
    value, _ = create_access_token(user, app.state.settings)
    return {"Authorization": f"Bearer {value}"}


def test_general_question_uses_real_auth(app, client, fake_answer):
    app.dependency_overrides.pop(get_current_user, None)
    response = client.post(CHAT, json={"question": "What does a SOC analyst do?"},
                           headers=token(app, "analyst-01"))
    assert response.status_code == 200, response.text
    assert response.json()["model_id"] == "qwen-soc-v1"
    assert response.json()["incident_id"] is None
    assert fake_answer == [("What does a SOC analyst do?", None)]


def test_requires_auth_and_role(app, client, fake_answer):
    app.dependency_overrides.pop(get_current_user, None)
    body = {"question": "Explain this incident", "incident_id": "inc-001"}
    assert client.post(CHAT, json=body).status_code == 401
    assert client.post(CHAT, json=body, headers=token(app, "viewer-01")).status_code == 403
    assert fake_answer == []


def test_incident_context_is_server_loaded_and_read_only(app, client, store, fake_answer):
    app.dependency_overrides.pop(get_current_user, None)
    before = store.get_incident("inc-001").model_dump()
    actions_before = store.list_action_views("inc-001")
    events_before = store.list_events("inc-001")
    response = client.post(CHAT, json={"question": "Explain the findings", "incident_id": "inc-001"},
                           headers=token(app, "admin-01"))
    assert response.status_code == 200, response.text
    assert response.json()["incident_id"] == "inc-001"
    _, context = fake_answer[0]
    assert context["incident_id"] == "inc-001"
    assert context["investigation"]["classification"] == "suspected_brute_force"
    assert context["evidence"][0]["reference"] == "T1110"
    assert context["actions"][0]["status"] == "pending_approval"
    assert "parameters" not in context["actions"][0]
    assert store.get_incident("inc-001").model_dump() == before
    assert store.list_action_views("inc-001") == actions_before
    assert store.list_events("inc-001") == events_before


def test_missing_incident_never_calls_model(client, fake_answer):
    assert client.post(CHAT, json={"question": "Explain", "incident_id": "missing"}).status_code == 404
    assert fake_answer == []


@pytest.mark.parametrize("body", [
    {"question": "  "}, {"question": "x" * 601},
    {"question": "Explain", "url": "not-accepted"},
    {"question": "Explain", "context": {"status": "fake"}},
])
def test_rejects_invalid_or_client_supplied_context(client, fake_answer, body):
    assert client.post(CHAT, json=body).status_code == 422
    assert fake_answer == []


def mock_transport(monkeypatch, handler):
    original_client = httpx.Client
    monkeypatch.setattr(chat_service.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))


def test_model_call_is_fixed_and_has_no_tools(monkeypatch):
    def handler(request):
        assert str(request.url) == chat_service.MODEL_URL
        payload = json.loads(request.content)
        assert payload["model"] == "qwen-soc-v1"
        assert "tools" not in payload
        assert payload["max_tokens"] == 256
        assert "secret-example-value" not in payload["messages"][1]["content"]
        assert "[REDACTED]" in payload["messages"][1]["content"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "Review the evidence."}}]})
    mock_transport(monkeypatch, handler)
    assert chat_service.answer_question("Explain password=secret-example-value", None) == "Review the evidence."


@pytest.mark.parametrize("response", [
    httpx.Response(503, text="internal secret"),
    httpx.Response(302, headers={"location": "http://example.invalid"}),
    httpx.Response(200, json={"choices": [{"message": {"content": "", "tool_calls": [{}]}}]}),
    httpx.Response(200, content=b"x" * 65_537),
])
def test_model_failure_is_generic_and_slot_released(monkeypatch, response):
    mock_transport(monkeypatch, lambda request: response)
    with pytest.raises(ApiError) as exc:
        chat_service.answer_question("Explain", None)
    assert exc.value.status_code == 503
    assert "internal secret" not in str(exc.value)
    assert chat_service._CHAT_SLOT.acquire(blocking=False)
    chat_service._CHAT_SLOT.release()


def test_concurrent_chat_is_rejected_without_model_call():
    assert chat_service._CHAT_SLOT.acquire(blocking=False)
    try:
        with pytest.raises(ApiError) as exc:
            chat_service.answer_question("Explain", None)
        assert exc.value.status_code == 429
    finally:
        chat_service._CHAT_SLOT.release()
