import type { Schemas } from "../api/client";
import { humanize } from "../lib/format";
import { safeHttpsUrl } from "../lib/safeUrl";

type GraphNode = Schemas["GraphNode"];
type GraphEdge = Schemas["GraphEdge"];

function nodeLabel(nodesById: Map<string, GraphNode>, id: string): string {
  const node = nodesById.get(id);
  return node ? `${node.type} ${node.label}` : id;
}

/** A compact list view, not a canvas diagram: incidents here have at most a handful of nodes
 * (entry alert, a host, a user, a source IP, matched techniques/CVEs), so a grouped list reads
 * faster than a force-directed graph would for this scale, and needs no extra charting library. */
export function GraphView({ nodes, edges, truncated }: { nodes: GraphNode[]; edges: GraphEdge[]; truncated: boolean }) {
  if (nodes.length === 0) return <p className="muted">No graph data for this incident.</p>;

  const nodesById = new Map(nodes.map((node) => [node.id, node]));
  const byType = new Map<string, GraphNode[]>();
  for (const node of nodes) {
    const group = byType.get(node.type) ?? [];
    group.push(node);
    byType.set(node.type, group);
  }

  return (
    <div>
      {truncated && (
        <p className="notice notice-warning">This graph view was truncated (too many nodes or edges to show in full).</p>
      )}
      <ul className="cards">
        {[...byType.entries()].map(([type, group]) => (
          <li key={type} className="card">
            <strong>{humanize(type)}</strong>
            <ul>
              {group.map((node) => {
                const link = safeHttpsUrl(node.data?.source_url);
                return (
                  <li key={node.id}>
                    {node.label}
                    {node.data?.note && <span className="muted small"> — {node.data.note}</span>}
                    {link && (
                      <>
                        {" "}
                        <a href={link} target="_blank" rel="noopener noreferrer">
                          reference
                        </a>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
      </ul>
      {edges.length > 0 && (
        <>
          <h3>Relationships</h3>
          <ul className="timeline">
            {edges.map((edge) => (
              <li key={edge.id}>
                <span className="muted small">
                  {nodeLabel(nodesById, edge.source)} · {humanize(edge.type)} → {nodeLabel(nodesById, edge.target)}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
