import { useAuth } from "../auth/AuthContext";

// Grafana (infra built by Student 1) is bound to 127.0.0.1 with its own admin login -- it is a
// separate system with its own credentials, not something this app grants access to. What this
// page controls is purely navigational: whether the SOC assistant points a given role at it at
// all. Opening in a new tab (rather than an iframe) avoids depending on Grafana's own embedding
// and cookie configuration, which is Student 1's infra to manage, not this app's.
const GRAFANA_URL = (import.meta.env.VITE_GRAFANA_URL as string | undefined) ?? "http://localhost:3000";

const DASHBOARDS = [
  {
    uid: "cybersoc-model-inference",
    title: "Model Inference",
    description: "LLM/SLM latency, token throughput and health-check status.",
  },
  {
    uid: "cybersoc-service-logs",
    title: "Service Logs",
    description: "Log volume by service, for spotting noisy or failing components.",
  },
];

export function ObservabilityPage() {
  const { session } = useAuth();
  const allowed = session?.role === "analyst" || session?.role === "admin";

  return (
    <section>
      <h1>Observability</h1>
      <p className="muted">Grafana dashboards (metrics and logs), run by the platform infrastructure.</p>

      {!allowed ? (
        <p className="notice" role="status">
          Your role ({session?.role}) does not include Grafana access. Analysts and admins can open
          dashboards from here; ask an admin if you believe this is wrong.
        </p>
      ) : (
        <ul className="dashboard-list">
          {DASHBOARDS.map((dashboard) => (
            <li key={dashboard.uid} className="dashboard-item">
              <div>
                <strong>{dashboard.title}</strong>
                <p className="muted small">{dashboard.description}</p>
              </div>
              <a
                href={`${GRAFANA_URL}/d/${dashboard.uid}`}
                target="_blank"
                rel="noreferrer noopener"
                className="primary"
              >
                Open in Grafana ↗
              </a>
            </li>
          ))}
        </ul>
      )}

      <p className="muted small">
        Grafana has its own sign-in, separate from this app -- opening a dashboard may ask you to
        log in there the first time.
      </p>
    </section>
  );
}
