import createClient, { type Middleware } from "openapi-fetch";
import { clearSession, getSession } from "../auth/session";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export function newId(prefix: string): string {
  return `${prefix}-${crypto.randomUUID().replaceAll("-", "").slice(0, 16)}`;
}

/** Error built from the API's standard ErrorResponse (agreement section 8.1). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly retryable: boolean,
    readonly correlationId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function toApiError(error: unknown, response: Response): ApiError {
  const body = error as Partial<Schemas["ErrorResponse"]> | undefined;
  const inner = body?.error;
  if (inner && typeof inner.code === "string") {
    return new ApiError(response.status, inner.code, inner.message, Boolean(inner.retryable), body?.correlation_id);
  }
  return new ApiError(response.status, "UNKNOWN_ERROR", `Unexpected response (${response.status})`, response.status >= 500);
}

export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await call;
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the API. Is the backend running?", true);
  }
  if (result.error !== undefined || result.data === undefined) throw toApiError(result.error, result.response);
  return result.data;
}

const correlation: Middleware = {
  onRequest({ request }) {
    request.headers.set("X-Correlation-ID", newId("corr"));
    return request;
  },
};

// Attaches the signed-in user's token to every call. Login itself and /auth/me have no token yet
// to attach (fine: the backend's own Depends(get_current_user) is what actually enforces auth --
// this middleware only saves every call site from doing it by hand).
const auth: Middleware = {
  onRequest({ request }) {
    const session = getSession();
    if (session) request.headers.set("Authorization", `Bearer ${session.token}`);
    return request;
  },
  onResponse({ request, response }) {
    // A 401 means the token is missing, expired, invalid, or the account was deactivated -- in
    // every case the session is no longer good for anything, so drop it. Not for the login route
    // itself: a wrong password is also a 401, and that must not clear a session that was never
    // the problem (there usually isn't one yet anyway, but a stale tab could still have one).
    if (response.status === 401 && !request.url.endsWith("/api/v1/auth/login")) clearSession();
    return response;
  },
};

// Same origin as the page: the Vite dev proxy forwards /api to FastAPI.
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request: Request) => globalThis.fetch(request), // looked up at call time (tests replace it)
});
api.use(correlation);
api.use(auth);
