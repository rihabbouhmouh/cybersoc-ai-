import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, unwrap } from "./client";
import { isControl, isLiveEvent, type LiveEvent } from "./events";

const DEFAULT_RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 15000];
const MAX_EVENTS = 200;
const REFRESH_DEBOUNCE_MS = import.meta.env.MODE === "test" ? 20 : 150;

interface Options {
  retryDelaysMs?: number[];
}

/**
 * Live events of one incident. How it works (agreement section 7.1):
 *  1. ask for a one-use ticket (normal authentication), open the WebSocket with it
 *  2. subscribe to the incident, resuming after the last sequence number already seen
 *  3. events only tell the page that something changed: it refetches from the REST API,
 *     which stays the source of truth
 * After any disconnection it asks for a NEW ticket and resumes where it stopped. The agreement
 * is explicit that the server "may retain only a short replay window", so a reconnect after a
 * longer gap can be re-subscribed and confirmed ("subscribed") with zero events replayed -- that
 * is not evidence that nothing changed, just that the server didn't keep it. So every reconnect
 * (not the first connect, which is already backed by a fresh REST fetch on mount) reconciles with
 * a REST refetch as soon as it is re-subscribed, whether or not any events get replayed.
 */
export function useIncidentEvents(incidentId: string, options: Options = {}) {
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const retryDelays = options.retryDelaysMs ?? DEFAULT_RETRY_DELAYS_MS;

  useEffect(() => {
    let stopped = false;
    let socket: WebSocket | null = null;
    let attempt = 0;
    let lastSequence = 0;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let refreshTimer: ReturnType<typeof setTimeout> | undefined;
    let everSubscribed = false; // true once the FIRST "subscribed" has been handled
    const seen = new Set<string>();
    setEvents([]);
    setConnected(false);

    // Several events in a burst cause one refetch, not several.
    const refresh = () => {
      if (refreshTimer) return;
      refreshTimer = setTimeout(() => {
        refreshTimer = undefined;
        for (const queryKey of [["incident", incidentId], ["investigation"], ["evidence", incidentId], ["action"]]) {
          void queryClient.invalidateQueries({ queryKey });
        }
      }, REFRESH_DEBOUNCE_MS);
    };

    const scheduleReconnect = () => {
      if (stopped) return;
      const delay = retryDelays[Math.min(attempt, retryDelays.length - 1)];
      attempt += 1;
      retryTimer = setTimeout(() => void connect(), delay);
    };

    const onMessage = (raw: unknown) => {
      if (stopped) return;
      let data: unknown;
      try {
        data = JSON.parse(String(raw));
      } catch {
        return;
      }
      if (isControl(data)) {
        if (data.kind === "subscribed") {
          setConnected(true);
          attempt = 0;
          // Reconcile on every RE-subscribe: the server may have dropped events beyond its replay
          // window during the gap, in which case nothing will arrive to trigger refresh() below,
          // and the page would otherwise stay stale indefinitely. The very first subscribe doesn't
          // need this -- the page's own REST hooks already fetched fresh data on mount.
          if (everSubscribed) refresh();
          everSubscribed = true;
        }
        if (data.kind === "error" && data.code === "NOT_FOUND") {
          stopped = true; // the incident does not exist: retrying cannot help
          socket?.close();
        }
        return;
      }
      if (!isLiveEvent(data) || data.incident_id !== incidentId || seen.has(data.event_id)) return;
      seen.add(data.event_id);
      lastSequence = Math.max(lastSequence, data.sequence);
      setEvents((previous) => [...previous, data].sort((a, b) => a.sequence - b.sequence).slice(-MAX_EVENTS));
      refresh();
    };

    async function connect() {
      retryTimer = undefined;
      let ticket: string;
      try {
        ticket = (await unwrap(api.POST("/api/v1/ws/tickets"))).ticket;
      } catch {
        scheduleReconnect();
        return;
      }
      if (stopped) return;
      const origin = window.location.origin.replace(/^http/, "ws"); // http -> ws, https -> wss
      const ws = new WebSocket(`${origin}/api/v1/ws/incidents?token=${encodeURIComponent(ticket)}`);
      socket = ws;
      ws.onopen = () =>
        ws.send(JSON.stringify({ schema_version: "1.0", action: "subscribe", incident_id: incidentId, last_sequence: lastSequence }));
      ws.onmessage = (message) => onMessage(message.data);
      ws.onclose = () => {
        if (socket !== ws) return;
        socket = null;
        setConnected(false);
        scheduleReconnect();
      };
    }

    void connect();
    return () => {
      stopped = true;
      clearTimeout(retryTimer);
      clearTimeout(refreshTimer);
      socket?.close();
    };
  }, [incidentId, queryClient]); // eslint-disable-line react-hooks/exhaustive-deps -- retryDelays is read once

  return { events, connected };
}
