import { useState } from "react";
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
  const [search, setSearch] = useState("");
  const [params, setParams] = useSearchParams();
  const filters: IncidentFilters = {
    status: pick(params.get("status"), STATUS_LABELS),
    severity: pick(params.get("severity"), SEVERITY_LABELS),
  };
  const query = useIncidents(filters);
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];

  const term = search.trim().toLowerCase();
  const visible = items.filter(item => !term || [item.title, item.incident_id].some(value => value.toLowerCase().includes(term)));
  const severe = items.filter(item => item.severity === "high" || item.severity === "critical").length;
  const awaiting = items.filter(item => item.status === "awaiting_approval").length;

  function setFilter(name: "status" | "severity", value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    setParams(next);
  }

  return (
    <section className="incident-list">
      <div className="page-heading">
        <div><h1>Incidents</h1><p className="muted">Monitor alerts, investigate evidence and review proposed responses.</p></div>
        <button type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>{query.isFetching ? "Refreshing…" : "Refresh"}</button>
      </div>

      {query.isSuccess && <section className="snapshot" aria-label="Loaded incident summary">
        <div className="snapshot-heading">Current loaded results <span className="muted small">· Not global statistics</span></div>
        <div className="snapshot-grid">
          <div className="snapshot-card"><span>Loaded incidents</span><strong>{items.length}</strong></div>
          <div className="snapshot-card risk"><span>High / critical</span><strong>{severe}</strong></div>
          <div className="snapshot-card review"><span>Awaiting approval</span><strong>{awaiting}</strong></div>
        </div>
      </section>}

      <div className="list-panel">
      <div className="filters">
        <label className="incident-search">
          Search loaded incidents
          <input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Incident title or ID" />
        </label>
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

      {items.length > 0 && visible.length === 0 && <p className="muted">No loaded incidents match this search.</p>}
      {visible.length > 0 && (
        <div className="table-scroll"><table className="table">
          <thead>
            <tr>
              <th>Incident</th>
              <th>Severity</th>
              <th>Status</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((incident) => (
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
        </table></div>
      )}

      {query.isSuccess && items.length > 0 && <p className="muted small list-count">Showing {visible.length} of {items.length} loaded incidents{query.hasNextPage ? " · More available" : ""}</p>}
      {query.hasNextPage && (
        <button type="button" onClick={() => void query.fetchNextPage()} disabled={query.isFetchingNextPage}>
          {query.isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
      </div>
    </section>
  );
}
