import { useState } from "react";
import { Link } from "react-router-dom";
import type { Schemas } from "../api/client";
import { useAnalyticsOverview, type AnalyticsPeriod } from "../api/hooks";
import { Badge } from "../components/Badge";
import { ErrorNotice } from "../components/ErrorNotice";
import { formatDateTime, humanize } from "../lib/format";

type Count = Schemas["CountItem"];
type Overview = Schemas["AnalyticsOverview"];
type Duration = Schemas["DurationMetric"];
const PERIODS: { value: AnalyticsPeriod; label: string }[] = [
  { value: "7d", label: "7 days" }, { value: "30d", label: "30 days" }, { value: "12mo", label: "12 months" },
];
const SEVERITY_COLORS: Record<string, string> = {
  critical: "#fb8294", high: "#f3b66e", medium: "#e8d36b", low: "#67b7ed", informational: "#7d96b4",
};
const number = (value: number) => value.toLocaleString("en-GB");
const asCount = (items: Count[], key: string) => items.find(item => item.key === key)?.count ?? 0;

function Kpi({ label, value, caption, tone }: { label: string; value: number; caption: string; tone: string }) {
  return <div className={`analytics-kpi analytics-${tone}`}>
    <span className="kpi-label">{label}</span>
    <strong className="kpi-number">{number(value)}</strong>
    <span className="muted small">{caption}</span>
  </div>;
}

function bucketLabel(key: string, period: AnalyticsPeriod) {
  const date = new Date(period === "12mo" ? `${key}-01T00:00:00Z` : `${key}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? key : new Intl.DateTimeFormat("en-GB", {
    month: "short", ...(period === "12mo" ? { year: "2-digit" } : { day: "numeric" }), timeZone: "UTC",
  }).format(date);
}

function TrendChart({ items, period }: { items: Count[]; period: AnalyticsPeriod }) {
  const [selected, setSelected] = useState<string | null>(null);
  const active = items.find(item => item.key === selected) ?? items[items.length - 1];
  const largest = Math.max(0, ...items.map(item => item.count));
  const step = Math.max(1, Math.ceil(largest / 4));
  const ceiling = step * 4;
  const labelEvery = items.length > 12 ? 5 : items.length > 7 ? 2 : 1;
  return <section className="analytics-panel trend-panel" aria-label="Incident trend">
    <div className="analytics-panel-head"><div><h2>Incident activity</h2><p className="muted small">Incidents created per {period === "12mo" ? "month" : "day"} · UTC</p></div>
      {active && <div className="trend-selected" aria-live="polite"><strong>{number(active.count)}</strong><span>{bucketLabel(active.key, period)}</span></div>}
    </div>
    <div className="trend-layout">
      <div className="trend-axis" aria-hidden="true">{[4, 3, 2, 1, 0].map(n => <span key={n}>{number(n * step)}</span>)}</div>
      <div className="trend-grid">
        <div className="trend-bars" style={{ gridTemplateColumns: `repeat(${Math.max(1, items.length)}, minmax(0, 1fr))` }}>
          {items.map(item => <button key={item.key} type="button"
            aria-label={`${item.key}: ${item.count} incidents`} aria-pressed={active?.key === item.key}
            title={`${item.key}: ${item.count} incidents`} onClick={() => setSelected(item.key)}
            className={`trend-bar-btn${active?.key === item.key ? " active" : ""}`}>
            <span className="trend-bar" style={{ height: `${item.count / ceiling * 100}%` }} />
          </button>)}
        </div>
        <div className="trend-labels" style={{ gridTemplateColumns: `repeat(${Math.max(1, items.length)}, minmax(0, 1fr))` }} aria-hidden="true">
          {items.map((item, i) => <span key={item.key}>{i % labelEvery === 0 || (i === items.length - 1 && items.length % labelEvery !== 1) ? bucketLabel(item.key, period) : ""}</span>)}
        </div>
      </div>
    </div>
    {largest === 0 && <p className="muted small">No incidents created in this period.</p>}
  </section>;
}

function SeverityChart({ items, total }: { items: Count[]; total: number }) {
  const ordered = [...items].reverse();
  let cursor = 0;
  const stops = ordered.filter(item => item.count > 0).map(item => {
    const from = cursor;
    cursor += item.count / Math.max(total, 1) * 100;
    return `${SEVERITY_COLORS[item.key] ?? "#7d96b4"} ${from}% ${cursor}%`;
  });
  return <section className="analytics-panel severity-panel">
    <div className="analytics-panel-head"><div><h2>Severity distribution</h2><p className="muted small">Current severity of incidents in period</p></div></div>
    <div className="severity-chart-layout">
      <div className="severity-ring" style={{ background: stops.length ? `conic-gradient(${stops.join(", ")})` : "#2a3950" }} aria-hidden="true">
        <div><strong>{number(total)}</strong><span>Incidents</span></div>
      </div>
      <ul className="severity-legend" aria-label="Severity counts">
        {ordered.map(item => <li key={item.key}><span className="severity-dot" style={{ background: SEVERITY_COLORS[item.key] ?? "#7d96b4" }} />
          <span>{humanize(item.key)}</span><strong>{number(item.count)}</strong></li>)}
      </ul>
    </div>
    {!total && <p className="muted small">No severity distribution yet.</p>}
  </section>;
}

function Distribution({ items, label }: { items: Count[]; label: string }) {
  const max = Math.max(1, ...items.map(item => item.count));
  return <ul className="analytics-distribution" aria-label={label}>
    {items.map(item => <li key={item.key}>
      <div><span>{humanize(item.key)}</span><strong>{number(item.count)}</strong></div>
      <div className="distribution-track" aria-hidden="true"><span style={{ width: `${item.count / max * 100}%` }} /></div>
    </li>)}
  </ul>;
}

function ClassificationChart({ items }: { items: Overview["by_classification"] }) {
  const max = Math.max(1, ...items.map(item => item.count));
  return <section className="analytics-panel">
    <div className="analytics-panel-head"><div><h2>Investigation classifications</h2><p className="muted small">One current finding per incident; hypotheses, not confirmed attacks.</p></div></div>
    {items.length === 0 ? <p className="muted">No incidents in this period.</p> : <ul className="analytics-distribution classification-list">
      {items.map(item => <li key={item.classification === null ? "none" : `classification:${item.classification}`}>
        <div><span>{item.classification === null ? "No current finding" : humanize(item.classification)}</span><strong>{number(item.count)}</strong></div>
        <div className="distribution-track" aria-hidden="true">
          <span className="distribution-provisional" style={{ width: `${item.provisional_count / max * 100}%` }} />
          <span style={{ width: `${(item.count - item.provisional_count) / max * 100}%` }} />
        </div>
        {item.provisional_count > 0 && <span className="muted small">{number(item.provisional_count)} provisional (including reviewed)</span>}
      </li>)}
    </ul>}
  </section>;
}

function metricDuration(metric: Duration) {
  const seconds = metric.average_seconds;
  if (seconds === null) return "—";
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)} min`;
  if (seconds < 86400) return `${(seconds / 3600).toFixed(1)} h`;
  return `${(seconds / 86400).toFixed(1)} d`;
}

function OverviewMetrics({ data }: { data: Overview }) {
  const approved = asCount(data.decisions, "approved");
  const rejected = asCount(data.decisions, "rejected");
  const succeeded = asCount(data.sandbox_executions, "succeeded");
  const failed = asCount(data.sandbox_executions, "failed");
  return <>
    <div className="analytics-kpis">
      <Kpi label="Total incidents" value={data.total_incidents} caption="Created in selected period" tone="cyan" />
      <Kpi label="Unresolved" value={data.active_incidents} caption="Not resolved or closed (includes failed)" tone="blue" />
      <Kpi label="High / critical" value={data.high_critical} caption="Current severity" tone="red" />
      <Kpi label="Resolved / closed" value={data.resolved_or_closed} caption="Workflow completion only" tone="green" />
    </div>
    <div className="analytics-primary-grid">
      <TrendChart key={data.period} items={data.trend} period={data.period} />
      <SeverityChart items={data.by_severity} total={data.total_incidents} />
    </div>
    <div className="analytics-workflow-grid">
      <section className="analytics-panel workflow-panel">
        <h2>Human review & approval</h2>
        <div className="workflow-metrics">
          <div><strong>{number(data.review_pending)}</strong><span>Investigations needing review</span></div>
          <div><strong>{number(data.awaiting_approval)}</strong><span>Incidents awaiting approval</span></div>
        </div>
        <div className="workflow-detail"><span>Recorded decisions</span><strong>{number(approved)} approved · {number(rejected)} rejected</strong></div>
        <div className="workflow-detail"><span>Sandbox execution</span><strong>{number(succeeded)} succeeded · {number(failed)} failed</strong></div>
      </section>
      <section className="analytics-panel workflow-panel">
        <h2>Average durations</h2>
        <div className="workflow-metrics duration-metrics">
          <div><strong>{metricDuration(data.investigation_duration)}</strong><span>Current investigation</span><small>{data.investigation_duration.samples} valid sample(s)</small></div>
          <div><strong>{metricDuration(data.resolution_duration)}</strong><span>Recorded resolution</span><small>{data.resolution_duration.samples} valid sample(s)</small></div>
        </div>
        <p className="muted small">From job creation to finding, or incident creation to latest recorded resolution. Missing timestamps are excluded.</p>
      </section>
    </div>
    <div className="analytics-secondary-grid">
      <ClassificationChart items={data.by_classification} />
      <section className="analytics-panel">
        <h2>Incident status</h2>
        <Distribution items={data.by_status} label="Incident status counts" />
      </section>
      <section className="analytics-panel">
        <h2>Action status</h2>
        <Distribution items={data.actions_by_status} label="Action status counts" />
      </section>
    </div>
    <section className="analytics-panel recent-panel">
      <div className="analytics-panel-head"><div><h2>Recent incidents</h2><p className="muted small">Latest incidents created in selected period</p></div><Link to="/">View all incidents →</Link></div>
      {data.recent_incidents.length === 0 ? <p className="muted">No incidents in this period.</p> : <div className="table-scroll">
        <table className="table"><thead><tr><th>Incident</th><th>Severity</th><th>Status</th><th>Created (UTC)</th></tr></thead>
          <tbody>{data.recent_incidents.map(item => <tr key={item.incident_id}>
            <td><Link to={`/incidents/${encodeURIComponent(item.incident_id)}`}>{item.title}</Link><div className="muted small">{item.incident_id}</div></td>
            <td><Badge value={item.severity} /></td><td><Badge value={item.status} /></td><td>{formatDateTime(item.created_at)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    </section>
  </>;
}

export function AnalyticsPage() {
  const [period, setPeriod] = useState<AnalyticsPeriod>("30d");
  const query = useAnalyticsOverview(period);
  return <section className="analytics-page">
    <div className="analytics-heading">
      <div><h1>Security overview</h1><p className="muted">Incident activity, investigation outcomes and SOC response workflow.</p></div>
      <div className="analytics-controls">
        <div role="group" aria-label="Analytics period" className="period-selector">
          {PERIODS.map(item => <button type="button" key={item.value} aria-pressed={period === item.value} onClick={() => setPeriod(item.value)}>{item.label}</button>)}
        </div>
        <button type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>{query.isFetching ? "Refreshing…" : "Refresh"}</button>
      </div>
    </div>
    {query.isPending && <p className="muted" role="status">Loading security statistics…</p>}
    {query.isError && <ErrorNotice error={query.error} title="Could not load security statistics" />}
    {query.data && <div className="analytics-content">
      <div className="analytics-scope">
        <span><strong>Incident creation period:</strong> {formatDateTime(query.data.from_at)} – {formatDateTime(query.data.as_of)}</span>
        <span className="muted">Refreshes every 30s while visible · {query.isError ? "Showing last successful data" : "Database snapshot"}</span>
      </div>
      <OverviewMetrics data={query.data} />
    </div>}
  </section>;
}
