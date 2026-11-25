import { Link, useSearchParams } from "react-router-dom";
import { useIncidents, type IncidentFilters, type IncidentStatus, type Severity } from "../api/hooks";
import { Badge } from "../components/Badge";
import { ErrorNotice } from "../components/ErrorNotice";
import { formatDateTime } from "../lib/format";

// Record<...> makes the compiler fail if the API adds a value that this screen does not know.
const STATUS_LABELS: Record<IncidentStatus, string> = {
  new: "New",
  investigating: "Investigating",
  awaiting_approval: "Awaiting approval",
  responding: "Responding",
  resolved: "Resolved",
  closed: "Closed",
  failed: "Failed",
};
const SEVERITY_LABELS: Record<Severity, string> = {
  informational: "Informational",
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

function pick<T extends string>(value: string | null, allowed: Record<T, string>): T | undefined {
  return value !== null && value in allowed ? (value as T) : undefined;
}

export function IncidentListPage() {
  const [params, setParams] = useSearchParams();
  const filters: IncidentFilters = {
    status: pick(params.get("status"), STATUS_LABELS),
    severity: pick(params.get("severity"), SEVERITY_LABELS),
  };
  const query = useIncidents(filters);
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];

  function setFilter(name: "status" | "severity", value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next);
  }

  return (
    <section>
      <h1>Incidents</h1>
      <div className="filters">
        <label>
          Status
          <select value={filters.status ?? ""} onChange={(e) => setFilter("status", e.target.value)}>
            <option value="">All</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label>
          Severity
          <select value={filters.severity ?? ""} onChange={(e) => setFilter("severity", e.target.value)}>
            <option value="">All</option>
            {Object.entries(SEVERITY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
      </div>

      {query.isPending && <p className="muted">Loading incidents…</p>}
      {query.isError && <ErrorNotice error={query.error} title="Could not load incidents" />}
      {query.isSuccess && items.length === 0 && <p className="muted">No incidents match these filters.</p>}

      {items.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th>Incident</th>
              <th>Severity</th>
              <th>Status</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {items.map((incident) => (
              <tr key={incident.incident_id}>
                <td>
                  <Link to={`/incidents/${encodeURIComponent(incident.incident_id)}`}>{incident.title}</Link>
                  <div className="muted small">{incident.incident_id}</div>
                </td>
                <td><Badge value={incident.severity} /></td>
                <td><Badge value={incident.status} /></td>
                <td>{formatDateTime(incident.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {query.hasNextPage && (
        <button type="button" onClick={() => void query.fetchNextPage()} disabled={query.isFetchingNextPage}>
          {query.isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
    </section>
  );
}
