import { clearSession, getSession, setSession } from "../auth/session";
import { mockApi } from "../test/mockApi";
import { api, unwrap } from "./client";

describe("api client auth middleware", () => {
  it("attaches no Authorization header when signed out", async () => {
    mockApi([{ method: "GET", path: /\/api\/v1\/health$/, reply: (req) => Response.json({ seen: req.headers.get("authorization") }) }]);
    const body = await unwrap(api.GET("/api/v1/health"));
    expect((body as unknown as { seen: string | null }).seen).toBeNull();
  });

  it("attaches the session's bearer token to every request", async () => {
    setSession({ token: "tok-xyz", userId: "analyst-01", role: "analyst" });
    mockApi([{ method: "GET", path: /\/api\/v1\/health$/, reply: (req) => Response.json({ seen: req.headers.get("authorization") }) }]);
    const body = await unwrap(api.GET("/api/v1/health"));
    expect((body as unknown as { seen: string | null }).seen).toBe("Bearer tok-xyz");
  });

  it("clears the session on a 401 from a protected route", async () => {
    setSession({ token: "stale", userId: "analyst-01", role: "analyst" });
    mockApi([{
      method: "GET", path: /\/api\/v1\/incidents$/,
      reply: () =>
        Response.json(
          { schema_version: "1.0", correlation_id: "c", error: { code: "UNAUTHENTICATED", message: "expired", details: {}, retryable: false } },
          { status: 401 },
        ),
    }]);
    await expect(unwrap(api.GET("/api/v1/incidents"))).rejects.toThrow();
    expect(getSession()).toBeNull();
  });

  it("a 401 from /auth/login (a wrong password) does not clear an unrelated existing session", async () => {
    setSession({ token: "still-good", userId: "analyst-01", role: "analyst" });
    mockApi([{
      method: "POST", path: /\/api\/v1\/auth\/login$/,
      reply: () =>
        Response.json(
          { schema_version: "1.0", correlation_id: "c", error: { code: "UNAUTHENTICATED", message: "bad password", details: {}, retryable: false } },
          { status: 401 },
        ),
    }]);
    await expect(unwrap(api.POST("/api/v1/auth/login", { body: { username: "x", password: "y" } }))).rejects.toThrow();
    expect(getSession()).toEqual({ token: "still-good", userId: "analyst-01", role: "analyst" });
    clearSession();
  });
});
