"""Fixed, parameterized graph templates. No raw Cypher is accepted from callers."""
import hashlib
import ipaddress
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from dotenv import load_dotenv
from neo4j import GraphDatabase, Query, READ_ACCESS
from pydantic import BaseModel, ConfigDict, Field, model_validator

from rag.contracts import Evidence, EvidenceResult, RetrievalRequest, RetrievalResult
from rag.vector import ROOT, INDEX_VERSION, KnowledgeDocument, load_seed
from rag.manifest import verify_documents, verify_document, verify_graph_fixture, manifest_digest
from rag.provenance import build_provenance

NAMESPACE = "student3_graph_demo_v1"
SCHEMA_VERSION = "graph-v1"

TECHNIQUES = """
UNWIND $rows AS row
MERGE (t:Technique {namespace: $namespace, id: row.source_ref})
SET t += row
"""
TERMS = """
UNWIND $rows AS row
MATCH (t:Technique {namespace: $namespace, id: row.technique})
MERGE (term:Term {namespace: $namespace, id: row.term})
MERGE (term)-[:REFERS_TO]->(t)
"""
INCIDENTS = """
UNWIND $rows AS row
MERGE (a:Alert {namespace: $namespace, id: row.alert_id})
SET a.incident_id = row.incident_id, a.synthetic = true
MERGE (ip:IP {namespace: $namespace, id: row.source_ip})
MERGE (h:Host {namespace: $namespace, id: row.host_id})
MERGE (u:User {namespace: $namespace, id: row.user_id})
SET ip.synthetic = true, h.synthetic = true, u.synthetic = true
MERGE (ip)-[:SOURCE_OF]->(a)
MERGE (a)-[:TARGETS]->(h)
MERGE (a)-[:INVOLVES]->(u)
FOREACH (cve_id IN CASE WHEN row.cve_id IS NULL THEN [] ELSE [row.cve_id] END |
    MERGE (v:CVE {namespace: $namespace, id: cve_id})
    SET v.synthetic = true, v.note = 'Fictional fixture only; not a vulnerability assertion'
    MERGE (h)-[:HAS_VULNERABILITY]->(v))
WITH row, a
UNWIND row.techniques AS technique
MATCH (t:Technique {namespace: $namespace, id: technique})
MERGE (a)-[:INDICATES]->(t)
"""
MARKER = """
MERGE (m:RetrievalMeta {namespace: $namespace, id: 'schema'})
SET m.version = $version, m.corpus_sha256 = $corpus_hash, m.fixture_sha256 = $fixture_hash,
    m.manifest_sha256 = $manifest_hash
"""
SEARCH = """
CALL () {
    MATCH (t:Technique {namespace: $namespace})
    WHERE t.id IN $technique_ids
    RETURN t, 1.0 AS score
    UNION ALL
    MATCH (term:Term {namespace: $namespace})-[:REFERS_TO]->(t:Technique {namespace: $namespace})
    WHERE term.id IN $terms
    RETURN t, 0.8 AS score
    UNION ALL
    MATCH (a:Alert {namespace: $namespace, incident_id: $incident_id})-[:INDICATES]->(t:Technique {namespace: $namespace})
    RETURN t, 0.9 AS score
}
WITH t, max(score) AS score
WHERE ($source_types IS NULL OR t.source_type IN $source_types)
  AND ($source_refs IS NULL OR t.source_ref IN $source_refs)
RETURN t AS technique, score
ORDER BY score DESC, technique.id ASC
LIMIT $top_k
"""
READY = """MATCH (m:RetrievalMeta {namespace: $namespace, id: 'schema'})
RETURN m.version AS version, m.manifest_sha256 AS manifest_sha256,
       m.corpus_sha256 AS corpus_sha256, m.fixture_sha256 AS fixture_sha256"""
TERM_LIST = """MATCH (term:Term {namespace: $namespace})-[:REFERS_TO]->(t:Technique {namespace: $namespace})
RETURN term.id AS term, t.id AS technique ORDER BY term, technique LIMIT 1001"""
STATS = """
MATCH (n {namespace: $namespace})
RETURN labels(n)[0] AS label, count(n) AS count ORDER BY label
"""
EDGE_COUNT = "MATCH (n {namespace: $namespace})-[r]->(m {namespace: $namespace}) RETURN count(r) AS count"


class IncidentFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    incident_id: str = Field(pattern=r"^demo-inc-[a-z0-9-]+$")
    alert_id: str = Field(pattern=r"^demo-alert-[a-z0-9-]+$")
    source_ip: str
    host_id: str = Field(pattern=r"^demo-host-[a-z0-9-]+$")
    user_id: str = Field(pattern=r"^demo-user-[a-z0-9-]+$")
    cve_id: Literal["CVE-2099-0001"] | None
    techniques: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_fixture(self):
        if ipaddress.ip_address(self.source_ip) not in ipaddress.ip_network("203.0.113.0/24"):
            raise ValueError("Fixtures must use documentation-only addresses")
        if len(set(self.techniques)) != len(self.techniques):
            raise ValueError("Duplicate technique links")
        return self


class GraphFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    fixture_version: Literal["graph-demo-v1"]
    terms: dict[str, list[str]]
    incidents: list[IncidentFixture] = Field(min_length=1, max_length=100)


def load_fixture():
    path = ROOT / "datasets/graph_seed.json"
    if path.stat().st_size > 100_000:
        raise ValueError("Graph fixture exceeds size limit")
    fixture = GraphFixture.model_validate_json(path.read_text(encoding="utf-8"))
    known = {doc.source_ref for doc in load_seed()}
    if not set(fixture.terms) <= known or any(not set(i.techniques) <= known for i in fixture.incidents):
        raise ValueError("Unknown technique reference")
    if len({i.alert_id for i in fixture.incidents}) != len(fixture.incidents):
        raise ValueError("Duplicate alert ID")
    for terms in fixture.terms.values():
        if len(terms) > 30 or any(not re.fullmatch(r"[a-z0-9 ]{2,80}", term) for term in terms):
            raise ValueError("Invalid reviewed search term")
    verify_graph_fixture(fixture)
    return fixture


def anchors(text, terms):
    normalized = " " + " ".join(re.findall(r"[a-z0-9]+", text.casefold())) + " "
    ids = sorted(set(re.findall(r"\bT\d{4}\b", text.upper())))
    matched = [term for term in terms if f" {term} " in normalized]
    return ids[:50], matched[:100]


class GraphStore:
    def __init__(self, driver, database="neo4j", namespace=NAMESPACE, timeout=5):
        self.driver, self.database, self.namespace, self.timeout = driver, database, namespace, timeout

    def _read(self, text, **params):
        with self.driver.session(database=self.database, default_access_mode=READ_ACCESS) as session:
            return session.run(Query(text, timeout=self.timeout), namespace=self.namespace, **params).data()

    def ingest(self):
        documents, fixture = load_seed(), load_fixture()
        manifest = verify_documents(documents)
        existing = self._read(READY)
        if existing:
            marker = existing[0]
            if marker.get("manifest_sha256") is not None:
                if marker["manifest_sha256"] != manifest_digest(manifest):
                    raise ValueError("Graph namespace belongs to a different manifest; use a new namespace")
            else:
                # One-time metadata upgrade for the exact already-ingested legacy fixtures.
                legacy = (hashlib.sha256((ROOT / "datasets/knowledge_seed.json").read_bytes()).hexdigest(),
                          hashlib.sha256((ROOT / "datasets/graph_seed.json").read_bytes()).hexdigest())
                if (marker.get("corpus_sha256"), marker.get("fixture_sha256")) != legacy:
                    raise ValueError("Legacy graph does not match reviewed fixtures; use a new namespace")
        rows = []
        for doc in documents:
            rows.append({**doc.model_dump(),
                         "evidence_id": str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}")),
                         "content_sha256": hashlib.sha256(doc.text.encode()).hexdigest()})
        schema = (ROOT / "knowledge_graph/schema.cypher").read_text(encoding="utf-8")
        # Only repository-owned statements, never query text or fixture-generated Cypher.
        schema = "\n".join(line for line in schema.splitlines() if not line.lstrip().startswith("//"))
        with self.driver.session(database=self.database) as session:
            for statement in schema.split(";"):
                if statement.strip():
                    session.run(Query(statement, timeout=self.timeout)).consume()
            # One explicit data transaction; no silent managed retries on writes.
            with session.begin_transaction(timeout=self.timeout) as tx:
                params = {"namespace": self.namespace}
                tx.run(TECHNIQUES, **params, rows=rows).consume()
                tx.run(TERMS, **params, rows=[{"technique": ref, "term": term}
                    for ref, terms in fixture.terms.items() for term in terms]).consume()
                tx.run(INCIDENTS, **params, rows=[item.model_dump() for item in fixture.incidents]).consume()
                tx.run(MARKER, **params, version=SCHEMA_VERSION,
                    corpus_hash=manifest.corpus_sha256, fixture_hash=manifest.graph_fixture_sha256,
                    manifest_hash=manifest_digest(manifest)).consume()
                tx.commit()
        return self.stats()

    def stats(self):
        return {"namespace": self.namespace, "nodes": self._read(STATS),
                "relationships": self._read(EDGE_COUNT)[0]["count"]}

    def retrieve(self, request):
        marker = self._read(READY)
        if not marker or marker[0]["version"] != SCHEMA_VERSION:
            raise RuntimeError("Graph namespace is not initialized; run graph-init")
        manifest = verify_documents(load_seed())
        fixture = load_fixture()
        if (marker[0].get("manifest_sha256"), marker[0].get("corpus_sha256"),
            marker[0].get("fixture_sha256")) != (manifest_digest(manifest), manifest.corpus_sha256,
                                               manifest.graph_fixture_sha256):
            raise ValueError("Graph index is stale; re-ingest the reviewed graph fixture")
        term_rows = self._read(TERM_LIST)
        if len(term_rows) > 1000:
            raise ValueError("Graph term limit exceeded")
        expected = {(term, ref) for ref, terms in fixture.terms.items() for term in terms}
        actual = {(row["term"], row["technique"]) for row in term_rows}
        if actual != expected or len(term_rows) != len(expected):
            raise ValueError("Graph lookup links differ from reviewed fixture")
        terms = sorted({row["term"] for row in term_rows})
        ids, matched = anchors(request.query, terms)
        rows = self._read(SEARCH, technique_ids=ids, terms=matched,
                          incident_id=request.incident_id, top_k=request.top_k,
                          source_types=request.filters.source_types, source_refs=request.filters.source_refs)
        evidence = []
        for row in rows:
            props = row["technique"]
            doc = KnowledgeDocument.model_validate({key: props[key] for key in KnowledgeDocument.model_fields})
            if hashlib.sha256(doc.text.encode()).hexdigest() != props["content_sha256"]:
                raise ValueError("Graph evidence content hash mismatch")
            verify_document(doc, manifest)
            if not request.filters.matches(doc.source_type, doc.source_ref):
                raise ValueError("Graph backend returned evidence outside requested filters")
            if props["evidence_id"] != str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}")):
                raise ValueError("Graph evidence identity mismatch")
            evidence.append(Evidence(evidence_id=props["evidence_id"], source_type=doc.source_type,
                source_ref=doc.source_ref, text_excerpt=doc.text, score=float(row["score"]),
                retrieved_at=datetime.now(timezone.utc),
                provenance=build_provenance(doc, manifest) if request.include_provenance else None))
        return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=evidence))


def connect(write=False):
    load_dotenv(ROOT / ".env")
    purpose = "WRITE" if write else "READ"
    user = os.getenv(f"NEO4J_{purpose}_USER") or os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv(f"NEO4J_{purpose}_PASSWORD") or os.getenv("NEO4J_PASSWORD")
    if not password:
        raise ValueError("Neo4j credentials are not configured")
    timeout = int(os.getenv("RETRIEVAL_TIMEOUT_SECONDS", "5"))
    if not 1 <= timeout <= 60:
        raise ValueError("Retrieval timeout must be between 1 and 60 seconds")
    driver = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"), auth=(user, password),
        connection_timeout=timeout, connection_acquisition_timeout=timeout, max_transaction_retry_time=0)
    namespace = os.getenv("NEO4J_RETRIEVAL_NAMESPACE", NAMESPACE)
    if not re.fullmatch(r"student3_[a-z0-9_]{1,80}", namespace):
        driver.close()
        raise ValueError("Invalid development graph namespace")
    return GraphStore(driver, database=os.getenv("NEO4J_DATABASE", "neo4j"), namespace=namespace, timeout=timeout)


@lru_cache(maxsize=1)
def configured_graph():
    return connect()
