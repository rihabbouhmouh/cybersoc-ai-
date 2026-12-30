"""Official CWE staging; only source-declared in-subset CHILD_OF relationships."""
import argparse
import json

from neo4j import Query

from knowledge_graph.store import connect
from knowledge_graph.official_stage import NODES, EDGES
from rag.manifest import canonical_hash
from threat_intel.cwe_import import load_snapshot

NAMESPACE = "student3_cwe4_21_stage_v1"
WRITE_NODES = "UNWIND $rows AS row CREATE (n:CWEWeakness) SET n = row"
WRITE_MARKER = "CREATE (n:CWESnapshot) SET n = $marker"
WRITE_EDGES = """UNWIND $rows AS row
MATCH (a:CWEWeakness {namespace: $namespace, id: row.source})
MATCH (b:CWEWeakness {namespace: $namespace, id: row.target})
CREATE (a)-[r:CHILD_OF]->(b) SET r = row.properties"""


def expected(snapshot):
    if snapshot["version"]["ContentVersion"] != "4.21":
        raise ValueError("New CWE source version requires a reviewed namespace migration")
    known = {row["record"]["ID"] for row in snapshot["records"]}
    nodes, edges = [], []
    for entry in snapshot["records"]:
        obj = entry["record"]
        props = {"namespace": NAMESPACE, "id": entry["source_ref"], "name": obj["Name"],
                 "description": obj["Description"], "status": obj["Status"], "source_url": entry["source_url"],
                 "record_sha256": canonical_hash(obj), "source_json": json.dumps(obj, sort_keys=True, ensure_ascii=False),
                 "review_status": "pending"}
        nodes.append({"labels": ["CWEWeakness"], "properties": props})
        for relation in obj.get("RelatedWeaknesses", []):
            if relation.get("Nature") == "ChildOf" and relation.get("CweID") in known:
                edges.append({"source": entry["source_ref"], "target": "CWE-" + relation["CweID"],
                    "relationship": "CHILD_OF", "target_namespace": NAMESPACE,
                    "properties": {"source_relation_sha256": canonical_hash(relation),
                                   "source_json": json.dumps(relation, sort_keys=True, ensure_ascii=False)}})
    nodes.append({"labels": ["CWESnapshot"], "properties": {"namespace": NAMESPACE, "id": "snapshot",
        "snapshot_sha256": canonical_hash(snapshot), "content_version": "4.21", "review_status": "pending"}})
    return nodes, edges


def verify(store, snapshot):
    if store.namespace != NAMESPACE:
        raise ValueError("Wrong CWE namespace")
    nodes, edges = expected(snapshot)
    ordered = lambda rows: sorted(canonical_hash(row) for row in rows)
    if ordered(store._read(NODES)) != ordered(nodes) or ordered(store._read(EDGES)) != ordered(edges):
        raise ValueError("CWE graph mismatch")
    return {"namespace": NAMESPACE, "verified": True, "nodes": len(nodes), "relationships": len(edges),
            "snapshot_sha256": canonical_hash(snapshot), "runtime_selected": False, "approval_granted": False}


def ingest(store, snapshot):
    if store.namespace != NAMESPACE:
        raise ValueError("Wrong CWE namespace")
    if store._read(NODES):
        return verify(store, snapshot)
    nodes, edges = expected(snapshot)
    with store.driver.session(database=store.database) as session:
        for label in ("CWEWeakness", "CWESnapshot"):
            session.run(Query(f"CREATE CONSTRAINT {label.lower()}_identity IF NOT EXISTS FOR (n:{label}) REQUIRE (n.namespace, n.id) IS UNIQUE", timeout=store.timeout)).consume()
        with session.begin_transaction(timeout=store.timeout) as tx:
            tx.run(WRITE_NODES, rows=[row["properties"] for row in nodes if row["labels"] == ["CWEWeakness"]]).consume()
            tx.run(WRITE_MARKER, marker=nodes[-1]["properties"]).consume()
            tx.run(WRITE_EDGES, namespace=NAMESPACE, rows=edges).consume()
            tx.commit()
    return verify(store, snapshot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ingest", "verify"])
    args = parser.parse_args()
    store = None
    try:
        snapshot = load_snapshot()
        store = connect(write=args.command == "ingest")
        store.namespace = NAMESPACE
        result = ingest(store, snapshot) if args.command == "ingest" else verify(store, snapshot)
    except Exception:
        parser.exit(1, "CWE graph operation failed; inspect source pins, services and namespace consistency. No automatic repair performed.\n")
    finally:
        if store is not None:
            store.driver.close()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
