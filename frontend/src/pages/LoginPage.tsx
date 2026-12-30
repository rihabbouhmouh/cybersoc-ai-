import { useState, type FormEvent } from "react";
import { useLocation, useNavigate, Navigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";

function loginErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "Unexpected error. Please try again.";
  if (error.code === "UNAUTHENTICATED") return "Incorrect username or password.";
  if (error.code === "NETWORK_ERROR") return "Could not reach the server. Please try again.";
  return error.retryable ? "The server had a problem. Please try again." : error.message;
}

export function LoginPage() {
  const { session, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);

  // Already signed in (e.g. opened /login directly in a second tab's session, or a bookmark):
  // go straight back to where the user was headed, or the incident list.
  if (session) {
    const from = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={from} replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setPending(true);
    try {
      await login(username, password);
      const from = (location.state as { from?: string } | null)?.from ?? "/";
      navigate(from, { replace: true });
    } catch (caught) {
      setError(caught);
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="login">
      <div className="login-brand"><span className="brand-mark" aria-hidden="true">C</span> CyberSOC <strong>AI</strong></div>
      <h1>Sign in</h1>
      <p className="muted">Access your security operations workspace.</p>
      <form onSubmit={onSubmit} className="login-form">
        <label>
          Username
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoFocus
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error !== null && (
          <p className="notice notice-error" role="alert">
            {loginErrorMessage(error)}
          </p>
        )}
        <button type="submit" className="primary" disabled={pending}>
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </section>
  );
}
