import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiError, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { IncidentReportButton } from "./IncidentReportButton";

describe("IncidentReportButton", () => {
  it("downloads a real PDF with bearer authentication", async () => {
    const create = vi.fn(() => "blob:local-report");
    const revoke = vi.fn();
    vi.stubGlobal("URL", class extends URL {
      static createObjectURL = create;
      static revokeObjectURL = revoke;
    });
    let name = "";
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function(this: HTMLAnchorElement) {
      name = this.download;
    });
    mockApi([{ method: "GET", path: /\/api\/v1\/incidents\/inc-1\/report$/, reply: request => {
      expect(request.headers.get("authorization")).toBe("Bearer test-token");
      expect(new URL(request.url).search).toBe("");
      return new Response("%PDF-1.4", { headers: { "Content-Type": "application/pdf" } });
    } }]);
    try {
      renderWithProviders(<IncidentReportButton incidentId="inc-1" ready />);
      await userEvent.click(screen.getByRole("button", { name: "Download PDF" }));
      await waitFor(() => expect(name).toBe("cybersoc-report-inc-1.pdf"));
      expect(create).toHaveBeenCalledOnce();
    } finally { click.mockRestore(); }
  });

  it("disables export before a result is available", () => {
    renderWithProviders(<IncidentReportButton incidentId="inc-1" ready={false} />);
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeDisabled();
  });

  it("does not show the export to viewers", () => {
    renderWithProviders(<IncidentReportButton incidentId="inc-1" ready />, "/", {
      session: { userId: "viewer-01", role: "viewer", token: "test" },
    });
    expect(screen.queryByRole("button", { name: "Download PDF" })).toBeNull();
  });

  it("shows a server refusal without downloading", async () => {
    mockApi([{ method: "GET", path: /\/report$/, reply: () => apiError(409, "CONFLICT", "Finish an investigation") }]);
    renderWithProviders(<IncidentReportButton incidentId="inc-1" ready />);
    await userEvent.click(screen.getByRole("button", { name: "Download PDF" }));
    expect(await screen.findByText("Finish an investigation")).toBeInTheDocument();
  });
});
