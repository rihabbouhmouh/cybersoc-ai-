import { ApiError } from "../api/client";

export function ErrorNotice({ error, title = "Something went wrong" }: { error: unknown; title?: string }) {
  const api = error instanceof ApiError ? error : null;
  return (
    <div className="notice notice-error" role="alert">
      <strong>{title}</strong>
      <p>{api ? api.message : "Unexpected error."}</p>
      {api && (
        <p className="muted small">
          {api.code}
          {api.correlationId ? ` · ref ${api.correlationId}` : ""}
        </p>
      )}
    </div>
  );
}
