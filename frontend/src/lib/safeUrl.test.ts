import { safeHttpsUrl } from "./safeUrl";

describe("safeHttpsUrl", () => {
  it("accepts a plain https address", () => {
    expect(safeHttpsUrl("https://attack.mitre.org/techniques/T1110/")).toBe("https://attack.mitre.org/techniques/T1110/");
  });

  it.each([
    "http://example.com",
    "javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "https://user:pass@example.com/",
    "//example.com",
    "/relative/path",
    "not a url",
    "",
  ])("rejects %s", (value) => {
    expect(safeHttpsUrl(value)).toBeNull();
  });

  it("rejects missing values", () => {
    expect(safeHttpsUrl(null)).toBeNull();
    expect(safeHttpsUrl(undefined)).toBeNull();
  });
});
