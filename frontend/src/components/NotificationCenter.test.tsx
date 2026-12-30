import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import type { Schemas } from "../api/client";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { NotificationCenter } from "./NotificationCenter";

type Item = Schemas["IncidentNotification"];
function item(id: string, title: string, read = false): Item {
  return { incident_id: id, title, severity: "high", created_at: "2026-12-29T20:00:00Z", read };
}
function data(items: Item[]) {
  return { schema_version: "1.0", correlation_id: "corr-test", items, unread_count: items.filter(i => !i.read).length };
}
const inboxPath = /\/api\/v1\/notifications$/;
const readPath = /\/api\/v1\/notifications\/read$/;

function mockInbox(initial: Item[]) {
  let items = initial;
  const requests = mockApi([
    { method: "GET", path: inboxPath, reply: request => {
      expect(request.headers.get("Authorization")).toBe("Bearer test-token");
      return json(data(items));
    } },
    { method: "POST", path: readPath, reply: async request => {
      const { incident_ids } = await request.json();
      items = items.map(i => incident_ids.includes(i.incident_id) ? { ...i, read: true } : i);
      return json(data(items));
    } },
  ]);
  return { ...requests, append: (value: Item) => { items = [value, ...items]; } };
}

describe("NotificationCenter", () => {
  it("shows real unread counts, incident details and safe plain-text titles", async () => {
    const user = userEvent.setup();
    mockInbox([item("inc-new", "<img src=x onerror=alert(1)>"), item("inc-old", "Reviewed", true)]);
    const { container } = renderWithProviders(<NotificationCenter userId="analyst-01" />);
    await user.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    const panel = screen.getByRole("region", { name: "Incident notifications" });
    expect(within(panel).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(within(panel).getByText("Reviewed")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(within(panel).getByText("1 unread · Latest 30 incidents")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(panel).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Notifications, 1 unread" })).toHaveFocus();
  });

  it("marks one and then all shown unread items, and preserves a new arrival", async () => {
    const user = userEvent.setup();
    const mock = mockInbox([item("inc-a", "A"), item("inc-b", "B")]);
    const { queryClient } = renderWithProviders(<NotificationCenter userId="analyst-01" />);
    await user.click(await screen.findByRole("button", { name: "Notifications, 2 unread" }));
    await user.click(screen.getByRole("button", { name: "Mark inc-a read" }));
    await screen.findByRole("button", { name: "Notifications, 1 unread" });
    await user.click(screen.getByRole("button", { name: "Mark all read" }));
    await screen.findByRole("button", { name: "Notifications, 0 unread" });
    expect(mock.calls.filter(c => c.method === "POST").map(c => c.body)).toEqual([
      { incident_ids: ["inc-a"] }, { incident_ids: ["inc-b"] },
    ]);
    mock.append(item("inc-c", "New alert"));
    await act(async () => { await queryClient.refetchQueries({ queryKey: ["notification-inbox", "analyst-01"] }); });
    await screen.findByRole("button", { name: "Notifications, 1 unread" });
    expect(screen.getByText("New alert")).toBeInTheDocument();
  });

  it("opens the incident and submits its acknowledgement", async () => {
    const user = userEvent.setup();
    const mock = mockInbox([item("inc-new", "New incident")]);
    renderWithProviders(<>
      <NotificationCenter userId="analyst-01" />
      <Routes><Route path="/" element={<h1>Home</h1>} /><Route path="/incidents/inc-new" element={<h1>Incident details</h1>} /></Routes>
    </>);
    await user.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    await user.click(screen.getByRole("link", { name: /New incident/ }));
    expect(await screen.findByRole("heading", { name: "Incident details" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Incident notifications" })).not.toBeInTheDocument();
    await waitFor(() => expect(mock.calls.some(c => c.method === "POST" && c.body.incident_ids[0] === "inc-new")).toBe(true));
  });

  it("reports errors without claiming an unread count of zero", async () => {
    const user = userEvent.setup();
    mockApi([{ method: "GET", path: inboxPath, reply: () => apiError(500, "INTERNAL_ERROR") }]);
    renderWithProviders(<NotificationCenter userId="analyst-01" />);
    await user.click(screen.getByRole("button", { name: "Notifications" }));
    expect(await screen.findByText("Could not load notifications")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark all read" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Notifications, 0 unread" })).not.toBeInTheDocument();
  });

  it("leaves an unread item unchanged when acknowledgement fails", async () => {
    const user = userEvent.setup();
    mockApi([
      { method: "GET", path: inboxPath, reply: () => json(data([item("inc-a", "Alert A")])) },
      { method: "POST", path: readPath, reply: () => apiError(500, "INTERNAL_ERROR") },
    ]);
    renderWithProviders(<NotificationCenter userId="analyst-01" />);
    await user.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    await user.click(screen.getByRole("button", { name: "Mark inc-a read" }));
    expect(await screen.findByText("Could not mark notifications read")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Notifications, 1 unread" })).toBeInTheDocument();
  });
});
