import { render, screen } from "@testing-library/react";
import type { LiveEvent } from "../api/events";
import { liveEvent } from "../test/liveEvents";
import { EventTimeline } from "./EventTimeline";

const step = (n: number, message: string) =>
  liveEvent(n, "investigation.agent_step.completed", { investigation_id: "inv-1", agent: "triage", status: "completed", message }) as LiveEvent;

describe("EventTimeline", () => {
  it("shows the connection state and an empty message", () => {
    const { rerender } = render(<EventTimeline events={[]} connected={false} />);
    expect(screen.getByRole("status")).toHaveTextContent("Connecting…");
    expect(screen.getByText("No activity yet.")).toBeInTheDocument();
    rerender(<EventTimeline events={[]} connected />);
    expect(screen.getByRole("status")).toHaveTextContent("Live");
  });

  it("lists events with their time, as plain text only", () => {
    const { container } = render(
      <EventTimeline connected events={[step(1, "<script>alert(1)</script>"), step(2, '<img src=x onerror="alert(2)">')]} />,
    );
    expect(screen.getByText("Triage: <script>alert(1)</script>")).toBeInTheDocument();
    expect(screen.getByText('Triage: <img src=x onerror="alert(2)">')).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getAllByText("10:00:00")).toHaveLength(2);
  });
  it("styles typed success and failure events without classifying message text as status", () => {
    const { container } = render(<EventTimeline connected events={[
      step(1, "failed"),
      liveEvent(2, "action.execution.succeeded", { detail: "Simulated result" }) as LiveEvent,
      liveEvent(3, "action.execution.failed", { reason: "timeout" }) as LiveEvent,
    ]} />);
    expect(container.querySelectorAll(".event-analysis")).toHaveLength(1);
    expect(container.querySelectorAll(".event-success")).toHaveLength(1);
    expect(container.querySelectorAll(".event-danger")).toHaveLength(1);
  });
});
