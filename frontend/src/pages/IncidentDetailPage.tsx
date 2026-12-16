import { Link, useParams } from "react-router-dom";
import { useEvidence, useIncident, useIncidentActions, useIncidentGraph, useInvestigation, useStartInvestigation } from "../api/hooks";
import { useIncidentEvents } from "../api/useIncidentEvents";
import { ActionCard } from "../components/ActionCard";
import { Badge } from "../components/Badge";
import { ErrorNotice } from "../components/ErrorNotice";
import { EventTimeline } from "../components/EventTimeline";
import { EvidenceList } from "../components/EvidenceList";
import { GraphView } from "../components/GraphView";
import { InvestigationCard } from "../components/InvestigationCard";
import { formatDateTime } from "../lib/format";

export function IncidentDetailPage() {
  const { incidentId = "" } = useParams();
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
    <section>
      <p><Link to="/">← All incidents</Link></p>
      <h1>{data.title}</h1>
      <p>
        <Badge value={data.severity} /> <Badge value={data.status} />
        <span className="muted small"> · {data.incident_id} · created {formatDateTime(data.created_at)}</span>
      </p>
      <p className="muted small">Alerts: {data.alert_ids.join(", ")}</p>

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
        !job.isError && <p className="muted">No investigation yet.</p>
      )}

      <EventTimeline events={live.events} connected={live.connected} />

      <h2>Recommended actions</h2>
      {actions.isError && <ErrorNotice error={actions.error} title="Could not load the actions" />}
      {actionIds.length === 0 ? (
        <p className="muted">No action proposed.</p>
      ) : (
        <div className="cards">
          {actionIds.map((id) => (
            <ActionCard key={id} actionId={id} incidentId={incidentId} />
          ))}
        </div>
      )}

      <h2>Evidence</h2>
      {evidence.isPending && <p className="muted">Loading evidence…</p>}
      {evidence.isError && <ErrorNotice error={evidence.error} title="Could not load evidence" />}
      {evidence.isSuccess && <EvidenceList items={evidence.data.evidence} />}

      <h2>Graph</h2>
      {graph.isPending && <p className="muted">Loading graph…</p>}
      {graph.isError && <ErrorNotice error={graph.error} title="Could not load the graph view" />}
      {graph.isSuccess && !graph.data.available && (
        <p className="muted">Graph view isn't available right now (no graph backend configured, or no data for this incident).</p>
      )}
      {graph.isSuccess && graph.data.available && (
        <GraphView nodes={graph.data.nodes} edges={graph.data.edges} truncated={graph.data.truncated} />
      )}
    </section>
  );
}
