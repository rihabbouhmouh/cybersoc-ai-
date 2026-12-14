// The access token lives in sessionStorage (Step 8 decision): cleared when the tab closes, never
// shared across tabs. A storage that instead survives closing the browser was deliberately ruled
// out -- that would keep the token around indefinitely, a larger XSS blast radius for no real
// benefit here (the backend token itself has an 8h lifetime regardless of where it is kept).
//
// Role is a convenience cache for the UI only (greeting, nav), never a trust boundary: every
// request still re-reads the real role server-side (see backend/auth.py), so a stale cached role
// here can at most show the wrong label for a moment, never grant anything.
export interface Session {
  token: string;
  userId: string;
  role: "viewer" | "analyst" | "admin";
}

const KEY = "soc.session";
// Plain DOM event so any part of the app can react to a session change without prop-drilling or a
// dedicated state library; CustomEvent carries nothing sensitive (listeners re-read storage themselves).
const CHANGED = "soc:session-changed";

// getSession() is used as a useSyncExternalStore getSnapshot (AuthContext.tsx), which requires a
// STABLE reference as long as the underlying value has not changed -- returning a freshly parsed
// object on every call, even with identical content, causes an infinite re-render loop. So this
// caches the parsed value against the raw string it came from, and only re-parses when the raw
// storage content actually differs (including when a test or another code path writes it directly).
let cachedRaw: string | null | undefined;
let cachedValue: Session | null = null;

function parse(raw: string): Session | null {
  try {
    const parsed = JSON.parse(raw);
    if (typeof parsed?.token === "string" && typeof parsed?.userId === "string" && typeof parsed?.role === "string") {
      return parsed as Session;
    }
    return null;
  } catch {
    return null;
  }
}

export function getSession(): Session | null {
  let raw: string | null;
  try {
    raw = sessionStorage.getItem(KEY);
  } catch {
    return null; // storage can throw (private browsing, disabled storage): treat as signed out
  }
  if (raw !== cachedRaw) {
    cachedRaw = raw;
    cachedValue = raw === null ? null : parse(raw);
  }
  return cachedValue;
}

export function setSession(session: Session): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(session));
  } catch {
    // Storage unavailable: the user stays effectively signed out for this tab (every call will
    // then 401 and clearSession() will run), rather than throwing out of a login button click.
  }
  window.dispatchEvent(new CustomEvent(CHANGED));
}

export function clearSession(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // ignore
  }
  window.dispatchEvent(new CustomEvent(CHANGED));
}

export function subscribeToSession(callback: () => void): () => void {
  window.addEventListener(CHANGED, callback);
  return () => window.removeEventListener(CHANGED, callback);
}
