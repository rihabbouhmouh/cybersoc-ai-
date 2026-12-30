import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { FakeWebSocket } from "../test/fakeWebSocket";
import { liveEvent, resetTickets, subscribed, ticketRoute } from "../test/liveEvents";
import { apiError, json, mockApi, type Route } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { describeEvent } from "./events";
import { useIncidentEvents } from "./useIncidentEvents";

function Probe({ incidentId = "inc-1", retryDelaysMs = [10] }: { incidentId?: string; retryDelaysMs?: number[] }) {
  const { events, connected } = useIncidentEvents(incidentId, { retryDelaysMs });
  return (
    <div>
      <span data-testid="state">{connected ? "live" : "off"}</span>
      <ol>
        {events.map((event) => (
          <li key={event.event_id}>{`${event.sequence}: ${describeEvent(event)}`}</li>
        ))}
      </ol>
    </div>
  );
}

const queued = (n: number) => liveEvent(n, "investigation.queued", { investigation_id: "inv-1" });
const sockets = () => FakeWebSocket.instances;
const lastSocket = () => sockets()[sockets().length - 1];

beforeEach(() => resetTickets());

describe("useIncidentEvents", () => {
  it("asks for a ticket, connects with it over ws, and subscribes from the start", async () => {
    mockApi([ticketRoute()]);
    renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    expect(sockets()[0].url).toMatch(/^ws:\/\/[^/]+\/api\/v1\/ws\/incidents\?token=ticket-1$/);
    act(() => sockets()[0].open());
    expect(JSON.parse(sockets()[0].sent[0])).toEqual({
      schema_version: "1.0", action: "subscribe", incident_id: "inc-1", last_sequence: 0 });
    expect(screen.getByTestId("state")).toHaveTextContent("off");
    act(() => sockets()[0].receive(subscribed()));
    expect(screen.getByTestId("state")).toHaveTextContent("live");
  });

  it("shows events in order and ignores duplicates, other incidents and garbage", async () => {
    mockApi([ticketRoute()]);
    renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => {
      const socket = sockets()[0];
      socket.receive(queued(2));
      socket.receive(liveEvent(1, "investigation.started", { investigation_id: "inv-1" }));
      socket.receive(queued(2)); // duplicate
      socket.receive(liveEvent(3, "investigation.queued", { investigation_id: "x" }, "inc-OTHER"));
      socket.receive("not json at all");
      socket.receive({ sequence: 9 });
    });
    const items = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(["1: Investigation started", "2: Investigation queued"]);
  });

  it("reconnects with a NEW ticket and resumes after the last sequence it saw", async () => {
    mockApi([ticketRoute()]);
    renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => {
      sockets()[0].open();
      sockets()[0].receive(subscribed());
      sockets()[0].receive(queued(1));
      sockets()[0].receive(liveEvent(2, "investigation.started", { investigation_id: "inv-1" }));
      sockets()[0].serverClose();
    });
    expect(screen.getByTestId("state")).toHaveTextContent("off");
    await waitFor(() => expect(sockets()).toHaveLength(2));
    expect(sockets()[1].url).toMatch(/token=ticket-2$/); // never the old, used-up ticket
    act(() => sockets()[1].open());
    expect(JSON.parse(sockets()[1].sent[0]).last_sequence).toBe(2);
    act(() => sockets()[1].receive(subscribed()));
    expect(screen.getByTestId("state")).toHaveTextContent("live");
    expect(screen.getAllByRole("listitem")).toHaveLength(2); // history is kept, nothing duplicated
  });

  it("reconciles via REST on reconnect even when the server replays no events at all", async () => {
    // Covers the agreement's "server may retain only a short replay window" case: after a longer
    // gap the server can legitimately resubscribe with nothing to replay, and the client must not
    // assume that means nothing changed.
    mockApi([ticketRoute()]);
    const { queryClient } = renderWithProviders(<Probe />);
    const spy = vi.spyOn(queryClient, "invalidateQueries");
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => {
      sockets()[0].open();
      sockets()[0].receive(subscribed()); // first subscribe: no reconcile needed yet
    });
    expect(spy).not.toHaveBeenCalled();

    act(() => sockets()[0].serverClose());
    await waitFor(() => expect(sockets()).toHaveLength(2));
    act(() => {
      sockets()[1].open();
      sockets()[1].receive(subscribed()); // re-subscribed after a reconnect, zero events replayed
    });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    const keys = spy.mock.calls.map((call) => JSON.stringify(call[0]?.queryKey));
    expect(keys).toContain(JSON.stringify(["incident", "inc-1"]));
    expect(keys).toContain(JSON.stringify(["investigation"]));
  });

  it("keeps trying when the ticket request fails", async () => {
    let calls = 0;
    const flaky: Route = {
      method: "POST", path: /\/api\/v1\/ws\/tickets$/,
      reply: () => (++calls === 1 ? apiError(500, "INTERNAL_ERROR", "boom", true)
        : json({ schema_version: "1.0", correlation_id: "c", ticket: "ticket-ok", expires_in_seconds: 30 }, 201)),
    };
    mockApi([flaky]);
    renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    expect(sockets()[0].url).toMatch(/token=ticket-ok$/);
    expect(calls).toBe(2);
  });

  it("stops for good when the server says the incident does not exist", async () => {
    mockApi([ticketRoute()]);
    renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => sockets()[0].receive({ schema_version: "1.0", kind: "error", code: "NOT_FOUND", incident_id: "inc-1" }));
    await new Promise((resolve) => setTimeout(resolve, 80)); // several retry delays
    expect(sockets()).toHaveLength(1);
    expect(sockets()[0].closed).toBe(true);
  });

  it("closes the socket and cancels a pending reconnect when the page goes away", async () => {
    mockApi([ticketRoute()]);
    const { unmount } = renderWithProviders(<Probe retryDelaysMs={[100]} />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => sockets()[0].serverClose()); // a reconnect is now scheduled
    unmount();
    await new Promise((resolve) => setTimeout(resolve, 250));
    expect(sockets()).toHaveLength(1);

    const second = renderWithProviders(<Probe />);
    await waitFor(() => expect(sockets()).toHaveLength(2));
    second.unmount();
    expect(lastSocket().closed).toBe(true);
  });

  it("refetches the REST data after events, once per burst", async () => {
    mockApi([ticketRoute()]);
    const { queryClient } = renderWithProviders(<Probe />);
    const spy = vi.spyOn(queryClient, "invalidateQueries");
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => {
      for (let n = 1; n <= 3; n++) sockets()[0].receive(queued(n));
    });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    const keys = spy.mock.calls.map((call) => JSON.stringify(call[0]?.queryKey));
    expect(keys.filter((key) => key === JSON.stringify(["incident", "inc-1"]))).toHaveLength(1);
    expect(keys).toContain(JSON.stringify(["investigation"]));
    expect(keys).toContain(JSON.stringify(["evidence", "inc-1"]));
    expect(keys).toContain(JSON.stringify(["action"]));
  });

  it("starts over when the page shows another incident", async () => {
    const user = userEvent.setup();
    function Switcher() {
      const [incidentId, setIncidentId] = useState("inc-1");
      return (
        <>
          <button onClick={() => setIncidentId("inc-2")}>switch</button>
          <Probe incidentId={incidentId} />
        </>
      );
    }
    mockApi([ticketRoute()]);
    renderWithProviders(<Switcher />);
    await waitFor(() => expect(sockets()).toHaveLength(1));
    act(() => sockets()[0].receive(queued(1)));
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "switch" }));
    await waitFor(() => expect(sockets()).toHaveLength(2));
    expect(sockets()[0].closed).toBe(true);
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    act(() => sockets()[1].open());
    expect(JSON.parse(sockets()[1].sent[0])).toMatchObject({ incident_id: "inc-2", last_sequence: 0 });
  });
});
