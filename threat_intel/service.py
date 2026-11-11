"""Fixed-provider enrichment. Never follows references or accepts arbitrary URLs."""
import hashlib
import json
import sqlite3
import ssl
import math
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from email.utils import parsedate_to_datetime

import httpx

from rag.manifest import canonical_hash
from threat_intel.contracts import BASE_URL, IntelRecord, IntelResultBody, EnrichmentResult

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 2 * 1024 * 1024
TTL_SECONDS = 3600
MIN_INTERVAL_SECONDS = 5


class IntelFailure(Exception):
    def __init__(self, code, message, retryable=False, retry_after=None):
        super().__init__(message)
        self.code, self.message = code, message
        self.retryable, self.retry_after = retryable, retry_after


def offline_record(cve_id, now):
    path = ROOT / "datasets/threat_intel_seed.json"
    if path.stat().st_size > 100_000:
        raise ValueError("Fixture exceeds size limit")
    data = json.loads(path.read_text(encoding="utf-8"))
    pin = json.loads((ROOT / "datasets/threat_intel_manifest.json").read_text(encoding="utf-8"))
    if canonical_hash(data) != pin["fixture_sha256"]:
        raise ValueError("Threat-intelligence fixture review hash mismatch")
    records = []
    for entry in data:
        records.append(IntelRecord(**entry, content_kind="project_authored_summary", fetched_at=now,
                                   raw_sha256=canonical_hash(entry)))
    if len({record.cve_id for record in records}) != len(records):
        raise ValueError("Duplicate CVE fixture ID")
    for record in records:
        if record.cve_id == cve_id:
            return record
    raise IntelFailure("TI_OFFLINE_MISS", "CVE is absent from the offline development fixture")


def normalize(raw, cve_id, fetched_at):
    data = json.loads(raw)
    if data.get("dataType") != "CVE_RECORD":
        raise ValueError("Unexpected provider record type")
    metadata = data["cveMetadata"]
    if metadata["cveId"] != cve_id or metadata["state"] not in ("PUBLISHED", "REJECTED"):
        raise ValueError("Mismatched or non-public provider record")
    cna = data["containers"]["cna"]
    descriptions = cna.get("rejectedReasons", []) if metadata["state"] == "REJECTED" else cna.get("descriptions", [])
    text = next(item["value"] for item in descriptions if item["lang"] == "en")
    updated = metadata.get("dateUpdated")
    return IntelRecord(cve_id=cve_id, state=metadata["state"],
        title=cna.get("title") or f"{cve_id} CVE record", description=text,
        source_url=BASE_URL + cve_id, content_kind="live_cve_record", fetched_at=fetched_at,
        source_updated_at=datetime.fromisoformat(updated.replace("Z", "+00:00")) if updated else None,
        raw_sha256=hashlib.sha256(raw).hexdigest())


class IntelService:
    def __init__(self, *, live_enabled=False, cache_path=None, client=None, clock=None):
        self.live_enabled = live_enabled
        self.cache_path = Path(cache_path) if cache_path else ROOT / ".cache/threat_intel.sqlite3"
        self.client = client
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    @contextmanager
    def _database(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.cache_path, timeout=2)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS records (cve_id TEXT PRIMARY KEY, expires REAL, record TEXT)")
            connection.execute("CREATE TABLE IF NOT EXISTS gate (id INTEGER PRIMARY KEY, next_request REAL)")
            with connection:
                yield connection
        finally:
            connection.close()

    def _live(self, cve_id):
        if not self.live_enabled:
            raise IntelFailure("TI_DISABLED", "Live CVE enrichment is disabled by application configuration")
        now = self.clock()
        with self._database() as db:
            db.execute("BEGIN IMMEDIATE")
            cached = db.execute("SELECT expires, record FROM records WHERE cve_id=?", (cve_id,)).fetchone()
            if cached and cached[0] > now.timestamp():
                record = IntelRecord.model_validate_json(cached[1])
                if record.cve_id != cve_id or record.content_kind != "live_cve_record":
                    raise ValueError("Invalid cache record identity")
                return record, True
            gate = db.execute("SELECT next_request FROM gate WHERE id=1").fetchone()
            if gate and gate[0] > now.timestamp():
                raise IntelFailure("TI_RATE_LIMITED", "Local provider cooldown is active", True,
                                   min(86400, max(1, int(gate[0] - now.timestamp()) + 1)))
            db.execute("INSERT OR REPLACE INTO gate VALUES (1, ?)", (now.timestamp() + MIN_INTERVAL_SECONDS,))
        # No automatic retry and no stale-cache fallback. Request only the CVE ID.
        if self.client is None:
            with httpx.Client(timeout=5, follow_redirects=False, trust_env=False,
                              verify=ssl.create_default_context()) as client:
                record = self._fetch(client, cve_id, now)
        else:
            record = self._fetch(self.client, cve_id, now)
        with self._database() as db:
            db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)",
                       (cve_id, self.clock().timestamp() + TTL_SECONDS, record.model_dump_json()))
            db.execute("DELETE FROM records WHERE cve_id NOT IN (SELECT cve_id FROM records ORDER BY expires DESC LIMIT 256)")
        return record, False

    def _fetch(self, client, cve_id, now):
        with client.stream("GET", BASE_URL + cve_id, follow_redirects=False, timeout=5,
                           headers={"Accept": "application/json", "Accept-Encoding": "identity",
                                    "User-Agent": "CyberSOC-Student3-CVELookup/0.1"}) as response:
            if response.status_code == 404:
                raise IntelFailure("TI_NOT_FOUND", "Provider has no public record for this CVE")
            if response.status_code == 429:
                value = response.headers.get("Retry-After", "60")
                try:
                    delay = int(value) if value.isdigit() else math.ceil(
                        (parsedate_to_datetime(value) - self.clock()).total_seconds())
                except (ValueError, TypeError, OverflowError):
                    delay = 60
                delay = min(86400, max(5, delay))
                with self._database() as db:
                    db.execute("INSERT OR REPLACE INTO gate VALUES (1, ?)", (self.clock().timestamp() + delay,))
                raise IntelFailure("TI_RATE_LIMITED", "Provider rate limit reached", True, delay)
            if response.status_code >= 500:
                raise IntelFailure("TI_UNAVAILABLE", "CVE provider is unavailable", True)
            if response.status_code != 200:
                raise IntelFailure("TI_VALIDATION_FAILED", "Unexpected CVE provider response")
            if response.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                raise ValueError("Provider response is not JSON")
            if response.headers.get("Content-Encoding", "identity").lower() not in ("identity", ""):
                raise ValueError("Compressed provider response is not accepted")
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                if len(body) + len(chunk) > MAX_BYTES:
                    raise ValueError("Provider response exceeds size limit")
                body.extend(chunk)
        return normalize(bytes(body), cve_id, now)

    def lookup(self, request):
        if request.mode == "offline":
            record, cached = offline_record(request.cve_id, self.clock()), False
        else:
            record, cached = self._live(request.cve_id)
        return EnrichmentResult(**request.model_dump(), result=IntelResultBody(record=record, cache_hit=cached))
