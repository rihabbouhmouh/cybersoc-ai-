import { Link, useParams } from "react-router-dom";
import { useEvidence, useIncident, useInvestigation, useStartInvestigation } from "../api/hooks";
import { ActionCard } from "../components/ActionCard";
import { Badge } from "../components/Badge";
import { ErrorNotice } from "../components/ErrorNotice";
import { EvidenceList } from "../components/EvidenceList";
import { InvestigationCard } from "../components/InvestigationCard";
import { formatDateTime } from "../lib/format";

export function IncidentDetailPage() {
  const { incidentId = "" } = useParams();
  const incident = useIncident(incidentId);
  const job = useInvestigation(incident.data?.current_investigation_id);
  const evidence = useEvidence(incidentId);
  const start = useStartInvestigation(incidentId);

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
  const actionIds = job.data?.result?.action_proposal_ids ?? [];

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
        <button type="button" className="primary" disabled={closed || start.isPending} onClick={() => start.mutate()}>
          {start.isPending ? "Starting…" : data.current_investigation_id ? "Run again" : "Start investigation"}
        </button>
      </div>
      {start.isError && <ErrorNotice error={start.error} title="Could not start the investigation" />}
      {job.isError && <ErrorNotice error={job.error} title="Could not load the investigation" />}
      {job.data ? <InvestigationCard job={job.data} /> : !job.isError && <p className="muted">No investigation yet.</p>}

      <h2>Recommended actions</h2>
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
    </section>
  );
}
