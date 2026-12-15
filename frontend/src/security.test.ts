// Source-level security rules for the web app (Student 4 baseline).
// They fail the build if someone adds an unsafe pattern by accident.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, sep } from "node:path";

// The tests run from the frontend folder (pnpm test), so src/ is next to the current directory.
const SRC = import.meta.dirname ?? join(process.cwd(), "src");

function listFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? listFiles(path) : [path];
  });
}

const sources = listFiles(SRC).filter(
  (file) => /\.(ts|tsx)$/.test(file) && !/\.test\.tsx?$/.test(file) && !file.endsWith("schema.d.ts") && !file.includes(`${sep}test${sep}`),
);

const FORBIDDEN: [string, RegExp][] = [
  ["raw HTML injection", /dangerouslySetInnerHTML/],
  ["innerHTML assignment", /\.(inner|outer)HTML\s*=/],
  ["eval", /\beval\s*\(/],
  ["Function constructor", /new\s+Function\s*\(/],
  ["document.write", /document\.write/],
  // sessionStorage is the Step 8 token strategy (src/auth/session.ts): cleared when the tab
  // closes, never shared across tabs. localStorage stays forbidden -- it would persist the
  // access token indefinitely across browser restarts, a needlessly larger XSS blast radius.
  ["localStorage (persists the access token indefinitely; use sessionStorage -- see src/auth/session.ts)", /localStorage/],
  ["console.log (could leak tokens or personal data)", /console\.log/],
  ["a hard-coded ws:// address (use the page origin, so https pages get wss)", /["'`]ws:\/\//],
];

describe("source security rules", () => {
  it("finds the source files", () => {
    expect(sources.length).toBeGreaterThan(10);
  });

  it.each(FORBIDDEN)("does not use %s", (_label, pattern) => {
    const offenders = sources.filter((file) => pattern.test(readFileSync(file, "utf8")));
    expect(offenders).toEqual([]);
  });

  it("only reads the allowed public environment values", () => {
    // MODE is Vite's built-in mode name (development, production, test), not a setting or a secret.
    // VITE_GRAFANA_URL is a public, non-secret base URL for linking out to Grafana (observability
    // dashboards) -- Grafana enforces its own access control, so this is just where to point the link.
    const allowed = new Set(["MODE", "VITE_GRAFANA_URL"]);
    const used = new Set<string>();
    for (const file of sources) {
      for (const match of readFileSync(file, "utf8").matchAll(/import\.meta\.env\.(\w+)/g)) used.add(match[1]);
    }
    expect([...used].filter((name) => !allowed.has(name))).toEqual([]);
  });

  it("confines sessionStorage (the access token) to src/auth/session.ts", () => {
    // Everything else must go through getSession()/setSession()/clearSession(), never touch
    // sessionStorage directly -- one place to get the token's read/write/clear logic right.
    const offenders = sources.filter(
      (file) => !file.endsWith(`${sep}auth${sep}session.ts`) && /sessionStorage/.test(readFileSync(file, "utf8")),
    );
    expect(offenders).toEqual([]);
  });
});
