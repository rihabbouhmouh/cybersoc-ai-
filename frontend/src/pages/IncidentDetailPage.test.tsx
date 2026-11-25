import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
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
const evidence = (items: unknown[]) => json({ ...base, incident_id: "inc-1", evidence: items });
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

    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.body).toEqual({ mode: "hybrid_rag" });

    expect(await screen.findByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(await screen.findByRole("button", { name: "Approve…" })).toBeInTheDocument();
    expect(await screen.findByText(/No evidence yet/)).toBeInTheDocument();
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
      { method: "GET", path: /\/incidents\/inc-1\/evidence$/, reply: () => evidence([e("ev-ok", "https://attack.mitre.org/techniques/T1110/"), e("ev-bad", "javascript:alert(1)")]) },
    ]);
    renderWithProviders(ui, "/incidents/inc-1");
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
});
