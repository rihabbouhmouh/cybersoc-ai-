import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { setSession } from "./session";
import { AuthProvider } from "./AuthContext";
import { RequireAuth } from "./RequireAuth";

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<p>login page</p>} />
          <Route path="/secret" element={<RequireAuth><p>secret content</p></RequireAuth>} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("RequireAuth", () => {
  it("redirects to /login when there is no session", () => {
    renderAt("/secret");
    expect(screen.getByText("login page")).toBeInTheDocument();
    expect(screen.queryByText("secret content")).toBeNull();
  });

  it("renders the protected content when a session exists", () => {
    setSession({ token: "t", userId: "analyst-01", role: "analyst" });
    renderAt("/secret");
    expect(screen.getByText("secret content")).toBeInTheDocument();
  });
});
