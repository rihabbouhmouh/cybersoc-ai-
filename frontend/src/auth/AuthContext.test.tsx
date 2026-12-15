import { act, render, screen } from "@testing-library/react";
import { apiError, json, mockApi, type Route } from "../test/mockApi";
import { getSession } from "./session";
import { AuthProvider, useAuth } from "./AuthContext";

const loginRoute = (reply: Route["reply"]): Route => ({
  method: "POST",
  path: /\/api\/v1\/auth\/login$/,
  reply,
});

function Probe() {
  const { session, login, logout } = useAuth();
  return (
    <div>
      <p data-testid="session">{session ? `${session.userId}:${session.role}` : "signed-out"}</p>
      <button onClick={() => login("analyst-01", "analyst-dev-pass").catch(() => {})}>login</button>
      <button onClick={logout}>logout</button>
    </div>
  );
}

describe("AuthContext", () => {
  it("starts signed out when there is no stored session", () => {
    render(<AuthProvider><Probe /></AuthProvider>);
    expect(screen.getByTestId("session")).toHaveTextContent("signed-out");
  });

  it("login() stores the session and the hook re-renders with it", async () => {
    mockApi([
      loginRoute(() =>
        json({
          schema_version: "1.0", correlation_id: "c", access_token: "tok-1", token_type: "bearer",
          expires_in_seconds: 28800, user_id: "analyst-01", role: "analyst",
        }),
      ),
    ]);
    render(<AuthProvider><Probe /></AuthProvider>);
    await act(async () => {
      screen.getByText("login").click();
    });
    expect(screen.getByTestId("session")).toHaveTextContent("analyst-01:analyst");
    expect(getSession()).toEqual({ token: "tok-1", userId: "analyst-01", role: "analyst" });
  });

  it("a failed login does not create a session", async () => {
    mockApi([loginRoute(() => apiError(401, "UNAUTHENTICATED", "Incorrect username or password"))]);
    render(<AuthProvider><Probe /></AuthProvider>);
    await act(async () => {
      screen.getByText("login").click();
    });
    expect(screen.getByTestId("session")).toHaveTextContent("signed-out");
    expect(getSession()).toBeNull();
  });

  it("logout() clears the session", async () => {
    mockApi([
      loginRoute(() =>
        json({
          schema_version: "1.0", correlation_id: "c", access_token: "tok-1", token_type: "bearer",
          expires_in_seconds: 28800, user_id: "analyst-01", role: "analyst",
        }),
      ),
    ]);
    render(<AuthProvider><Probe /></AuthProvider>);
    await act(async () => {
      screen.getByText("login").click();
    });
    await act(async () => {
      screen.getByText("logout").click();
    });
    expect(screen.getByTestId("session")).toHaveTextContent("signed-out");
    expect(getSession()).toBeNull();
  });
});
