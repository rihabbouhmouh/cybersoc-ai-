import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { api, newId, unwrap, type Schemas } from "./client";

export type IncidentStatus = Schemas["IncidentStatus"];
export type Severity = Schemas["Severity"];

export interface IncidentFilters {
  status?: IncidentStatus;
  severity?: Severity;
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
  });
}

export function useInvestigation(jobId: string | null | undefined) {
  return useQuery({
    queryKey: ["investigation", jobId],
    enabled: Boolean(jobId),
    queryFn: () => unwrap(api.GET("/api/v1/investigations/{job_id}", { params: { path: { job_id: jobId as string } } })),
  });
}

export function useEvidence(incidentId: string) {
  return useQuery({
    queryKey: ["evidence", incidentId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/incidents/{incident_id}/evidence", { params: { path: { incident_id: incidentId } } })),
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
