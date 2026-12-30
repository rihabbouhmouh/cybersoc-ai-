"""Read-only incident view over initialized synthetic graph fixtures."""
import argparse
from urllib.parse import quote, urlsplit
import re
from uuid import NAMESPACE_URL, uuid5

from knowledge_graph.store import connect, READY, SCHEMA_VERSION
from knowledge_graph.view_contracts import IncidentGraphResult, IncidentGraphBody, GraphNode, GraphEdge, GraphData
from rag.manifest import load_manifest, manifest_digest

PROJECTION = "{.id, .name, .synthetic, .source_ref, .source_url, .text, .note}"
ROOTS = "MATCH (a:Alert {namespace: $namespace, incident_id: $incident_id}) RETURN labels(a) AS labels, a " + PROJECTION + " AS properties ORDER BY a.id LIMIT $limit"
RELATIONSHIPS = """CALL () {
 MATCH (a:Alert {namespace: $namespace, incident_id: $incident_id})-[r:TARGETS|INVOLVES|INDICATES]->(b {namespace: $namespace})
 WHERE (type(r)='TARGETS' AND b:Host) OR (type(r)='INVOLVES' AND b:User) OR (type(r)='INDICATES' AND b:Technique)
 RETURN a AS s, b AS t, type(r) AS relation, 1 AS hop
 UNION
 MATCH (a:Alert {namespace: $namespace, incident_id: $incident_id})<-[r:SOURCE_OF]-(b:IP {namespace: $namespace})
 RETURN b AS s, a AS t, type(r) AS relation, 1 AS hop
 UNION
 MATCH (:Alert {namespace: $namespace, incident_id: $incident_id})-[:TARGETS]->(a:Host {namespace: $namespace})-[r:HAS_VULNERABILITY]->(b:CVE {namespace: $namespace})
 RETURN a AS s, b AS t, type(r) AS relation, 2 AS hop
}
RETURN labels(s) AS source_labels, s PROJECTION AS source_properties,
 labels(t) AS target_labels, t PROJECTION AS target_properties, relation, hop
ORDER BY hop, relation, s.id, t.id LIMIT $limit""".replace("PROJECTION", PROJECTION)
LABELS = {"IP", "Host", "User", "Alert", "Technique", "CVE"}
ENDPOINTS = {"SOURCE_OF": ("IP", "Alert"), "TARGETS": ("Alert", "Host"),
             "INVOLVES": ("Alert", "User"), "INDICATES": ("Alert", "Technique"),
             "HAS_VULNERABILITY": ("Host", "CVE")}


def node(labels, props):
    kinds = set(labels) & LABELS
    if len(kinds) != 1:
        raise ValueError("Unsupported or ambiguous graph node type")
    kind = next(iter(kinds))
    entity_id = props.get("id")
    if not isinstance(entity_id, str) or not entity_id.strip() or len(entity_id) > 200:
        raise ValueError("Invalid graph entity identity")
    label = props.get("name") or entity_id
    if kind == "Technique" and props.get("text"):
        label = props["text"].split(":", 1)[0]
    url = props.get("source_url") if kind == "Technique" else None
    if url is not None:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Unsafe graph source URL")
    if kind == "Technique" and (not re.fullmatch(r"T[0-9]{4}", entity_id) or props.get("source_ref") != entity_id or url != f"https://attack.mitre.org/techniques/{entity_id}/"):
        raise ValueError("Graph technique source does not match its identity")
    data = GraphData(entity_id=entity_id, synthetic=props.get("synthetic"),
        source_ref=props.get("source_ref") if kind == "Technique" else None, source_url=url,
        note=props.get("note") if kind == "CVE" and props.get("synthetic") is True else None)
    return GraphNode(id=kind.lower() + ":" + quote(entity_id, safe=""), type=kind, label=label[:200], data=data)


def assemble(incident_id, correlation_id, roots, relationships, max_nodes=100, max_edges=200, trace_id=None):
    if type(max_nodes) is not int or type(max_edges) is not int or not 1 <= max_nodes <= 500 or not 1 <= max_edges <= 1000:
        raise ValueError("Graph limits are server configuration")
    context = IncidentGraphResult(incident_id=incident_id, correlation_id=correlation_id, trace_id=trace_id, result=IncidentGraphBody())
    nodes, edges = {}, {}
    truncated = len(roots) > max_nodes or len(relationships) > max_edges
    def remember(value):
        if value.id in nodes and nodes[value.id] != value:
            raise ValueError("Conflicting graph node identity")
        nodes[value.id] = value
    for root in roots[:max_nodes]:
        value = node(root["labels"], root["properties"])
        if value.type != "Alert":
            raise ValueError("Incident roots must be alerts")
        remember(value)
    for row in relationships[:max_edges]:
        source = node(row["source_labels"], row["source_properties"])
        target = node(row["target_labels"], row["target_properties"])
        relation = row["relation"]
        if ENDPOINTS.get(relation) != (source.type, target.type):
            raise ValueError("Unsupported incident relationship")
        missing = {value.id for value in (source, target) if value.id not in nodes}
        if len(nodes) + len(missing) > max_nodes:
            truncated = True
            continue
        remember(source)
        remember(target)
        edge_id = str(uuid5(NAMESPACE_URL, f"incident-view-v1:{source.id}:{relation}:{target.id}"))
        edges[edge_id] = GraphEdge(id=edge_id, source=source.id, target=target.id, type=relation,
            data=GraphData(synthetic=True if source.data.synthetic or target.data.synthetic else None))
    context.result = IncidentGraphBody(nodes=list(nodes.values()), edges=list(edges.values()), truncated=truncated)
    return context


def read_incident_graph(store, incident_id, correlation_id, *, trace_id=None, max_nodes=100, max_edges=200):
    # Validate caller input/limits before issuing any database operation.
    assemble(incident_id, correlation_id, [], [], max_nodes, max_edges, trace_id)
    if store.namespace not in ("student3_graph_demo_v1", "student3_graph_test_v1"):
        raise ValueError("Adapter currently supports the reviewed synthetic incident namespaces only")
    manifest = load_manifest()
    markers = store._read(READY)
    if len(markers) != 1 or (markers[0].get("version"), markers[0].get("manifest_sha256"),
        markers[0].get("corpus_sha256"), markers[0].get("fixture_sha256")) != (
        SCHEMA_VERSION, manifest_digest(manifest), manifest.corpus_sha256, manifest.graph_fixture_sha256):
        raise RuntimeError("Incident graph is not initialized or is stale")
    roots = store._read(ROOTS, incident_id=incident_id, limit=max_nodes + 1)
    relationships = store._read(RELATIONSHIPS, incident_id=incident_id, limit=max_edges + 1) if roots else []
    return assemble(incident_id, correlation_id, roots, relationships, max_nodes, max_edges, trace_id)


def get_incident_graph(incident_id, correlation_id, *, trace_id=None, max_nodes=100, max_edges=200):
    """Backend-callable synchronous helper. Caller must authorize incident access."""
    assemble(incident_id, correlation_id, [], [], max_nodes, max_edges, trace_id)
    store = connect()
    try:
        return read_incident_graph(store, incident_id, correlation_id, trace_id=trace_id,
                                   max_nodes=max_nodes, max_edges=max_edges)
    finally:
        store.driver.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("incident_id")
    args = parser.parse_args()
    store = None
    try:
        store = connect()
        response = read_incident_graph(store, args.incident_id, "local-incident-view")
    except Exception:
        parser.exit(1, "Incident view failed; verify initialized demo graph, input and service configuration.\n")
    finally:
        if store is not None:
            store.driver.close()
    print(response.model_dump_json(indent=2, exclude_none=True))


if __name__ == "__main__":
    main()
