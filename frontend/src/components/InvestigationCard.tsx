import type { Schemas } from "../api/client";
import { ApiError } from "../api/client";
import { useReviewInvestigation } from "../api/hooks";
import { formatDateTime, humanize } from "../lib/format";
import { Badge } from "./Badge";
import { ErrorNotice } from "./ErrorNotice";

const FINISHED_WITH_FINDINGS: Schemas["InvestigationStatus"][] = ["completed", "needs_review"];

export function InvestigationCard({ job, incidentId }: { job: Schemas["InvestigationJob"]; incidentId: string }) {
  const result = job.result;
  const review = useReviewInvestigation(job.job_id, incidentId);
  const needsReview = job.status === "needs_review";
  const unreviewed = needsReview && !job.reviewed_at;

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
      {needsReview && (
        <p className={`notice ${unreviewed ? "notice-warning" : "notice-ok"}`} role="status">
          {unreviewed
            ? "Provisional classification: no calibrated confidence score is available yet. An analyst must review this investigation before any of its proposed actions can be approved (rejecting is still allowed)."
            : `Reviewed by ${job.reviewed_by} at ${job.reviewed_at ? formatDateTime(job.reviewed_at) : "-"}. Its proposed actions can now be approved.`}
        </p>
      )}
      {result && FINISHED_WITH_FINDINGS.includes(result.status) && (
        <>
          <p>
            <strong>{result.classification ? humanize(result.classification) : "Unclassified"}</strong>
            {result.severity && <> · <Badge value={result.severity} /></>}
            {result.confidence != null ? (
              <> · confidence {(result.confidence * 100).toFixed(0)}%</>
            ) : (
              needsReview && <> · confidence unknown (provisional)</>
            )}
          </p>
          <p className="excerpt">{result.summary}</p>
          <p className="muted small">
            Model {result.model_id}
            {result.completed_at ? ` · completed ${formatDateTime(result.completed_at)}` : ""}
          </p>
        </>
      )}
      {result && !FINISHED_WITH_FINDINGS.includes(result.status) && (
        <p className="muted">No findings (status: {humanize(result.status)}).</p>
      )}

      {unreviewed && (
        <div className="buttons">
          <button type="button" className="primary" disabled={review.isPending} onClick={() => review.mutate(undefined)}>
            {review.isPending ? "Marking reviewed…" : "Mark reviewed"}
          </button>
        </div>
      )}
      {review.isError && (
        <ErrorNotice
          error={review.error}
          title={review.error instanceof ApiError && review.error.status === 409 ? "Could not mark as reviewed" : "Unexpected error"}
        />
      )}
    </div>
  );
}
