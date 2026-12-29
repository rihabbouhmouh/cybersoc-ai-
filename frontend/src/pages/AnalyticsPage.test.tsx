import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Schemas } from "../api/client";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { AnalyticsPage } from "./AnalyticsPage";

const path = /\/api\/v1\/statistics\/overview$/;
const data: Schemas["AnalyticsOverview"] = {
  schema_version: "1.0", correlation_id: "corr-test", period: "30d",
  from_at: "2026-11-01T00:00:00Z", as_of: "2026-11-30T10:00:00Z",
  total_incidents: 24, active_incidents: 20, high_critical: 12, resolved_or_closed: 4,
  awaiting_approval: 3, review_pending: 2,
  trend: [{ key: "2026-11-29", count: 5 }, { key: "2026-11-30", count: 19 }],
  by_severity: [{ key: "high", count: 12 }, { key: "medium", count: 12 }],
  by_status: [{ key: "new", count: 20 }, { key: "resolved", count: 4 }],
  by_classification: [{ classification: "suspected_brute_force", count: 5, provisional_count: 3 },
    { classification: null, count: 19, provisional_count: 0 }],
  actions_by_status: [{ key: "succeeded", count: 4 }],
  decisions: [{ key: "approved", count: 4 }, { key: "rejected", count: 0 }],
  sandbox_executions: [{ key: "succeeded", count: 4 }, { key: "failed", count: 0 }],
  investigation_duration: { samples: 5, average_seconds: 19.5 },
  resolution_duration: { samples: 0, average_seconds: null },
  recent_incidents: [{
    schema_version: "1.0", correlation_id: "corr-test", incident_id: "inc-1",
    title: "Repeated SSH failures", status: "resolved", severity: "high",
    created_at: "2026-11-30T09:00:00Z", updated_at: "2026-11-30T09:10:00Z",
    alert_ids: ["evt-1"],
  }],
};

describe("AnalyticsPage", () => {
  it("renders server-wide counts, measured durations and recent links using bearer auth", async () => {
    const { calls } = mockApi([{ method: "GET", path, reply: req => {
      expect(req.headers.get("Authorization")).toBe("Bearer test-token");
      return json(data);
    } }]);
    renderWithProviders(<AnalyticsPage />);
    expect(await screen.findByText("Total incidents")).toBeInTheDocument();
    expect(screen.getByText("Total incidents").parentElement).toHaveTextContent("24");
    expect(screen.getByText("19.5 s")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.getByText("3 provisional (including reviewed)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Repeated SSH failures" })).toHaveAttribute("href", "/incidents/inc-1");
    expect(calls[0].url.searchParams.get("period")).toBe("30d");
  });

  it("selects a chart bucket and requests a different period", async () => {
    const user = userEvent.setup();
    const { calls } = mockApi([{ method: "GET", path, reply: req => json(
      new URL(req.url).searchParams.get("period") === "12mo" ?
        { ...data, period: "12mo", trend: [{ key: "2026-11", count: 24 }] } : data
    ) }]);
    renderWithProviders(<AnalyticsPage />);
    const bucket = await screen.findByRole("button", { name: "2026-11-29: 5 incidents" });
    await user.click(bucket);
    expect(bucket).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "12 months" }));
    expect(await screen.findByRole("button", { name: "2026-11: 24 incidents" })).toBeInTheDocument();
    expect(calls.some(call => call.url.searchParams.get("period") === "12mo")).toBe(true);
  });

  it("shows empty data without fabricated chart values", async () => {
    mockApi([{ method: "GET", path, reply: () => json({
      ...data, total_incidents: 0, active_incidents: 0, high_critical: 0, resolved_or_closed: 0,
      awaiting_approval: 0, review_pending: 0,
      trend: [{ key: "2026-11-30", count: 0 }], by_severity: [{ key: "high", count: 0 }],
      by_status: [], by_classification: [], actions_by_status: [], decisions: [], sandbox_executions: [],
      investigation_duration: { samples: 0, average_seconds: null }, recent_incidents: [],
    }) }]);
    renderWithProviders(<AnalyticsPage />);
    expect(await screen.findByText("No incidents created in this period.")).toBeInTheDocument();
    const trend = screen.getByRole("region", { name: "Incident trend" });
    expect(within(trend).getByRole("button", { name: "2026-11-30: 0 incidents" })).toBeInTheDocument();
    expect(screen.getByText("Total incidents").parentElement).toHaveTextContent("0");
    expect(screen.getByText("No severity distribution yet.")).toBeInTheDocument();
  });

  it("shows API failure rather than fake zero counts", async () => {
    mockApi([{ method: "GET", path, reply: () => apiError(500, "INTERNAL_ERROR") }]);
    renderWithProviders(<AnalyticsPage />);
    expect(await screen.findByText("Could not load security statistics")).toBeInTheDocument();
    expect(screen.queryByText("Total incidents")).not.toBeInTheDocument();
  });
});
