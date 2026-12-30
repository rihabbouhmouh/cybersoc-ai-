import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { FakeWebSocket } from "../test/fakeWebSocket";
import { liveEvent, resetTickets, subscribed, ticketRoute } from "../test/liveEvents";
import { json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { IncidentDetailPage } from "./IncidentDetailPage";

const base = { schema_version: "1.0", correlation_id: "corr-1" };
const incident = (extra: Record<string, unknown> = {}) => ({
  ...base, incident_id: "inc-1", title: "<b>Suspected SSH brute force</b>", status: "new", severity: "high",
  created_at: "2026-11-12T10:00:00Z", updated_at: "2026-11-12T10:00:00Z", alert_ids: ["evt-1"], ...extra,
});
const job = {
  ...base, job_id: "inv-1", incident_id: "inc-1", status: "completed",
  result: {
    ...base, investigation_id: "inv-1", incident_id: "inc-1", status: "completed", completed_at: "2026-11-12T10:01:00Z",
    classification: "suspected_brute_force", severity: "high", confidence: 0.86, summary: "<script>alert(1)</script>",
    evidence_ids: ["ev-1"], model_id: "qwen-soc-v1", action_proposal_ids: ["act-1"],
  },
};
const proposalView = () => ({
  ...base, decision: null, execution: null, proposal: {
    ...base, action_id: "act-1", incident_id: "inc-1", action_type: "block_ip_temporarily",
    parameters: { ip: "203.0.113.10", duration_minutes: 30 }, reason: "Block it", evidence_ids: ["ev-1"],
    risk_level: "high", approval_required: true, status: "pending_approval",
    expires_at: new Date(Date.now() + 3_600_000).toISOString(), proposal_hash: "sha256:" + "a".repeat(64) },
});
const actionsRoute = (items: () => unknown[]) => ({
  method: "GET", path: /\/incidents\/inc-1\/actions$/,
  reply: () => json({ ...base, incident_id: "inc-1", items: items() }),
});
const evidence = (items: unknown[]) => json({ ...base, incident_id: "inc-1", evidence: items });
const graphRoute = (overrides: Record<string, unknown> = {}) => ({
  method: "GET", path: /\/incidents\/inc-1\/graph$/,
  reply: () => json({ ...base, incident_id: "inc-1", available: false, nodes: [], edges: [], truncated: false, ...overrides }),
});
const ui = (
  <Routes>
    <Route path="/incidents/:incidentId" element={<IncidentDetailPage />} />
  </Routes>
);

describe("IncidentDetailPage", () => {
  it("starts an investigation with an idempotency key and then shows the result", async () => {
    const user = userEvent.setup();
    let started = false;
    const { calls } = mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident(started ? { status: "awaiting_approval", current_investigation_id: "inv-1" } : {})) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
      actionsRoute(() => (started ? [proposalView()] : [])),
      { method: "GET", path: /\/investigations\/inv-1$/, reply: () => json(job) },
      { method: "GET", path: /\/actions\/act-1$/, reply: () => json({ ...base, decision: null, execution: null, proposal: {
        ...base, action_id: "act-1", incident_id: "inc-1", action_type: "block_ip_temporarily",
        parameters: { ip: "203.0.113.10", duration_minutes: 30 }, reason: "Block it", evidence_ids: ["ev-1"],
        risk_level: "high", approval_required: true, status: "pending_approval",
        expires_at: new Date(Date.now() + 3_600_000).toISOString(), proposal_hash: "sha256:" + "a".repeat(64) } }) },
      { method: "POST", path: /\/incidents\/inc-1\/investigations$/, reply: () => { started = true; return json({ ...base, job_id: "inv-1", incident_id: "inc-1", status: "completed" }, 202); } },
    ]);
    const { container } = renderWithProviders(ui, "/incidents/inc-1");

    expect(await screen.findByText("<b>Suspected SSH brute force</b>")).toBeInTheDocument(); // text, not bold HTML
    expect(container.querySelector("b")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Start investigation" }));

    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url.pathname.endsWith("/investigations"))).toBe(true));
    const post = calls.find((c) => c.method === "POST" && c.url.pathname.endsWith("/investigations"))!;
    expect(post.body).toEqual({ mode: "hybrid_rag" });

    expect(await screen.findByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(await screen.findByRole("button", { name: "Approve…" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Evidence/ }));
    expect(await screen.findByText(/No evidence yet/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Overview" }));
    expect(screen.getByRole("button", { name: "Approve…" })).toBeVisible();
  });

  it("hides links that are not plain https and shows provenance for safe ones", async () => {
    const e = (id: string, url: string) => ({
      evidence_id: id, source_type: "mitre", source_ref: "T1110", text_excerpt: "Brute Force technique",
      score: 0.9, retrieved_at: "2026-11-12T10:00:00Z",
      provenance: { source_url: url, content_kind: "project_authored_summary", corpus_version: "v1", content_sha256: "0".repeat(64),
        manifest_sha256: "0".repeat(64), review_status: "development_source_checked", validation_status: "manifest_matched", reviewed_on: "2026-11-01" },
    });
    mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident()) },
      actionsRoute(() => []),
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([e("ev-ok", "https://attack.mitre.org/techniques/T1110/"), e("ev-bad", "javascript:alert(1)")]) },
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
    await userEvent.setup().click(await screen.findByRole("button", { name: /^Evidence/ }));
    const link = await screen.findByRole("link", { name: "https://attack.mitre.org/techniques/T1110/" });
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getAllByRole("link").filter((a) => a.getAttribute("href")?.startsWith("javascript"))).toHaveLength(0);
    expect(screen.getByText(/link hidden/)).toBeInTheDocument();
  });

  it("shows a friendly error for an unknown incident", async () => {
    mockApi([]);
    renderWithProviders(ui, "/incidents/inc-missing");
    expect(await screen.findByText("Could not load this incident")).toBeInTheDocument();
  });

  it("follows a queued investigation until it completes, without a live connection", async () => {
    const user = userEvent.setup();
    let jobReads = 0;
    let started = false;
    mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident(started ? { status: "investigating", current_investigation_id: "inv-1" } : {})) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
      actionsRoute(() => (jobReads >= 3 ? [proposalView()] : [])),
      { method: "GET", path: /\/investigations\/inv-1$/, reply: () => json(++jobReads < 3
        ? { ...base, job_id: "inv-1", incident_id: "inc-1", status: jobReads === 1 ? "queued" : "running", result: null } : job) },
      { method: "GET", path: /\/actions\/act-1$/, reply: () => json({ ...base, decision: null, execution: null, proposal: {
        ...base, action_id: "act-1", incident_id: "inc-1", action_type: "block_ip_temporarily",
        parameters: { ip: "203.0.113.10", duration_minutes: 30 }, reason: "Block it", evidence_ids: ["ev-1"],
        risk_level: "high", approval_required: true, status: "pending_approval",
        expires_at: new Date(Date.now() + 3_600_000).toISOString(), proposal_hash: "sha256:" + "a".repeat(64) } }) },
      { method: "POST", path: /\/incidents\/inc-1\/investigations$/, reply: () => { started = true; return json({ ...base, job_id: "inv-1", incident_id: "inc-1", status: "queued" }, 202); } },
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
    await user.click(await screen.findByRole("button", { name: "Start investigation" }));
    expect(await screen.findByText(/Waiting to start|Analysis in progress/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "In progress…" })).toBeDisabled();
    expect(await screen.findByRole("button", { name: "Approve…" })).toBeInTheDocument(); // the result arrived by polling
    expect(jobReads).toBeGreaterThanOrEqual(3);
  });

  it("shows the live activity as it arrives, as plain text", async () => {
    resetTickets();
    mockApi([
      ticketRoute(),
      actionsRoute(() => []),
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident()) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
    ]);
    const { container } = renderWithProviders(ui, "/incidents/inc-1");
    expect(await screen.findByText("Live activity")).toBeInTheDocument();
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(1));
    expect(screen.getByRole("status", { name: "" })).toHaveTextContent("Connecting…");
    act(() => {
      const socket = FakeWebSocket.instances[0];
      socket.open();
      socket.receive(subscribed());
      socket.receive(liveEvent(1, "investigation.agent_step.completed",
        { investigation_id: "inv-1", agent: "triage", status: "completed", message: "<b>Severity</b> classified as high" }));
    });
    expect(await screen.findByText("Triage: <b>Severity</b> classified as high")).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("Live")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /^Evidence/ }));
    expect(screen.getByRole("button", { name: /^Evidence/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("button", { name: "Start investigation" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Overview" }));
    expect(screen.getByText("Triage: <b>Severity</b> classified as high")).toBeVisible();
    expect(FakeWebSocket.instances).toHaveLength(1); // section changes leave the live connection intact
  });

  it("keeps showing earlier actions when the latest investigation failed", async () => {
    mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident({ status: "failed", current_investigation_id: "inv-2" })) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
      { method: "GET", path: /\/investigations\/inv-2$/, reply: () => json({ ...base, job_id: "inv-2", incident_id: "inc-1", status: "failed", result: null }) },
      actionsRoute(() => [proposalView()]),
      { method: "GET", path: /\/actions\/act-1$/, reply: () => json(proposalView()) },
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
    expect(await screen.findByText(/The investigation did not finish/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Approve…" })).toBeInTheDocument(); // the earlier proposal is still there
    expect(screen.getByRole("button", { name: "Run again" })).toBeEnabled();
  });

  it("shows a plain message when the graph backend has no data for this incident", async () => {
    mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident()) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
      actionsRoute(() => []),
      graphRoute(),
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Topology" }));
    expect(await screen.findByText(/Graph view isn't available right now/)).toBeVisible();
  });

  it("shows the graph view when the backend answers with nodes", async () => {
    mockApi([
      { method: "GET", path: /\/incidents\/inc-1$/, reply: () => json(incident()) },
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([]) },
      actionsRoute(() => []),
      graphRoute({
        available: true, truncated: false,
        nodes: [{ id: "alert:a1", type: "Alert", label: "demo-alert-ssh", data: {} }],
        edges: [],
      }),
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Topology" }));
    // The canonical graph displays the label in both the SVG and the accessible text list.
    const topology = await screen.findByRole("img", { name: "Incident topology graph" });
    expect(within(topology).getByText("demo-alert-ssh")).toBeInTheDocument();
    expect(screen.queryByText(/Graph view isn't available/)).toBeNull();
  });
});
