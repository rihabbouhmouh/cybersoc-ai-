import { describeEvent, type LiveEvent } from "../api/events";
import { formatTime } from "../lib/format";

// Styling follows structured event fields, not attacker-controlled message text.
function eventMarker(event: LiveEvent): { tone: string; glyph: string } {
  const payload = event.payload as Record<string, unknown>;
  if (event.type === "investigation.failed" || event.type === "action.execution.failed" ||
      (event.type === "incident.status_changed" && payload.status === "failed")) return { tone: "danger", glyph: "!" };
  if (event.type === "action.decision.recorded" && payload.decision === "rejected") return { tone: "warning", glyph: "−" };
  if (event.type === "investigation.reviewed" || (event.type === "action.decision.recorded" && payload.decision === "approved") ||
      event.type === "action.execution.succeeded" || (event.type === "incident.status_changed" && (payload.status === "resolved" || payload.status === "closed"))) return { tone: "success", glyph: "✓" };
  if (event.type === "investigation.queued" || (event.type === "incident.status_changed" && payload.status === "awaiting_approval")) return { tone: "warning", glyph: "◷" };
  if (event.type === "investigation.agent_step.completed" || event.type === "investigation.completed") return { tone: "analysis", glyph: "✦" };
  return { tone: "info", glyph: "→" };
}

/** Live activity of an incident. Everything shown is plain text. */
export function EventTimeline({ events, connected }: { events: LiveEvent[]; connected: boolean }) {
  return (
    <section aria-label="Live activity">
      <div className="section-head">
        <h2>Live activity</h2>
        <span className={`live ${connected ? "live-on" : "live-off"}`} role="status">
          {connected ? "Live" : "Connecting…"}
        </span>
      </div>
      {events.length === 0 ? (
        <p className="muted">No activity yet.</p>
      ) : (
        <ol className="timeline event-timeline">
          {events.map((event) => {
            const marker = eventMarker(event);
            return (
              <li key={event.event_id}>
                <span aria-hidden="true" className={`event-marker event-${marker.tone}`}>{marker.glyph}</span>
                <div className="event-copy">
                  <span className="event-message">{describeEvent(event)}</span>
                  <time dateTime={event.occurred_at}>{formatTime(event.occurred_at)}</time>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
