import { createContext, useContext, useSyncExternalStore, type ReactNode } from "react";
import { api, unwrap } from "../api/client";
import { clearSession, getSession, setSession, subscribeToSession, type Session } from "./session";

interface AuthValue {
  session: Session | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  // useSyncExternalStore (not useState) because the session can also change from outside React:
  // the client's 401 handler (api/client.ts) clears it on a response, not from inside a component.
  const session = useSyncExternalStore(subscribeToSession, getSession, getSession);

  async function login(username: string, password: string): Promise<void> {
    const body = await unwrap(api.POST("/api/v1/auth/login", { body: { username, password } }));
    setSession({ token: body.access_token, userId: body.user_id, role: body.role });
  }

  function logout(): void {
    clearSession();
  }

  return <AuthContext.Provider value={{ session, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth() must be used inside <AuthProvider>");
  return value;
}
