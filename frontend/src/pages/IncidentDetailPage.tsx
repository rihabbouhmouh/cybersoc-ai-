import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useEvidence, useIncident, useIncidentActions, useIncidentGraph, useInvestigation, useStartInvestigation } from "../api/hooks";
import { useIncidentEvents } from "../api/useIncidentEvents";
import { ActionCard } from "../components/ActionCard";
import { Badge } from "../components/Badge";
import { ErrorNotice } from "../components/ErrorNotice";
import { EventTimeline } from "../components/EventTimeline";
import { EvidenceList } from "../components/EvidenceList";
import { GraphView } from "../components/GraphView";
import { IncidentReportButton } from "../components/IncidentReportButton";
import { InvestigationCard } from "../components/InvestigationCard";
import { formatDateTime } from "../lib/format";

type DetailView = "overview" | "evidence" | "topology";

export function IncidentDetailPage() {
  const { incidentId = "" } = useParams();
  return <IncidentWorkspace key={incidentId} incidentId={incidentId} />;
}

function IncidentWorkspace({ incidentId }: { incidentId: string }) {
  const [view, setView] = useState<DetailView>("overview");
  const incident = useIncident(incidentId);
  const job = useInvestigation(incident.data?.current_investigation_id);
  const evidence = useEvidence(incidentId);
  const graph = useIncidentGraph(incidentId);
  const start = useStartInvestigation(incidentId);
  const live = useIncidentEvents(incidentId);
  const actions = useIncidentActions(incidentId, `${job.data?.job_id ?? ""}:${job.data?.status ?? ""}`);

  if (incident.isPending) return <p className="muted">Loading incident…</p>;
  if (incident.isError) {
    return (
      <section>
        <p><Link to="/">← All incidents</Link></p>
        <ErrorNotice error={incident.error} title="Could not load this incident" />
      </section>
    );
  }

  const data = incident.data;
  const closed = data.status === "resolved" || data.status === "closed";
  const inProgress = job.data?.status === "queued" || job.data?.status === "running" || data.status === "investigating";
  const actionIds = actions.data?.items.map((item) => item.proposal.action_id) ?? [];

  return (
    <section className="incident-detail case-workspace">
      <Link className="case-back" to="/">← All incidents</Link>
      <div className="case-header">
        <div className="case-title">
          <div className="case-identity"><span className="muted small">{data.incident_id}</span><Badge value={data.severity} /><Badge value={data.status} /></div>
          <h1>{data.title}</h1>
          <p className="muted small">Created {formatDateTime(data.created_at)}</p>
          <IncidentReportButton incidentId={incidentId} ready={Boolean(!inProgress && job.data?.result &&
            (job.data.status === "completed" || job.data.status === "needs_review"))} />
        </div>
        <div className="case-metrics" aria-label="Incident summary">
          <div><span>Alerts</span><strong>{data.alert_ids.length}</strong></div>
          <div><span>Evidence</span><strong>{evidence.isSuccess ? evidence.data.evidence.length : "—"}</strong></div>
          <div><span>Actions</span><strong>{actions.isSuccess ? actionIds.length : "—"}</strong></div>
        </div>
        {data.alert_ids.length > 0 && <details className="case-alerts">
          <summary>Alert identifiers ({data.alert_ids.length})</summary>
          <ul>{data.alert_ids.map(id => <li key={id}>{id}</li>)}</ul>
        </details>}
      </div>

      <div className="case-navigation" role="group" aria-label="Incident sections">
        <button type="button" aria-pressed={view === "overview"} aria-controls="case-overview" onClick={() => setView("overview")}>Overview</button>
        <button type="button" aria-pressed={view === "evidence"} aria-controls="case-evidence" onClick={() => setView("evidence")}>Evidence {evidence.isSuccess && <span className="case-count">{evidence.data.evidence.length}</span>}</button>
        <button type="button" aria-pressed={view === "topology"} aria-controls="case-topology" onClick={() => setView("topology")}>Topology</button>
      </div>

      <div id="case-overview" className="detail-grid case-overview" hidden={view !== "overview"}>
        <section className="detail-panel investigation-panel">
          <div className="section-head">
            <h2>Investigation</h2>
            <button type="button" className="primary" disabled={closed || inProgress || start.isPending} onClick={() => start.mutate()}>
              {start.isPending ? "Starting…" : inProgress ? "In progress…" : data.current_investigation_id ? "Run again" : "Start investigation"}
            </button>
          </div>
          {start.isError && <ErrorNotice error={start.error} title="Could not start the investigation" />}
          {job.isError && <ErrorNotice error={job.error} title="Could not load the investigation" />}
          {job.data ? (
            <InvestigationCard job={job.data} incidentId={incidentId} />
          ) : (
            !job.isError && <p className="muted">{data.current_investigation_id && job.isPending ? "Loading investigation…" : "No investigation yet."}</p>
          )}
        </section>
        <div className="detail-panel activity-panel">
          <EventTimeline events={live.events} connected={live.connected} />
        </div>
        <section className="detail-panel actions-panel">
          <h2>Recommended actions</h2>
          {actions.isError && <ErrorNotice error={actions.error} title="Could not load the actions" />}
          {actions.isPending && <p className="muted">Loading actions…</p>}
          {actions.isSuccess && actionIds.length === 0 && <p className="muted">No action proposed.</p>}
          {actionIds.length > 0 && (
            <div className="cards">
              {actionIds.map((id) => (
                <ActionCard key={id} actionId={id} incidentId={incidentId} />
              ))}
            </div>
          )}
        </section>
      </div>
      <section id="case-evidence" className="detail-panel case-evidence" hidden={view !== "evidence"}>
        <div className="case-section-heading">
          <h2>Retrieved evidence</h2>
          <p className="muted small">Relevance is a retrieval score, not the AI's classification confidence.</p>
        </div>
        {evidence.isPending && <p className="muted">Loading evidence…</p>}
        {evidence.isError && <ErrorNotice error={evidence.error} title="Could not load evidence" />}
        {evidence.isSuccess && <EvidenceList items={evidence.data.evidence} />}
      </section>
      <section id="case-topology" className="detail-panel case-topology" hidden={view !== "topology"}>
        <h2>Incident graph</h2>
        {graph.isPending && <p className="muted">Loading graph…</p>}
        {graph.isError && <ErrorNotice error={graph.error} title="Could not load the graph view" />}
        {graph.isSuccess && !graph.data.available && (
          <p className="muted">Graph view isn't available right now (no graph backend configured, or no data for this incident).</p>
        )}
        {graph.isSuccess && graph.data.available && (
          <GraphView nodes={graph.data.nodes} edges={graph.data.edges} truncated={graph.data.truncated} />
        )}
      </section>
    </section>
  );
}
