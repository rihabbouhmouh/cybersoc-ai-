import type { Schemas } from "../api/client";
import { formatDateTime, humanize } from "../lib/format";
import { Badge } from "./Badge";

export function InvestigationCard({ job }: { job: Schemas["InvestigationJob"] }) {
  const result = job.result;
  return (
    <div className="card">
      <div className="row">
        <strong>Investigation {job.job_id}</strong>
        <Badge value={job.status} />
      </div>
      {(job.status === "queued" || job.status === "running") && (
        <p className="muted" role="status">
          {job.status === "queued" ? "Waiting to start…" : "Analysis in progress…"}
        </p>
      )}
      {job.status === "failed" && (
        <p className="notice notice-error" role="alert">
          The investigation did not finish. You can start it again; see the live activity below for the reason.
        </p>
      )}
      {result?.status === "completed" && (
        <>
          <p>
            <strong>{result.classification ? humanize(result.classification) : "Unclassified"}</strong>
            {result.severity && <> · <Badge value={result.severity} /></>}
            {result.confidence != null && <> · confidence {(result.confidence * 100).toFixed(0)}%</>}
          </p>
          <p className="excerpt">{result.summary}</p>
          <p className="muted small">
            Model {result.model_id}
            {result.completed_at ? ` · completed ${formatDateTime(result.completed_at)}` : ""}
          </p>
        </>
      )}
      {result && result.status !== "completed" && <p className="muted">No findings (status: {humanize(result.status)}).</p>}
    </div>
  );
}
