import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { formatDateTime } from "../lib/format";
import { Badge } from "./Badge";
import { ErrorNotice } from "./ErrorNotice";

/** Read receipts belong to the authenticated account. The inbox is independent of list filters. */
export function NotificationCenter({ userId }: { userId: string }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  const queryClient = useQueryClient();
  const key = ["notification-inbox", userId];
  const inbox = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/notifications", { signal })),
    refetchInterval: 10_000,
  });
  const markRead = useMutation({
    mutationFn: (incidentIds: string[]) => unwrap(api.POST("/api/v1/notifications/read", {
      body: { incident_ids: incidentIds },
    })),
    onSuccess: async () => {
      // Refetch authoritative receipt state after committing, rather than guessing the count.
      await queryClient.invalidateQueries({ queryKey: key });
    },
  });

  useEffect(() => { setOpen(false); }, [location.key]);
  useEffect(() => {
    if (!open) return;
    function outside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const items = inbox.data?.items ?? [];
  const unread = inbox.data?.unread_count;
  const unreadIds = items.filter(item => !item.read).map(item => item.incident_id);
  const label = unread === undefined ? "Notifications" : `Notifications, ${unread} unread`;

  return <div className="notification-center" ref={root}>
    <button type="button" className="notification-trigger" aria-label={label} aria-expanded={open}
      aria-controls={open ? panelId : undefined} ref={trigger} onClick={() => setOpen(value => !value)}>
      <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9Z" />
        <path d="M10 21h4" />
      </svg>
      {Boolean(unread) && <span className="notification-count" aria-hidden="true">{unread}</span>}
      {inbox.isError && <span className="notification-warning" aria-hidden="true">!</span>}
    </button>
    {open && <section id={panelId} className="notification-panel" aria-label="Incident notifications">
      <div className="notification-head">
        <div><h2>Notifications</h2>
          <p className="muted small" aria-live="polite">{unread === undefined ? "Latest incidents" : `${unread} unread · Latest 30 incidents`}</p>
        </div>
        <button type="button" className="notification-close" aria-label="Close notifications"
          onClick={() => { setOpen(false); trigger.current?.focus(); }}>×</button>
      </div>
      <div className="notification-tools">
        <button type="button" disabled={inbox.isFetching} onClick={() => void inbox.refetch()}>
          {inbox.isFetching ? "Refreshing…" : "Refresh"}
        </button>
        <button type="button" disabled={!unreadIds.length || markRead.isPending || inbox.isError}
          onClick={() => markRead.mutate(unreadIds)}>Mark all read</button>
      </div>
      {inbox.isPending && <p className="notification-state muted" role="status">Loading notifications…</p>}
      {inbox.isError && <div className="notification-state"><ErrorNotice title="Could not load notifications" error={inbox.error} />
        {inbox.data && <p className="muted small">Showing last successful results.</p>}</div>}
      {markRead.isError && <div className="notification-state"><ErrorNotice title="Could not mark notifications read" error={markRead.error} /></div>}
      {inbox.isSuccess && !items.length && <p className="notification-state muted">No incident notifications yet.</p>}
      <ul className="notification-list">
        {items.map(item => <li key={item.incident_id} className={item.read ? "notification-item" : "notification-item unread"}>
          <span aria-hidden="true" className="notification-dot" />
          <Link className="notification-link" to={`/incidents/${encodeURIComponent(item.incident_id)}`}
            onClick={() => { if (!item.read) markRead.mutate([item.incident_id]); setOpen(false); }}>
            <span className="notification-incident-title">{item.title}</span>
            <span className="notification-meta"><Badge value={item.severity} /><span>{formatDateTime(item.created_at)}</span></span>
            <span className="muted small">{item.incident_id}</span>
          </Link>
          {!item.read && <button type="button" className="notification-read" disabled={markRead.isPending || inbox.isError}
            aria-label={`Mark ${item.incident_id} read`} onClick={() => markRead.mutate([item.incident_id])}>✓</button>}
          <span className="sr-only">{item.read ? "Read" : "Unread"}</span>
        </li>)}
      </ul>
      <footer className="notification-footer">
        <span className="muted small">Checks every 10s while visible</span>
        <Link to="/" onClick={() => setOpen(false)}>All incidents</Link>
      </footer>
    </section>}
  </div>;
}
