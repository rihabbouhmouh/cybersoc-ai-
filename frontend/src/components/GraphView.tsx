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

function GraphDiagram({ nodes, edges }: {
  nodes: GraphNode[];
  edges: GraphEdge[];
}) {
  const ordered = [...nodes].sort((a, b) => {
    const rank = (type: string) =>
      type === "IP" ? 0 : type === "Alert" ? 1 :
      type === "Host" ? 2 : 3;
    return rank(a.type) - rank(b.type);
  });

  const columns = Math.min(ordered.length, 4);
  const rows = Math.ceil(ordered.length / columns);
  const width = Math.max(720, columns * 240);
  const height = Math.max(300, rows * 220);

  const positions = new Map(ordered.map((node, i) => [
    node.id,
    {
      x: ((i % columns) + 0.5) * width / columns,
      y: (Math.floor(i / columns) + 0.5) * height / rows,
    },
  ]));

  const color = (type: string) =>
    type === "IP" ? "#3b82f6" :
    type === "Alert" ? "#ef4444" :
    type === "Host" ? "#22c55e" : "#a855f7";

  return (
    <div className="topology-canvas">
      <div className="topology-caption">
        <strong>Incident topology</strong>
        <span className="muted small">{nodes.length} nodes · {edges.length} edges</span>
      </div>
      <div className="topology-scroll">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width="100%"
        className="topology-svg"
        role="img"
        aria-label="Incident topology graph"
      >
        <defs>
          <marker id="incident-arrow"
            markerWidth="8" markerHeight="8"
            refX="7" refY="4" orient="auto">
            <path d="M0 0 L7 4 L0 8Z" fill="#94a3b8" />
          </marker>
        </defs>

        {edges.map(edge => {
          const a = positions.get(edge.source);
          const b = positions.get(edge.target);
          if (!a || !b) return null;

          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const distance = Math.hypot(dx, dy);
          if (!distance) return null;

          const ux = dx / distance;
          const uy = dy / distance;

          return (
            <g key={edge.id}>
              <line
                x1={a.x + ux * 65}
                y1={a.y + uy * 65}
                x2={b.x - ux * 70}
                y2={b.y - uy * 70}
                stroke="#94a3b8"
                strokeWidth="2"
                markerEnd="url(#incident-arrow)"
              />
              <text
                x={(a.x + b.x) / 2}
                y={(a.y + b.y) / 2 - 14}
                fill="currentColor"
                textAnchor="middle"
                fontSize="10"
              >
                {humanize(edge.type)}
              </text>
            </g>
          );
        })}

        {ordered.map(node => {
          const p = positions.get(node.id)!;
          const c = color(node.type);
          const words = node.label.split(" ");
          const lines: string[] = [];
          let line = "";

          for (const word of words) {
            if (line && (line + " " + word).length > 18) {
              lines.push(line);
              line = word;
            } else {
              line = line ? line + " " + word : word;
            }
          }
          if (line) lines.push(line);

          return (
            <g key={node.id}>
              <title>{node.type}: {node.label}</title>
              <circle
                cx={p.x} cy={p.y} r="65"
                fill={c} fillOpacity="0.12"
                stroke={c} strokeWidth="2"
              />
              <text x={p.x} y={p.y - 18}
                textAnchor="middle"
                fill={c}
                fontWeight="bold"
                fontSize="14">
                {humanize(node.type)}
              </text>
              {lines.slice(0, 3).map((label, i) => (
                <text key={i}
                  x={p.x} y={p.y + 5 + i * 15}
                  textAnchor="middle"
                  fill="currentColor"
                  fontSize="11">
                  {label.length > 20
                    ? label.slice(0, 17) + "..."
                    : label}
                </text>
              ))}
            </g>
          );
        })}
      </svg>
      </div>
    </div>
  );
}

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
      <GraphDiagram nodes={nodes} edges={edges} />
      <ul className="cards topology-entities">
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
          <ul className="timeline topology-relationships">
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
