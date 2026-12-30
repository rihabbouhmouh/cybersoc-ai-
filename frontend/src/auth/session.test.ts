import { clearSession, getSession, setSession, subscribeToSession } from "./session";

describe("session", () => {
  it("round-trips a session through sessionStorage", () => {
    expect(getSession()).toBeNull();
    setSession({ token: "t", userId: "analyst-01", role: "analyst" });
    expect(getSession()).toEqual({ token: "t", userId: "analyst-01", role: "analyst" });
  });

  it("clears the session", () => {
    setSession({ token: "t", userId: "analyst-01", role: "analyst" });
    clearSession();
    expect(getSession()).toBeNull();
  });

  it("ignores malformed data left in storage rather than throwing", () => {
    sessionStorage.setItem("soc.session", "not json");
    expect(getSession()).toBeNull();
    sessionStorage.setItem("soc.session", JSON.stringify({ token: "t" })); // missing fields
    expect(getSession()).toBeNull();
  });

  it("notifies subscribers on set and clear", () => {
    const seen: string[] = [];
    const unsubscribe = subscribeToSession(() => seen.push("changed"));
    setSession({ token: "t", userId: "analyst-01", role: "analyst" });
    clearSession();
    expect(seen).toEqual(["changed", "changed"]);
    unsubscribe();
    setSession({ token: "t2", userId: "admin-01", role: "admin" });
    expect(seen).toEqual(["changed", "changed"]); // no longer listening
  });
});
