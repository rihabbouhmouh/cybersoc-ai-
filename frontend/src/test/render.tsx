import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { AuthProvider } from "../auth/AuthContext";
import { setSession, type Session } from "../auth/session";

export interface RenderOptions {
  /** The session in place when the component mounts. Defaults to a signed-in analyst (most
   * component tests are not testing auth itself, so they should see a normal, logged-in app).
   * Pass null to render as signed out (for auth/login/guard tests). */
  session?: Session | null;
}

const DEFAULT_TEST_SESSION: Session = { token: "test-token", userId: "analyst-01", role: "analyst" };

export function renderWithProviders(ui: ReactElement, route = "/", options: RenderOptions = {}) {
  const { session = DEFAULT_TEST_SESSION } = options;
  if (session) setSession(session);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const result = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[route]}>
        <AuthProvider>{ui}</AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...result, queryClient };
}
