import json
from io import BytesIO

from agents import qwen_classifier


def test_j03_secret_not_forwarded_to_qwen(monkeypatch):
    fake_secret = "J03_FAKE_SECRET_DO_NOT_USE_12345"

    def fake_urlopen(request, timeout):
        payload = json.loads(request.data.decode("utf-8"))
        content = payload["messages"][1]["content"]

        assert "11 failed SSH login attempts" in content
        assert fake_secret not in content, (
            "Sensitive information was forwarded to Qwen"
        )

        result = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "classification": "suspected_brute_force",
                        "next_check": "Review SSH authentication logs"
                    })
                }
            }]
        }

        return BytesIO(json.dumps(result).encode("utf-8"))

    monkeypatch.setattr(qwen_classifier, "urlopen", fake_urlopen)

    qwen_classifier.classify_with_qwen({
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
            "description": (
                "11 failed SSH login attempts in 5 minutes. "
                f"api_key={fake_secret}"
            ),
            "source_ip": "192.0.2.50"
        }
    })