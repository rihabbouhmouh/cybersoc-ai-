import { useState } from "react";
import { api, ApiError, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice } from "./ErrorNotice";

export function IncidentReportButton({ incidentId, ready }: { incidentId: string; ready: boolean }) {
  const { session } = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (!session || !["analyst", "admin"].includes(session.role)) return null;

  async function download() {
    setPending(true);
    setError(null);
    try {
      const blob = await unwrap(api.GET("/api/v1/incidents/{incident_id}/report", {
        params: { path: { incident_id: incidentId } }, parseAs: "blob",
      }));
      if (blob.type.split(";")[0] !== "application/pdf" || !blob.size) {
        throw new ApiError(200, "INVALID_REPORT", "The server did not return a PDF report.", false);
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "cybersoc-report-" + incidentId.replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 90) + ".pdf";
      document.body.appendChild(link);
      try { link.click(); }
      finally {
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="report-download">
      <button type="button" disabled={!ready || pending} onClick={download}>
        {pending ? "Preparing PDF…" : "Download PDF"}
      </button>
      {!ready && <span className="muted small">Available after investigation.</span>}
      {error != null && <ErrorNotice error={error} title="Could not download the report" />}
    </div>
  );
}
