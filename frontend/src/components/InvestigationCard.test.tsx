import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Schemas } from "../api/client";
import { apiError, json, mockApi, type Route } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { InvestigationCard } from "./InvestigationCard";

function job(overrides: Record<string, unknown> = {}) {
  return {
    schema_version: "1.0", correlation_id: "corr-1", job_id: "inv-1", incident_id: "inc-1",
    status: "needs_review", reviewed_at: null, reviewed_by: null,
    result: {
      schema_version: "1.0", correlation_id: "corr-1", investigation_id: "inv-1", incident_id: "inc-1",
      status: "needs_review", completed_at: "2026-11-12T10:00:00Z", classification: "suspected_brute_force",
      severity: "high", confidence: null, summary: "Provisional: no calibrated confidence source yet.",
      evidence_ids: ["ev-1"], model_id: "qwen-2.5-mock", action_proposal_ids: ["act-1"],
    },
    ...overrides,
  };
}

const postReview = (reply: (req: Request) => Response | Promise<Response>): Route => ({
  method: "POST", path: /\/api\/v1\/investigations\/inv-1\/review$/, reply,
});
const ui = (data: ReturnType<typeof job>) => (
  <InvestigationCard job={data as unknown as Schemas["InvestigationJob"]} incidentId="inc-1" />
);

describe("InvestigationCard (needs_review)", () => {
  it("shows the provisional banner and no confidence for an unreviewed needs_review investigation", () => {
    renderWithProviders(ui(job()));
    expect(screen.getByText(/Provisional classification/)).toBeInTheDocument();
    expect(screen.getByText(/Unknown \(provisional\)/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark reviewed" })).toBeInTheDocument();
  });

  it("sends a review request with a correlation id and no decision fields", async () => {
    const user = userEvent.setup();
    const { calls } = mockApi([
      postReview(() => json({ ...job(), reviewed_at: "2026-11-12T10:05:00Z", reviewed_by: "analyst-01" })),
    ]);
    renderWithProviders(ui(job()));
    await user.click(screen.getByRole("button", { name: "Mark reviewed" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(1));
    const body = calls.find((c) => c.method === "POST")!.body;
    expect(body).toMatchObject({ schema_version: "1.0", note: null });
    expect(body.correlation_id).toMatch(/^corr-/);
  });

  it("shows who reviewed it, and no button, once reviewed_at is already set", () => {
    renderWithProviders(ui(job({ reviewed_at: "2026-11-12T10:05:00Z", reviewed_by: "analyst-01" })));
    expect(screen.getByText(/Reviewed by analyst-01/)).toBeInTheDocument();
    expect(screen.getByText("Reviewed", { exact: true })).toBeInTheDocument();
    expect(screen.getByText("Unknown (provisional)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark reviewed" })).toBeNull();
  });

  it("shows an error and keeps the button if review is refused (already reviewed)", async () => {
    const user = userEvent.setup();
    mockApi([postReview(() => apiError(409, "CONFLICT", "Investigation was already reviewed"))]);
    renderWithProviders(ui(job()));
    await user.click(screen.getByRole("button", { name: "Mark reviewed" }));
    expect(await screen.findByText("Investigation was already reviewed")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark reviewed" })).toBeInTheDocument();
  });

  it("shows no provisional banner or button for a plain completed investigation", () => {
    renderWithProviders(ui(job({
      status: "completed",
      result: { ...job().result, status: "completed", confidence: 0.86 },
    })));
    expect(screen.queryByText(/Provisional classification/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Mark reviewed" })).toBeNull();
    expect(screen.getByText("86%")).toBeInTheDocument();
  });
});
