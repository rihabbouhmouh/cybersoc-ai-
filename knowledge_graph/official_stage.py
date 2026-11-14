"""Official technique/chunk staging in a fixed namespace; no runtime switch."""
import argparse
import json

from neo4j import Query

from knowledge_graph.store import connect
from rag.attack_embedding_check import verified_package
from rag.manifest import canonical_hash

NAMESPACE = "student3_attack20_1_stage_v1"
NODES = "MATCH (n {namespace: $namespace}) RETURN labels(n) AS labels, properties(n) AS properties"
EDGES = "MATCH (a {namespace: $namespace})-[r]->(b) RETURN a.id AS source, type(r) AS relationship, b.id AS target, b.namespace AS target_namespace, properties(r) AS properties"
SCHEMA = [f"CREATE CONSTRAINT {name} IF NOT EXISTS FOR (n:{label}) REQUIRE (n.namespace, n.id) IS UNIQUE"
          for name, label in (("official_attack_technique", "AttackTechnique"),
                              ("official_attack_chunk", "AttackChunk"),
                              ("official_attack_snapshot", "AttackSnapshot"))]
WRITE_TECHNIQUES = "UNWIND $rows AS row CREATE (n:AttackTechnique) SET n = row"
WRITE_CHUNKS = "UNWIND $rows AS row CREATE (n:AttackChunk) SET n = row"
WRITE_MARKER = "CREATE (n:AttackSnapshot) SET n = $marker"
WRITE_EDGES = """UNWIND $rows AS row
MATCH (t:AttackTechnique {namespace: $namespace, id: row.source})
MATCH (c:AttackChunk {namespace: $namespace, id: row.target})
CREATE (t)-[:HAS_CHUNK]->(c)"""


def expected(package):
    techniques = {}
    chunks, edges = [], []
    for chunk in package["chunks"]:
        ref = chunk["source_ref"]
        technique = {"namespace": NAMESPACE, "id": ref, "source_url": chunk["source_url"],
                     "stix_id": chunk["stix_id"], "source_object_sha256": chunk["source_object_sha256"],
                     "source_commit": package["source_commit"], "review_status": "pending"}
        if ref in techniques and techniques[ref] != technique:
            raise ValueError("Conflicting source technique metadata")
        techniques[ref] = technique
        chunks.append({"namespace": NAMESPACE, "id": chunk["chunk_id"], **chunk})
        edges.append({"source": ref, "target": chunk["chunk_id"]})
    marker = {"namespace": NAMESPACE, "id": "snapshot", "chunk_package_sha256": canonical_hash(package),
              "source_commit": package["source_commit"], "license_sha256": package["license"]["sha256"],
              "review_status": "pending"}
    return list(techniques.values()), chunks, edges, marker


def verify(store, package):
    techniques, chunks, edges, marker = expected(package)
    expected_nodes = {row["id"]: (label, row) for label, rows in
        (("AttackTechnique", techniques), ("AttackChunk", chunks), ("AttackSnapshot", [marker])) for row in rows}
    actual = store._read(NODES)
    if len(actual) != len(expected_nodes):
        raise ValueError("Official graph node count mismatch")
    seen = set()
    for node in actual:
        props = node["properties"]
        node_id = props.get("id")
        if node_id in seen or node_id not in expected_nodes:
            raise ValueError("Official graph node identity mismatch")
        seen.add(node_id)
        label, properties = expected_nodes[node_id]
        if node["labels"] != [label] or props != properties:
            raise ValueError("Official graph content mismatch")
    actual_edges = store._read(EDGES)
    expected_edges = {(r["source"], r["target"]) for r in edges}
    if len(actual_edges) != len(expected_edges) or {(r["source"], r["target"]) for r in actual_edges} != expected_edges:
        raise ValueError("Official graph relationship mismatch")
    if any(r["relationship"] != "HAS_CHUNK" or r["target_namespace"] != NAMESPACE or r["properties"] for r in actual_edges):
        raise ValueError("Unexpected official graph relationship")
    return {"namespace": NAMESPACE, "verified": True, "techniques": len(techniques),
            "chunks": len(chunks), "nodes": len(expected_nodes), "relationships": len(edges),
            "chunk_package_sha256": canonical_hash(package), "runtime_selected": False,
            "approval_granted": False}


def ingest(store, package):
    if store.namespace != NAMESPACE:
        raise ValueError("Official graph requires its isolated staging namespace")
    if store._read(NODES):
        return verify(store, package)
    techniques, chunks, edges, marker = expected(package)
    with store.driver.session(database=store.database) as session:
        for statement in SCHEMA:
            session.run(Query(statement, timeout=store.timeout)).consume()
        with session.begin_transaction(timeout=store.timeout) as tx:
            tx.run(WRITE_TECHNIQUES, rows=techniques).consume()
            tx.run(WRITE_CHUNKS, rows=chunks).consume()
            tx.run(WRITE_MARKER, marker=marker).consume()
            tx.run(WRITE_EDGES, namespace=NAMESPACE, rows=edges).consume()
            tx.commit()
    return verify(store, package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ingest", "verify"])
    args = parser.parse_args()
    store = None
    try:
        package = verified_package()
        store = connect(write=args.command == "ingest")
        store.namespace = NAMESPACE
        result = ingest(store, package) if args.command == "ingest" else verify(store, package)
    except Exception:
        parser.exit(1, "Official graph staging failed; inspect local configuration and namespace consistency. No automatic deletion or repair performed.\n")
    finally:
        if store is not None:
            store.driver.close()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
