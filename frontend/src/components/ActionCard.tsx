import { useRef, useState } from "react";
import { ApiError, newId, type Schemas } from "../api/client";
import { useAction, useDecideAction } from "../api/hooks";
import { useAuth } from "../auth/AuthContext";
import { formatDateTime, formatRemaining, humanize, paramLabel } from "../lib/format";
import { useNow } from "../lib/useNow";
import { Badge } from "./Badge";
import { ErrorNotice } from "./ErrorNotice";

type Choice = Schemas["DecisionType"];

// Record<...> fails the build if the API adds an action type this screen has no label for.
const ACTION_LABELS: Record<Schemas["ActionType"], string> = {
  block_ip_temporarily: "Block IP temporarily",
  isolate_host: "Isolate host",
  disable_account: "Disable account",
  create_ticket: "Create ticket",
  add_to_watchlist: "Add to watchlist",
};

/** What the analyst saw when they clicked: the hash that will be sent is this one. */
interface Snapshot {
  choice: Choice;
  hash: string;
  summary: string;
}

export function decisionErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Unexpected error. Nothing was recorded.";
  switch (error.code) {
    case "ACTION_HASH_MISMATCH":
      return "This proposal changed after you opened it. Nothing was decided. Review the updated proposal and decide again.";
    case "ACTION_EXPIRED":
      return "The approval window has closed. This proposal expired and cannot be approved.";
    case "ACTION_ALREADY_DECIDED":
      return "This action was already decided.";
    case "REVIEW_REQUIRED":
      return "This action's investigation is provisional and needs analyst review before it can be approved. You can still reject it.";
    case "FORBIDDEN":
      return "You are not allowed to decide on this action.";
    case "RATE_LIMITED":
      return "Too many attempts. Wait a moment and try again.";
    case "NETWORK_ERROR":
      return "Could not reach the server. Your decision was not recorded. You can safely try again.";
    default:
      return error.retryable ? "The server had a problem. Your decision was not recorded. You can safely try again." : error.message;
  }
}

export function ActionCard({ actionId, incidentId }: { actionId: string; incidentId: string }) {
  const action = useAction(actionId);
  const decide = useDecideAction(actionId, incidentId);
  const { session } = useAuth();
  const now = useNow();
  const [comment, setComment] = useState("");
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  // One decision_id per attempt: a retry after a network error reuses it, so the server
  // recognises the same decision (idempotency). A new one is made after a definitive refusal.
  const decisionId = useRef(newId("dec"));

  if (action.isPending) return <div className="card muted">Loading action…</div>;
  if (action.isError) return <ErrorNotice error={action.error} title="Could not load this action" />;

  const { proposal, decision, execution } = action.data;
  const expiresAt = Date.parse(proposal.expires_at);
  const expired = expiresAt <= now;
  const pending = proposal.status === "pending_approval";
  const canDecide = pending && !expired && Boolean(proposal.proposal_hash);
  const params = Object.entries(proposal.parameters);
  const summary = `${ACTION_LABELS[proposal.action_type]} (${params.map(([k, v]) => `${paramLabel(k)}: ${String(v)}`).join(", ")})`;
  const changed = snapshot !== null && snapshot.hash !== proposal.proposal_hash;

  function confirm() {
    if (!snapshot || changed || !session) return;
    const body: Schemas["ActionDecision"] = {
      schema_version: "1.0",
      correlation_id: newId("corr"),
      decision_id: decisionId.current,
      action_id: actionId,
      decision: snapshot.choice,
      // Must be the signed-in user: the Security Gate requires approved_by == the authenticated
      // caller (backend/gate.py), so this can never be a label chosen in the UI.
      approved_by: session.userId,
      decided_at: new Date().toISOString(), // informational: the server stores its own time
      proposal_hash: snapshot.hash,
      ...(comment.trim() ? { comment: comment.trim() } : {}),
    };
    decide.mutate(body, {
      onSuccess: () => setSnapshot(null),
      onError: (error) => {
        if (!(error instanceof ApiError && error.retryable)) decisionId.current = newId("dec");
        setSnapshot(null);
      },
    });
  }

  return (
    <article className="card action" aria-label={`Action ${proposal.action_id}`}>
      <div className="row">
        <strong>{ACTION_LABELS[proposal.action_type]}</strong>
        <Badge value={proposal.status} />
      </div>

      <dl className="params">
        {params.map(([key, value]) => (
          <div key={key}>
            <dt>{paramLabel(key)}</dt>
            <dd>{String(value)}</dd>
          </div>
        ))}
      </dl>

      <p className="excerpt">{proposal.reason}</p>
      <p className="muted small action-risk">Risk <Badge value={proposal.risk_level} /></p>
      <details className="action-references" open={pending ? true : undefined}>
        <summary>Action references · {proposal.evidence_ids.length} evidence item{proposal.evidence_ids.length === 1 ? "" : "s"}</summary>
        <dl>
          <dt>Action ID</dt><dd>{proposal.action_id}</dd>
          <dt>Evidence IDs</dt><dd>{proposal.evidence_ids.length > 0 ? proposal.evidence_ids.join(", ") : "None"}</dd>
        </dl>
      </details>
      <p className="small">
        {pending
          ? expired
            ? "Expired. This proposal can no longer be approved."
            : `Approval window closes in ${formatRemaining(expiresAt - now)}`
          : `Window was open until ${formatDateTime(proposal.expires_at)}`}
      </p>

      {decision && (
        <p className={`notice ${decision.decision === "approved" ? "notice-ok" : "notice-warning"}`}>
          {humanize(decision.decision)} by {decision.approved_by} at {formatDateTime(decision.decided_at)}
          {decision.comment ? ` · “${decision.comment}”` : ""}
        </p>
      )}
      {execution && (
        <p className={`notice small ${execution.status === "failed" ? "notice-error" : execution.status === "succeeded" ? "notice-ok" : ""}`}>
          Execution: {humanize(execution.status)} in {execution.environment}
          {execution.detail ? ` — ${execution.detail}` : ""}
        </p>
      )}
      {decision?.decision === "approved" && !execution && (
        <p className="muted small">Approved. Waiting for the sandbox to start execution…</p>
      )}

      {canDecide && !snapshot && (
        <div className="decide">
          <label>
            Comment (optional)
            <input value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)} />
          </label>
          <div className="buttons">
            <button type="button" className="primary" disabled={decide.isPending}
              onClick={() => setSnapshot({ choice: "approved", hash: proposal.proposal_hash ?? "", summary })}>
              Approve…
            </button>
            <button type="button" disabled={decide.isPending}
              onClick={() => setSnapshot({ choice: "rejected", hash: proposal.proposal_hash ?? "", summary })}>
              Reject…
            </button>
          </div>
        </div>
      )}

      {canDecide && snapshot && (
        <div className="confirm" role="group" aria-label="Confirm your decision">
          <p>
            <strong>{snapshot.choice === "approved" ? "Approve" : "Reject"}</strong> exactly this action?
          </p>
          <p className="excerpt">{snapshot.summary}</p>
          {changed && (
            <p className="notice notice-error" role="alert">
              This proposal changed since you opened it. Cancel and review it again.
            </p>
          )}
          <div className="buttons">
            <button type="button" className="primary" disabled={decide.isPending || changed} onClick={confirm}>
              {decide.isPending ? "Sending…" : `Confirm ${snapshot.choice === "approved" ? "approval" : "rejection"}`}
            </button>
            <button type="button" disabled={decide.isPending} onClick={() => setSnapshot(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {decide.isError && (
        <p className="notice notice-error" role="alert">
          {decisionErrorMessage(decide.error)}
        </p>
      )}
    </article>
  );
}
