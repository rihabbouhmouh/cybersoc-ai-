import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { json, mockApi } from "./test/mockApi";
import { renderWithProviders } from "./test/render";

describe("SOC workspace navigation", () => {
  beforeEach(() => {
    mockApi([{ method: "GET", path: /\/api\/v1\/notifications$/, reply: () => json({
      schema_version: "1.0", correlation_id: "corr-test", items: [], unread_count: 0,
    }) }]);
  });
  it("shows the analyst navigation and marks the current page", () => {
    renderWithProviders(<App />, "/observability");
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    expect(within(nav).getByRole("link", { name: "Incidents" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "Observability" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Experiments" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "SOC Assistant" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Notifications/ })).toBeInTheDocument();
  });

  it("does not present Grafana navigation or assistant to a viewer", () => {
    renderWithProviders(<App />, "/observability", { session: { token: "test-token", userId: "viewer-01", role: "viewer" } });
    expect(screen.queryByRole("link", { name: "Observability" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "SOC Assistant" })).not.toBeInTheDocument();
    expect(screen.getByText(/does not include Grafana access/)).toBeInTheDocument();
  });

  it("returns to the sign-in page and removes the workspace after logout", async () => {
    const user = userEvent.setup();
    renderWithProviders(<App />, "/observability");
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Main navigation" })).not.toBeInTheDocument();
  });
  it("collapses and expands the sidebar while keeping navigation accessible", async () => {
    const user = userEvent.setup();
    const { container } = renderWithProviders(<App />, "/observability");
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(container.querySelector(".workspace")).toHaveClass("sidebar-collapsed");
    expect(screen.getByRole("link", { name: "Observability" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expand sidebar" }));
    expect(container.querySelector(".workspace")).not.toHaveClass("sidebar-collapsed");
  });
});
