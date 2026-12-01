import { describeEvent, type LiveEvent } from "../api/events";
import { formatTime } from "../lib/format";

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
        <ol className="timeline">
          {events.map((event) => (
            <li key={event.event_id}>
              <time dateTime={event.occurred_at}>{formatTime(event.occurred_at)}</time>
              <span>{describeEvent(event)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
