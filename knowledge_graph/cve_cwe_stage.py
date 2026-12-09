"""CVE/CWE source assertions, isolated from actual host/incident graphs."""
import argparse
import json

from neo4j import Query

from knowledge_graph import cwe_stage
from knowledge_graph.official_stage import NODES, EDGES
from knowledge_graph.store import connect
from rag.manifest import canonical_hash
from threat_intel.cve_import import load_snapshot
from threat_intel.cwe_import import load_snapshot as load_cwe

NAMESPACE = "student3_cve_cwe_stage_v2"
WRITE_CVES = "UNWIND $rows AS row CREATE (n:CVESourceRecord) SET n = row"
WRITE_LINKS = """UNWIND $rows AS row
MATCH (c:CVESourceRecord {namespace: $namespace, id: row.source})
MATCH (w:CWEWeakness {namespace: $namespace, id: row.target})
CREATE (c)-[r:HAS_WEAKNESS]->(w) SET r = row.properties"""


def expected(snapshot, cwe):
    if snapshot["cwe_snapshot_sha256"] != canonical_hash(cwe):
        raise ValueError("Weakness snapshot mismatch")
    nodes, edges = cwe_stage.expected(cwe)
    for node in nodes:
        node["properties"]["namespace"] = NAMESPACE
    nodes[-1]["properties"]["cve_snapshot_sha256"] = canonical_hash(snapshot)
    for edge in edges:
        edge["target_namespace"] = NAMESPACE
    for entry in snapshot["records"]:
        record = entry["record"]
        nodes.append({"labels": ["CVESourceRecord"], "properties": {
            "namespace": NAMESPACE, "id": entry["source_ref"], "state": record["cveMetadata"]["state"],
            "source_url": entry["source_url"], "record_sha256": canonical_hash(record),
            "source_json": json.dumps(record, sort_keys=True, ensure_ascii=False), "review_status": "pending"}})
    known = {row["source_ref"] for row in cwe["records"]}
    for assertion in snapshot["weakness_assertions"]:
        if assertion["cwe_id"] not in known:
            continue
        edges.append({"source": assertion["cve_id"], "target": assertion["cwe_id"],
            "relationship": "HAS_WEAKNESS", "target_namespace": NAMESPACE,
            "properties": {"assertion_path": assertion["assertion_path"], "container_path": assertion["container_path"],
                "provider_org_id": assertion["provider"]["orgId"], "assertion_sha256": assertion["assertion_sha256"],
                "source_json": json.dumps(assertion, sort_keys=True, ensure_ascii=False)}})
    return nodes, edges


def verify(store, snapshot, cwe):
    if store.namespace != NAMESPACE:
        raise ValueError("Wrong CVE/CWE namespace")
    nodes, edges = expected(snapshot, cwe)
    order = lambda rows: sorted(canonical_hash(row) for row in rows)
    if order(nodes) != order(store._read(NODES)) or order(edges) != order(store._read(EDGES)):
        raise ValueError("CVE/CWE graph differs from pinned sources")
    return {"namespace": NAMESPACE, "verified": True, "nodes": len(nodes), "relationships": len(edges),
            "weakness_assertions_in_source": len(snapshot["weakness_assertions"]),
            "weakness_links_in_subset": sum(edge["relationship"] == "HAS_WEAKNESS" for edge in edges),
            "snapshot_sha256": canonical_hash(snapshot), "runtime_selected": False, "approval_granted": False}


def ingest(store, snapshot, cwe):
    if store.namespace != NAMESPACE:
        raise ValueError("Wrong CVE/CWE namespace")
    if store._read(NODES):
        return verify(store, snapshot, cwe)
    nodes, edges = expected(snapshot, cwe)
    by_label = lambda label: [row["properties"] for row in nodes if row["labels"] == [label]]
    with store.driver.session(database=store.database) as session:
        for label in ("CWEWeakness", "CWESnapshot", "CVESourceRecord"):
            session.run(Query(f"CREATE CONSTRAINT {label.lower()}_identity IF NOT EXISTS FOR (n:{label}) REQUIRE (n.namespace, n.id) IS UNIQUE", timeout=store.timeout)).consume()
        with session.begin_transaction(timeout=store.timeout) as tx:
            tx.run(cwe_stage.WRITE_NODES, rows=by_label("CWEWeakness")).consume()
            tx.run(cwe_stage.WRITE_MARKER, marker=by_label("CWESnapshot")[0]).consume()
            tx.run(WRITE_CVES, rows=by_label("CVESourceRecord")).consume()
            tx.run(cwe_stage.WRITE_EDGES, namespace=NAMESPACE, rows=[row for row in edges if row["relationship"] == "CHILD_OF"]).consume()
            tx.run(WRITE_LINKS, namespace=NAMESPACE, rows=[row for row in edges if row["relationship"] == "HAS_WEAKNESS"]).consume()
            tx.commit()
    return verify(store, snapshot, cwe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ingest", "verify"])
    args = parser.parse_args()
    store = None
    try:
        snapshot, cwe = load_snapshot(), load_cwe()
        store = connect(write=args.command == "ingest")
        store.namespace = NAMESPACE
        result = ingest(store, snapshot, cwe) if args.command == "ingest" else verify(store, snapshot, cwe)
    except Exception:
        parser.exit(1, "CVE/CWE graph operation failed; verify pins, services and namespace consistency. No automatic repair performed.\n")
    finally:
        if store is not None:
            store.driver.close()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
