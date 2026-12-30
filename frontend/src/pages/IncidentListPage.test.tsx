import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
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

  it("searches loaded titles and IDs without claiming a global search", async () => {
    const user = userEvent.setup();
    mockApi([{ method: "GET", path: /\/api\/v1\/incidents$/, reply: () => page([incident("inc-1", "SSH failures"), incident("inc-2", "Malware warning")]) }]);
    renderWithProviders(ui);
    await screen.findByText("SSH failures");
    const search = screen.getByRole("searchbox", { name: "Search loaded incidents" });
    await user.type(search, "INC-2");
    expect(screen.getByText("Malware warning")).toBeInTheDocument();
    expect(screen.queryByText("SSH failures")).not.toBeInTheDocument();
    expect(screen.getByText("Showing 1 of 2 loaded incidents")).toBeInTheDocument();
    await user.clear(search);
    expect(screen.getByText("SSH failures")).toBeInTheDocument();
  });

  it("counts only loaded incidents and makes the scope explicit", async () => {
    mockApi([{ method: "GET", path: /\/api\/v1\/incidents$/, reply: () => page([
      incident("inc-1", "SSH failures"),
      { ...incident("inc-2", "Port scan"), severity: "medium", status: "awaiting_approval" },
      { ...incident("inc-3", "Malware warning"), severity: "critical" },
    ]) }]);
    renderWithProviders(ui);
    const summary = await screen.findByRole("region", { name: "Loaded incident summary" });
    expect(within(summary).getByText("Not global statistics", { exact: false })).toBeInTheDocument();
    expect(within(summary).getByText("Loaded incidents").parentElement).toHaveTextContent("3");
    expect(within(summary).getByText("High / critical").parentElement).toHaveTextContent("2");
    expect(within(summary).getByText("Awaiting approval").parentElement).toHaveTextContent("1");
  });
});
