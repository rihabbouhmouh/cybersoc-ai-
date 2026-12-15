import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, vi } from "vitest";
import { FakeWebSocket } from "./fakeWebSocket";

beforeEach(() => {
  FakeWebSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeWebSocket); // no test opens a real connection
});

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear(); // the access token lives here (src/auth/session.ts): never leak between tests
});
