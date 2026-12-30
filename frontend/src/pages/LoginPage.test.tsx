import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { apiError, json, mockApi } from "../test/mockApi";
import { renderWithProviders } from "../test/render";
import { getSession } from "../auth/session";
import { LoginPage } from "./LoginPage";

const ui = (
  <Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route path="/" element={<p>incident list</p>} />
    <Route path="/incidents/inc-1" element={<p>incident detail</p>} />
  </Routes>
);

const loginOk = () =>
  json({
    schema_version: "1.0", correlation_id: "c", access_token: "tok-1", token_type: "bearer",
    expires_in_seconds: 28800, user_id: "analyst-01", role: "analyst",
  });

describe("LoginPage", () => {
  it("signs in and lands on the incident list", async () => {
    const user = userEvent.setup();
    mockApi([{ method: "POST", path: /\/api\/v1\/auth\/login$/, reply: loginOk }]);
    renderWithProviders(ui, "/login", { session: null });
    await user.type(screen.getByLabelText("Username"), "analyst-01");
    await user.type(screen.getByLabelText("Password"), "analyst-dev-pass");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("incident list")).toBeInTheDocument();
    expect(getSession()).toEqual({ token: "tok-1", userId: "analyst-01", role: "analyst" });
  });

  it("shows a plain error on a wrong password and does not navigate", async () => {
    const user = userEvent.setup();
    mockApi([{
      method: "POST", path: /\/api\/v1\/auth\/login$/,
      reply: () => apiError(401, "UNAUTHENTICATED", "Incorrect username or password"),
    }]);
    renderWithProviders(ui, "/login", { session: null });
    await user.type(screen.getByLabelText("Username"), "analyst-01");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect username or password.")).toBeInTheDocument();
    expect(screen.queryByText("incident list")).toBeNull();
    expect(getSession()).toBeNull();
  });

  it("already signed in: redirects away from /login instead of showing the form", async () => {
    renderWithProviders(ui, "/login"); // default session from renderWithProviders is signed in
    await waitFor(() => expect(screen.getByText("incident list")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Sign in" })).toBeNull();
  });
});
