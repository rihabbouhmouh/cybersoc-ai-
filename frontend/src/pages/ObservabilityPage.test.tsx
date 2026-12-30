import { screen } from "@testing-library/react";
import { renderWithProviders } from "../test/render";
import { ObservabilityPage } from "./ObservabilityPage";

describe("ObservabilityPage", () => {
  it("shows both Grafana dashboard links to an analyst", () => {
    renderWithProviders(<ObservabilityPage />, "/observability", {
      session: { token: "t", userId: "analyst-01", role: "analyst" },
    });
    expect(screen.getByText("Model Inference")).toBeInTheDocument();
    expect(screen.getByText("Service Logs")).toBeInTheDocument();

    const links = screen.getAllByRole("link", { name: /Open in Grafana/ });
    const hrefs = links.map((link) => link.getAttribute("href"));
    expect(hrefs).toContain("http://localhost:3000/d/cybersoc-model-inference");
    expect(hrefs).toContain("http://localhost:3000/d/cybersoc-service-logs");
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
    }
  });

  it("shows both Grafana dashboard links to an admin", () => {
    renderWithProviders(<ObservabilityPage />, "/observability", {
      session: { token: "t", userId: "admin-01", role: "admin" },
    });
    expect(screen.getAllByRole("link", { name: /Open in Grafana/ })).toHaveLength(2);
  });

  it("hides the dashboard links from a viewer and explains why", () => {
    renderWithProviders(<ObservabilityPage />, "/observability", {
      session: { token: "t", userId: "viewer-01", role: "viewer" },
    });
    expect(screen.queryByRole("link", { name: /Open in Grafana/ })).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(/does not include Grafana access/);
  });
});
