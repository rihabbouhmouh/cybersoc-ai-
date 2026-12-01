import { json, type Route } from "./mockApi";

let counter = 0;

/** Route answering POST /ws/tickets with ticket-1, ticket-2, ... */
export function ticketRoute(): Route {
  return {
    method: "POST",
    path: /\/api\/v1\/ws\/tickets$/,
    reply: () =>
      json({ schema_version: "1.0", correlation_id: "corr-t", ticket: `ticket-${++counter}`, expires_in_seconds: 30 }, 201),
  };
}

export function resetTickets() {
  counter = 0;
}

export function liveEvent(sequence: number, type: string, payload: Record<string, unknown>, incidentId = "inc-1") {
  return {
    schema_version: "1.0",
    correlation_id: "corr-e",
    event_id: `evt-${incidentId}-${sequence}`,
    type,
    occurred_at: "2026-11-12T10:00:00Z",
    incident_id: incidentId,
    sequence,
    payload,
  };
}

export const subscribed = (incidentId = "inc-1") => ({ schema_version: "1.0", kind: "subscribed", incident_id: incidentId });
