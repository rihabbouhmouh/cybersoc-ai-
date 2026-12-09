import { describeEvent, isControl, isLiveEvent, type LiveEvent } from "./events";
import { liveEvent } from "../test/liveEvents";

const as = (event: unknown) => event as LiveEvent;

describe("describeEvent", () => {
  it.each([
    [liveEvent(1, "investigation.queued", { investigation_id: "inv-1" }), "Investigation queued"],
    [liveEvent(2, "investigation.started", { investigation_id: "inv-1" }), "Investigation started"],
    [liveEvent(3, "investigation.agent_step.completed", { investigation_id: "inv-1", agent: "triage", status: "completed", message: "Severity classified as high" }),
      "Triage: Severity classified as high"],
    [liveEvent(4, "investigation.completed", { investigation_id: "inv-1", action_ids: ["a"] }), "Investigation completed, 1 action proposed"],
    [liveEvent(5, "investigation.completed", { investigation_id: "inv-1", action_ids: [] }), "Investigation completed, 0 actions proposed"],
    [liveEvent(6, "investigation.failed", { investigation_id: "inv-1", reason: "timeout" }), "Investigation failed (it took too long)"],
    [liveEvent(7, "investigation.failed", { investigation_id: "inv-1", reason: "who knows" }), "Investigation failed"],
    [liveEvent(8, "incident.status_changed", { status: "awaiting_approval" }), "Incident is now awaiting approval"],
    [liveEvent(9, "action.decision.recorded", { action_id: "act-1", decision: "approved" }), "Action act-1 approved"],
    [liveEvent(10, "action.execution.started", { action_id: "act-1", action_type: "block_ip_temporarily" }),
      "Sandbox execution started for act-1"],
    [liveEvent(11, "action.execution.succeeded", { action_id: "act-1", detail: "[sandbox] Blocked 203.0.113.10 for 30 minute(s)" }),
      "[sandbox] Blocked 203.0.113.10 for 30 minute(s)"],
    [liveEvent(12, "action.execution.failed", { action_id: "act-1", reason: "adapter_error" }),
      "Sandbox execution failed (the simulated adapter stopped with an error)"],
    [liveEvent(13, "action.execution.failed", { action_id: "act-1", reason: "who knows" }), "Sandbox execution failed"],
    [liveEvent(14, "investigation.reviewed", { investigation_id: "inv-1", reviewed_by: "analyst-01" }),
      "Investigation reviewed by analyst-01"],
    [liveEvent(15, "something.new", {}), "something.new"],
  ])("describes %#", (event, expected) => {
    expect(describeEvent(as(event))).toBe(expected);
  });

  it("does not trust the payload: wrong types fall back to safe text", () => {
    const event = liveEvent(1, "investigation.agent_step.completed", { agent: { evil: true }, message: 42 });
    expect(describeEvent(as(event))).toBe("Agent: step completed");
  });
});

describe("isLiveEvent / isControl", () => {
  it("accepts a well-formed event", () => {
    expect(isLiveEvent(liveEvent(1, "investigation.queued", {}))).toBe(true);
  });

  it.each([null, "text", 5, {}, { ...liveEvent(1, "x", {}), sequence: 0 }, { ...liveEvent(1, "x", {}), sequence: 1.5 },
    { ...liveEvent(1, "x", {}), payload: null }, { ...liveEvent(1, "x", {}), event_id: 7 }])("rejects %j", (value) => {
    expect(isLiveEvent(value)).toBe(false);
  });

  it("knows the three control kinds only", () => {
    for (const kind of ["subscribed", "unsubscribed", "error"]) expect(isControl({ kind })).toBe(true);
    expect(isControl({ kind: "hello" })).toBe(false);
    expect(isControl({})).toBe(false);
  });
});
