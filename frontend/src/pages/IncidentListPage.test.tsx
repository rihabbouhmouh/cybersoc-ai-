import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { IncidentListPage } from "./IncidentListPage";

function incident(id: string, title: string) {
  return {
    schema_version: "1.0", correlation_id: "corr-1", incident_id: id, title,
    created_at: "2026-11-12T10:00:00Z", updated_at: "2026-11-12T10:05:00Z",
    status: "new", severity: "high", alert_ids: ["evt-1"],
  };
}

const page = (items: unknown[]) => json({ schema_version: "1.0", correlation_id: "corr-1", items, next_cursor: null });
const ui = (
  <Routes>
    <Route path="/" element={<IncidentListPage />} />
  </Routes>
);

describe("IncidentListPage", () => {
  it("shows attacker-controlled titles as plain text, never as HTML", async () => {
    mockApi([{
      method: "GET", path: /\/api\/v1\/incidents$/,
      reply: () => page([incident("inc-1", "<script>alert(1)</script>"), incident("inc-2", "<img src=x onerror=alert(1)>")]),
    }]);
    const { container } = renderWithProviders(ui);
    expect(await screen.findByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
  });

  it("sends the chosen filters to the API", async () => {
    const { calls } = mockApi([{ method: "GET", path: /\/api\/v1\/incidents$/, reply: () => page([]) }]);
    renderWithProviders(ui, "/?status=awaiting_approval&severity=critical");
    expect(await screen.findByText("No incidents match these filters.")).toBeInTheDocument();
    const url = calls[0].url;
    expect(url.searchParams.get("status")).toBe("awaiting_approval");
    expect(url.searchParams.get("severity")).toBe("critical");
    expect(url.searchParams.get("limit")).toBe("20");
  });

  it("ignores unknown filter values in the address bar", async () => {
    const { calls } = mockApi([{ method: "GET", path: /\/api\/v1\/incidents$/, reply: () => page([]) }]);
    renderWithProviders(ui, "/?status=<script>&severity=whatever");
    await screen.findByText("No incidents match these filters.");
    expect(calls[0].url.searchParams.has("status")).toBe(false);
    expect(calls[0].url.searchParams.has("severity")).toBe(false);
  });

  it("shows a clear error with the reference when the API fails", async () => {
    mockApi([{ method: "GET", path: /\/api\/v1\/incidents$/, reply: () => apiError(500, "INTERNAL_ERROR", "Internal server error", true) }]);
    renderWithProviders(ui);
    expect(await screen.findByText("Could not load incidents")).toBeInTheDocument();
    expect(screen.getByText(/INTERNAL_ERROR/)).toBeInTheDocument();
  });

  it("says so when the API cannot be reached", async () => {
    mockApi([]);
    const fetchFail = vi.fn(async () => {
      throw new TypeError("network down");
    });
    vi.stubGlobal("fetch", fetchFail);
    renderWithProviders(ui);
    expect(await screen.findByText(/Cannot reach the API/)).toBeInTheDocument();
  });
});
