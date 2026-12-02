import type { Schemas } from "./client";
import { humanize } from "../lib/format";

export type LiveEvent = Schemas["WsEvent"];
export type ControlMessage = Schemas["WsControl"];

const CONTROL_KINDS = new Set(["subscribed", "unsubscribed", "error"]);

/** Everything that arrives over the network is checked before use. */
export function isLiveEvent(value: unknown): value is LiveEvent {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.event_id === "string" &&
    typeof v.type === "string" &&
    typeof v.incident_id === "string" &&
    typeof v.occurred_at === "string" &&
    typeof v.sequence === "number" &&
    Number.isInteger(v.sequence) &&
    v.sequence >= 1 &&
    typeof v.payload === "object" &&
    v.payload !== null
  );
}

export function isControl(value: unknown): value is ControlMessage {
  if (typeof value !== "object" || value === null) return false;
  const kind = (value as Record<string, unknown>).kind;
  return typeof kind === "string" && CONTROL_KINDS.has(kind);
}

const FAILURE_TEXT: Record<string, string> = {
  runner_error: "Investigation failed (the analysis stopped with an error)",
  timeout: "Investigation failed (it took too long)",
  interrupted: "Investigation failed (the server restarted)",
};

/** One line of plain text for an event. Never HTML. */
export function describeEvent(event: LiveEvent): string {
  const payload = event.payload as Record<string, unknown>;
  const text = (key: string): string => (typeof payload[key] === "string" ? (payload[key] as string) : "");
  switch (event.type) {
    case "investigation.queued":
      return "Investigation queued";
    case "investigation.started":
      return "Investigation started";
    case "investigation.agent_step.completed":
      return `${humanize(text("agent") || "agent")}: ${text("message") || "step completed"}`;
    case "investigation.completed": {
      const count = Array.isArray(payload.action_ids) ? payload.action_ids.length : 0;
      return `Investigation completed, ${count} action${count === 1 ? "" : "s"} proposed`;
    }
    case "investigation.failed":
      return FAILURE_TEXT[text("reason")] ?? "Investigation failed";
    case "incident.status_changed":
      return `Incident is now ${humanize(text("status") || "unknown").toLowerCase()}`;
    case "action.decision.recorded":
      return `Action ${text("action_id")} ${text("decision")}`;
    default:
      return event.type;
  }
}
