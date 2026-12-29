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
    <div className="card investigation-findings">
      <div className="row">
        <div className="findings-heading"><strong>Investigation findings</strong><span className="muted small">{job.job_id}</span></div>
        {needsReview && !unreviewed
          ? <span className="badge badge-completed" title="Investigation status: needs_review; human review recorded">Reviewed</span>
          : <Badge value={job.status} />}
      </div>
      {(job.status === "queued" || job.status === "running") && (
        <p className="muted" role="status">
          {job.status === "queued" ? "Waiting to start…" : "Analysis in progress…"}
        </p>
      )}
      {job.status === "failed" && (
        <p className="notice notice-error" role="alert">
          The investigation did not finish. You can start it again; see the live activity for the reason.
        </p>
      )}
      {needsReview && (
        <p className={`notice ${unreviewed ? "notice-warning" : "notice-ok"}`} role="status">
          {unreviewed
            ? "Provisional classification: no calibrated confidence score is available yet. An analyst must review this investigation before any of its proposed actions can be approved (rejecting is still allowed)."
            : `Reviewed by ${job.reviewed_by} at ${job.reviewed_at ? formatDateTime(job.reviewed_at) : "-"}. Human review recorded.`}
        </p>
      )}
      {result && FINISHED_WITH_FINDINGS.includes(result.status) && (
        <>
          <dl className="findings-metrics">
            <div><dt>Classification</dt><dd>{result.classification ? humanize(result.classification) : "Unclassified"}</dd></div>
            <div><dt>Severity</dt><dd>{result.severity ? <Badge value={result.severity} /> : "Unknown"}</dd></div>
            <div><dt>AI confidence</dt><dd>{result.confidence != null
              ? `${(result.confidence * 100).toFixed(0)}%`
              : needsReview ? "Unknown (provisional)" : "Not available"}</dd></div>
            <div><dt>Model</dt><dd>{result.model_id}</dd></div>
          </dl>
          <div className="findings-summary">
            <strong>Summary</strong>
            <p className="excerpt">{result.summary}</p>
          </div>
          {result.completed_at && <p className="muted small">Completed {formatDateTime(result.completed_at)}</p>}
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
