import { vi } from "vitest";

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

export function apiError(status: number, code: string, message = "problem", retryable = false): Response {
  return json({ schema_version: "1.0", correlation_id: "corr-test", error: { code, message, details: {}, retryable } }, status);
}

export interface Route {
  method: string;
  path: RegExp;
  reply: (request: Request) => Response | Promise<Response>;
}

export interface Call {
  method: string;
  url: URL;
  body?: any;
}

/** Replaces fetch for one test. Unknown routes answer 404 in the standard error format. */
export function mockApi(routes: Route[]) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: Request) => {
    const url = new URL(input.url);
    let body: unknown;
    if (input.method !== "GET") {
      try {
        body = await input.clone().json();
      } catch {
        body = undefined;
      }
    }
    calls.push({ method: input.method, url, body });
    const route = routes.find((r) => r.method === input.method && r.path.test(url.pathname));
    return route ? route.reply(input) : apiError(404, "NOT_FOUND", "no mock for this route");
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls };
}
