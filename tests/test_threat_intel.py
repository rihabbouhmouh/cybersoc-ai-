import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from pydantic import ValidationError

from threat_intel.contracts import EnrichmentRequest, BASE_URL
from threat_intel.service import IntelService, IntelFailure, normalize, MAX_BYTES
from threat_intel.tools import threat_intelligence_tool

NOW = datetime(2026, 11, 11, tzinfo=timezone.utc)


def request(**changes):
    return EnrichmentRequest(**(dict(correlation_id="c", request_id="r", incident_id="i",
        cve_id="CVE-2021-44228", mode="offline") | changes))


def record(cve_id="CVE-2021-44228"):
    return {"dataType": "CVE_RECORD", "cveMetadata": {"cveId": cve_id, "state": "PUBLISHED",
            "dateUpdated": "2026-01-01T00:00:00Z"}, "containers": {"cna": {
            "title": "Test record", "descriptions": [{"lang": "en", "value": "Untrusted provider description"}]}}}


def service(tmp_path, handler, clock=lambda: NOW):
    return IntelService(live_enabled=True, cache_path=tmp_path / "cache.sqlite3",
                        client=httpx.Client(transport=httpx.MockTransport(handler)), clock=clock)


def test_offline_tool_needs_no_network_or_databases():
    output = json.loads(threat_intelligence_tool(request().model_dump_json()))
    assert output["result"]["record"]["cve_id"] == "CVE-2021-44228"
    assert output["result"]["record"]["content_kind"] == "project_authored_summary"
    assert output["request_id"] == "r"


@pytest.mark.parametrize("cve_id", ["http://127.0.0.1", "CVE-2021-44228/../../secret", "cve-2021-44228"])
def test_arbitrary_urls_and_invalid_ids_rejected(cve_id):
    with pytest.raises(ValidationError):
        request(cve_id=cve_id)


def test_unknown_fields_rejected():
    data = request().model_dump() | {"url": "http://127.0.0.1"}
    output = json.loads(threat_intelligence_tool(json.dumps(data)))
    assert output["error"]["code"] == "INVALID_ENRICHMENT_REQUEST"


def test_live_disabled_by_default(tmp_path):
    with pytest.raises(IntelFailure) as error:
        IntelService(cache_path=tmp_path / "cache.sqlite3").lookup(request(mode="live"))
    assert error.value.code == "TI_DISABLED"


def test_cache_and_egress_contain_only_cve_identifier(tmp_path):
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(200, json=record())
    svc = service(tmp_path, handler)
    first = svc.lookup(request(mode="live"))
    second = svc.lookup(request(mode="live"))
    assert first.result.cache_hit is False and second.result.cache_hit is True
    assert len(calls) == 1
    assert str(calls[0].url) == BASE_URL + request().cve_id
    assert not calls[0].content
    assert "incident" not in str(calls[0].headers).lower()


def test_expired_cache_does_not_silently_fallback(tmp_path):
    current = [NOW]
    svc = service(tmp_path, lambda req: httpx.Response(200, json=record()), lambda: current[0])
    svc.lookup(request(mode="live"))
    current[0] += timedelta(hours=2)
    svc.client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    with pytest.raises(IntelFailure) as error:
        svc.lookup(request(mode="live"))
    assert error.value.code == "TI_UNAVAILABLE"


def test_local_rate_gate_persists_across_instances(tmp_path):
    svc = service(tmp_path, lambda req: httpx.Response(200, json=record()))
    svc.lookup(request(mode="live"))
    second = service(tmp_path, lambda req: pytest.fail("Rate limit must stop network"))
    with pytest.raises(IntelFailure) as error:
        second.lookup(request(mode="live", cve_id="CVE-2023-34362"))
    assert error.value.code == "TI_RATE_LIMITED"


def test_provider_429_stores_retry_after(tmp_path):
    svc = service(tmp_path, lambda req: httpx.Response(429, headers={"Retry-After": "120"}))
    with pytest.raises(IntelFailure) as error:
        svc.lookup(request(mode="live"))
    assert error.value.retry_after == 120


@pytest.mark.parametrize("status,code", [(404, "TI_NOT_FOUND"), (302, "TI_VALIDATION_FAILED"), (500, "TI_UNAVAILABLE")])
def test_provider_failures_and_redirects_are_explicit(tmp_path, status, code):
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(status, headers={"Location": "http://127.0.0.1/private"})
    with pytest.raises(IntelFailure) as error:
        service(tmp_path, handler).lookup(request(mode="live"))
    assert error.value.code == code
    assert len(calls) == 1


def test_mismatched_provider_record_rejected():
    with pytest.raises(ValueError):
        normalize(json.dumps(record("CVE-2023-34362")).encode(), "CVE-2021-44228", NOW)


def test_oversized_response_rejected(tmp_path):
    svc = service(tmp_path, lambda req: httpx.Response(200, headers={"Content-Type": "application/json"}, content=b"x" * (MAX_BYTES + 1)))
    with pytest.raises(ValueError, match="size limit"):
        svc.lookup(request(mode="live"))


def test_offline_miss_is_not_a_clean_security_verdict():
    output = json.loads(threat_intelligence_tool(request(cve_id="CVE-2099-0001").model_dump_json()))
    assert output["error"]["code"] == "TI_OFFLINE_MISS"
    assert "result" not in output


def test_compressed_response_is_rejected_before_decoding(tmp_path):
    svc = service(tmp_path, lambda req: httpx.Response(200, headers={"Content-Encoding": "identity"}, json=record()))
    def compressed(req):
        response = httpx.Response(200, json=record())
        response.headers["Content-Encoding"] = "gzip"
        return response
    svc.client = httpx.Client(transport=httpx.MockTransport(compressed))
    with pytest.raises(ValueError, match="Compressed"):
        svc.lookup(request(mode="live"))


def test_enrichment_examples_validate():
    from pathlib import Path
    from threat_intel.contracts import EnrichmentError
    EnrichmentRequest.model_validate_json(Path("contracts/examples/enrichment_request.json").read_text())
    EnrichmentError.model_validate_json(Path("contracts/examples/enrichment_error.json").read_text())


def test_retry_after_http_date_is_respected(tmp_path):
    svc = service(tmp_path, lambda req: httpx.Response(429, headers={"Retry-After": "Wed, 11 Nov 2026 00:02:00 GMT"}))
    with pytest.raises(IntelFailure) as error:
        svc.lookup(request(mode="live"))
    assert error.value.retry_after == 120


def test_enrichment_process_deadline_kills_worker(monkeypatch):
    from rag.worker_process import run_worker
    def slow(*args, **kwargs):
        return run_worker([sys.executable, "-c", "import time; time.sleep(3)"], **kwargs)
    monkeypatch.setattr("threat_intel.tools.run_worker", slow)
    output = json.loads(threat_intelligence_tool(request().model_dump_json(), deadline_seconds=.05))
    assert output["error"]["code"] == "TI_TIMEOUT"
    assert output["error"]["retryable"] is True


def test_tool_live_disabled_without_network(monkeypatch):
    monkeypatch.setenv("TI_ENABLE_LIVE", "0")
    output = json.loads(threat_intelligence_tool(request(mode="live").model_dump_json()))
    assert output["error"]["code"] == "TI_DISABLED"


def test_mismatched_worker_identity_rejected(monkeypatch):
    result = IntelService().lookup(request(incident_id="other"))
    monkeypatch.setattr("threat_intel.tools.run_worker", lambda *a, **k: subprocess.CompletedProcess([], 0, result.model_dump_json(), ""))
    output = json.loads(threat_intelligence_tool(request().model_dump_json()))
    assert output["error"]["code"] == "TI_VALIDATION_FAILED"
