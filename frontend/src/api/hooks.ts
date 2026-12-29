import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { api, newId, unwrap, type Schemas } from "./client";

// How often to look again while an investigation is in progress (live events normally arrive first).
const POLL_MS = import.meta.env.MODE === "test" ? 25 : 2000;

export type IncidentStatus = Schemas["IncidentStatus"];
export type Severity = Schemas["Severity"];

export interface IncidentFilters {
  status?: IncidentStatus;
  severity?: Severity;
}

export type AnalyticsPeriod = Schemas["AnalyticsOverview"]["period"];

export function useAnalyticsOverview(period: AnalyticsPeriod) {
  return useQuery({
    queryKey: ["analytics-overview", period],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/statistics/overview", { params: { query: { period } }, signal })),
    refetchInterval: 30_000,
  });
}

export function useIncidents(filters: IncidentFilters) {
  return useInfiniteQuery({
    queryKey: ["incidents", filters],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET("/api/v1/incidents", {
          params: { query: { ...filters, limit: 20, cursor: pageParam } },
        }),
      ),
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useIncident(incidentId: string) {
  return useQuery({
    queryKey: ["incident", incidentId],
    queryFn: () => unwrap(api.GET("/api/v1/incidents/{incident_id}", { params: { path: { incident_id: incidentId } } })),
    refetchInterval: (query) => (query.state.data?.status === "investigating" ? POLL_MS : false),
  });
}

export function useInvestigation(jobId: string | null | undefined) {
  return useQuery({
    queryKey: ["investigation", jobId],
    enabled: Boolean(jobId),
    queryFn: () => unwrap(api.GET("/api/v1/investigations/{job_id}", { params: { path: { job_id: jobId as string } } })),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "queued" || status === "running" ? POLL_MS : false;
    },
  });
}

export function useEvidence(incidentId: string) {
  return useQuery({
    queryKey: ["evidence", incidentId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/incidents/{incident_id}/evidence", { params: { path: { incident_id: incidentId } } })),
  });
}

/** Best-effort incident knowledge-graph view. `available: false` (no graph backend configured, or
 * no data for this incident yet) is a normal, successful response, not an error -- see
 * backend/api/models.py's IncidentGraph docstring. */
export function useIncidentGraph(incidentId: string) {
  return useQuery({
    queryKey: ["graph", incidentId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/incidents/{incident_id}/graph", { params: { path: { incident_id: incidentId } } })),
  });
}

/** Experiment-summary source files (evaluation/results/), most recent first. Read-only, not tied
 * to any one incident -- see backend/api/models.py's comment on why this surfaces the raw result
 * files rather than a normalized "metrics" shape (there is no live MLflow server, and the per-
 * evaluator JSON schemas vary too much to unify safely). */
export function useEvaluationResults() {
  return useQuery({
    queryKey: ["evaluationResults"],
    queryFn: () => unwrap(api.GET("/api/v1/evaluation/results", {})),
  });
}

export function useEvaluationResultContent(name: string | null) {
  return useQuery({
    queryKey: ["evaluationResult", name],
    enabled: Boolean(name),
    queryFn: () =>
      unwrap(api.GET("/api/v1/evaluation/results/{name}", { params: { path: { name: name as string } } })),
  });
}

/** Every action proposed for the incident, from all its investigations (a failed re-run must not hide them).
 * refreshKey changes when the investigation changes state, so the list is fetched again then. */
export function useIncidentActions(incidentId: string, refreshKey: string) {
  return useQuery({
    queryKey: ["action", "list", incidentId, refreshKey],
    queryFn: () =>
      unwrap(api.GET("/api/v1/incidents/{incident_id}/actions", { params: { path: { incident_id: incidentId } } })),
    placeholderData: keepPreviousData,
  });
}

export function useAction(actionId: string) {
  return useQuery({
    queryKey: ["action", actionId],
    queryFn: () => unwrap(api.GET("/api/v1/actions/{action_id}", { params: { path: { action_id: actionId } } })),
  });
}

/** One idempotency key per user intent: a retry after a network error reuses it. */
export function useStartInvestigation(incidentId: string) {
  const queryClient = useQueryClient();
  const key = useRef(newId("idem"));
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/incidents/{incident_id}/investigations", {
          params: { path: { incident_id: incidentId }, header: { "Idempotency-Key": key.current } },
          body: { mode: "hybrid_rag" },
        }),
      ),
    onSuccess: async () => {
      key.current = newId("idem"); // the next click is a new intent
      await queryClient.invalidateQueries({ queryKey: ["incident", incidentId] });
      await queryClient.invalidateQueries({ queryKey: ["evidence", incidentId] });
      await queryClient.invalidateQueries({ queryKey: ["investigation"] });
    },
  });
}

export function useDecideAction(actionId: string, incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (decision: Schemas["ActionDecision"]) =>
      unwrap(api.POST("/api/v1/actions/{action_id}/decisions", { params: { path: { action_id: actionId } }, body: decision })),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: ["action", actionId] });
      await queryClient.invalidateQueries({ queryKey: ["incident", incidentId] });
    },
  });
}

/** An analyst clears a needs_review investigation so the Security Gate allows approving its
 * proposed actions. One idempotency concern here is different from the others: reviewing twice is
 * refused by the backend (409), not retried, so there is no idempotency key -- a second click is a
 * genuinely new, rejected attempt, and the UI hides the button once reviewed_at is set anyway. */
export function useReviewInvestigation(jobId: string, incidentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (note?: string) =>
      unwrap(
        api.POST("/api/v1/investigations/{job_id}/review", {
          params: { path: { job_id: jobId } },
          body: { schema_version: "1.0", correlation_id: newId("corr"), note: note ?? null },
        }),
      ),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: ["investigation", jobId] });
      await queryClient.invalidateQueries({ queryKey: ["action", "list", incidentId] });
    },
  });
}
