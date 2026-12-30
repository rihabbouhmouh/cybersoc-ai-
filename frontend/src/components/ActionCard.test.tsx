import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, json, mockApi, type Route } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { ActionCard } from "./ActionCard";

const HASH = "sha256:" + "a".repeat(64);

function view(overrides: Record<string, unknown> = {}, decision: unknown = null, execution: unknown = null) {
  return {
    schema_version: "1.0", correlation_id: "corr-1",
    proposal: {
      schema_version: "1.0", correlation_id: "corr-1", action_id: "act-1", incident_id: "inc-1",
      action_type: "block_ip_temporarily", parameters: { ip: "203.0.113.10", duration_minutes: 30 },
      reason: "High-rate SSH failures", evidence_ids: ["ev-1"], risk_level: "high", approval_required: true,
      status: "pending_approval", expires_at: new Date(Date.now() + 3_600_000).toISOString(), proposal_hash: HASH,
      ...overrides,
    },
    decision, execution,
  };
}

const getAction = (body: () => unknown): Route => ({ method: "GET", path: /\/api\/v1\/actions\/act-1$/, reply: () => json(body()) });
const postDecision = (reply: (req: Request) => Response | Promise<Response>): Route => ({
  method: "POST", path: /\/api\/v1\/actions\/act-1\/decisions$/, reply,
});
const ui = <ActionCard actionId="act-1" incidentId="inc-1" />;

describe("ActionCard (approval)", () => {
  it("shows exactly what would run, as plain text", async () => {
    mockApi([getAction(() => view({ reason: "<script>alert(1)</script>" }))]);
    const { container } = renderWithProviders(ui);
    expect(await screen.findByText("203.0.113.10")).toBeInTheDocument();
    expect(screen.getByText("30")).toBeInTheDocument();
    expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText(/Approval window closes in/)).toBeInTheDocument();
  });

  it("needs a second confirmation and sends the hash that was displayed", async () => {
    const user = userEvent.setup();
    let decided = false;
    const { calls } = mockApi([
      getAction(() => view(decided ? { status: "approved" } : {}, decided ? {
        schema_version: "1.0", correlation_id: "c", decision_id: "d", action_id: "act-1", decision: "approved",
        approved_by: "analyst-01", decided_at: "2026-11-12T10:00:00Z", proposal_hash: HASH, comment: null } : null)),
      postDecision(() => { decided = true; return json({}, 202); }),
    ]);
    renderWithProviders(ui);
    await user.type(await screen.findByLabelText("Comment (optional)"), "Known scanner");
    await user.click(screen.getByRole("button", { name: "Approve…" }));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0); // first click only asks to confirm
    await user.click(screen.getByRole("button", { name: "Confirm approval" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(1));
    const body = calls.find((c) => c.method === "POST")!.body;
    expect(body).toMatchObject({ schema_version: "1.0", action_id: "act-1", decision: "approved", approved_by: "analyst-01", proposal_hash: HASH, comment: "Known scanner" });
    expect(body.decision_id).toMatch(/^dec-/);
    expect(await screen.findByText(/Approved by analyst-01/)).toBeInTheDocument();
  });

  it("cancel sends nothing", async () => {
    const user = userEvent.setup();
    const { calls } = mockApi([getAction(() => view())]);
    renderWithProviders(ui);
    await user.click(await screen.findByRole("button", { name: "Reject…" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Approve…" })).toBeInTheDocument();
  });

  it("explains a hash mismatch and decides nothing", async () => {
    const user = userEvent.setup();
    mockApi([getAction(() => view()), postDecision(() => apiError(409, "ACTION_HASH_MISMATCH", "mismatch"))]);
    renderWithProviders(ui);
    await user.click(await screen.findByRole("button", { name: "Approve…" }));
    await user.click(screen.getByRole("button", { name: "Confirm approval" }));
    expect(await screen.findByText(/changed after you opened it/)).toBeInTheDocument();
  });

  it("reuses the decision id when retrying after a network or server error", async () => {
    const user = userEvent.setup();
    let attempts = 0;
    const { calls } = mockApi([
      getAction(() => view()),
      postDecision(() => (++attempts === 1 ? apiError(500, "INTERNAL_ERROR", "boom", true) : json({}, 202))),
    ]);
    renderWithProviders(ui);
    await user.click(await screen.findByRole("button", { name: "Approve…" }));
    await user.click(screen.getByRole("button", { name: "Confirm approval" }));
    expect(await screen.findByText(/safely try again/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve…" }));
    await user.click(screen.getByRole("button", { name: "Confirm approval" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(2));
    const [first, second] = calls.filter((c) => c.method === "POST");
    expect(second.body.decision_id).toBe(first.body.decision_id);
  });

  it("uses a new decision id after a definitive refusal", async () => {
    const user = userEvent.setup();
    const { calls } = mockApi([getAction(() => view()), postDecision(() => apiError(409, "ACTION_HASH_MISMATCH", "x"))]);
    renderWithProviders(ui);
    for (let i = 0; i < 2; i++) {
      await user.click(await screen.findByRole("button", { name: "Approve…" }));
      await user.click(screen.getByRole("button", { name: "Confirm approval" }));
      await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(i + 1));
    }
    const [first, second] = calls.filter((c) => c.method === "POST");
    expect(second.body.decision_id).not.toBe(first.body.decision_id);
  });

  it("offers no buttons once the window has closed", async () => {
    mockApi([getAction(() => view({ expires_at: new Date(Date.now() - 60_000).toISOString() }))]);
    renderWithProviders(ui);
    expect(await screen.findByText(/Expired/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve…" })).toBeNull();
  });

  it("offers no buttons for an action that is already decided", async () => {
    mockApi([getAction(() => view({ status: "rejected" }))]);
    renderWithProviders(ui);
    await screen.findByText("203.0.113.10");
    expect(screen.queryByRole("button", { name: "Approve…" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Reject…" })).toBeNull();
  });

  it("shows the sandbox execution result once it is approved and executed", async () => {
    mockApi([getAction(() => view({ status: "succeeded" }, {
      schema_version: "1.0", correlation_id: "c", decision_id: "d", action_id: "act-1", decision: "approved",
      approved_by: "analyst-01", decided_at: "2026-11-12T10:00:00Z", proposal_hash: HASH, comment: null,
    }, {
      schema_version: "1.0", correlation_id: "c", execution_id: "exec-1", action_id: "act-1", status: "succeeded",
      environment: "sandbox", started_at: "2026-11-12T10:00:01Z", finished_at: "2026-11-12T10:00:02Z",
      executor: "sandbox", audit_event_id: "audit-1", detail: "[sandbox] Blocked 203.0.113.10 for 30 minute(s)",
    }))]);
    renderWithProviders(ui);
    expect(await screen.findByText(/Execution: Succeeded in sandbox/)).toBeInTheDocument();
    expect(screen.getByText(/\[sandbox\] Blocked 203\.0\.113\.10/)).toBeInTheDocument();
  });

  it("blocks the confirmation if the proposal changes while the analyst is deciding", async () => {
    const user = userEvent.setup();
    let current = HASH;
    const { calls } = mockApi([getAction(() => view({ proposal_hash: current }))]);
    const { queryClient } = renderWithProviders(ui);
    await user.click(await screen.findByRole("button", { name: "Approve…" }));
    current = "sha256:" + "b".repeat(64);
    await act(async () => {
      await queryClient.invalidateQueries({ queryKey: ["action", "act-1"] });
    });
    expect(await screen.findByText(/changed since you opened it/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm approval" })).toBeDisabled();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });
});
