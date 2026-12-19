// A tiny in-browser backend for VITE_USE_MOCKS=true (contract 11.4).
//
//   registerMock("GET", "/events/{e}/guests", ({ params, body, query }) => ({ guests }))
//
// Patterns use {param} segments. A handler returns the response body (or a promise of it);
// throwing a MockError(status, message) answers with that status, any other Error is a 400.
// Each owner registers handlers in their own file: venue.ts (A), guests.ts (B), plan.ts (C), live.ts (D).
import { ApiError } from "@/api/client";

export interface MockContext {
  params: Record<string, string>;
  body: unknown;
  query: Record<string, string>;
}

// Handlers may narrow the context (most only read params and body).
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type MockHandler = (ctx: any) => unknown;

export class MockError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

interface Route {
  method: string;
  pattern: string;
  regex: RegExp;
  names: string[];
  handler: MockHandler;
}

const routes: Route[] = [];
const FAKE_DELAY_MS = 300;

export function registerMock(method: string, pattern: string, handler: MockHandler): void {
  const names: string[] = [];
  const source = pattern
    .split("/")
    .map((segment) =>
      segment
        // Escape everything, then turn {name} back into a capture ("guests:bulk" keeps its colon).
        .replace(/[.*+?^$()|[\]\\]/g, "\\$&")
        .replace(/\{(\w+)\}/g, (_, name: string) => {
          names.push(name);
          return "([^/]+)";
        }),
    )
    .join("/");
  const route = { method: method.toUpperCase(), pattern, regex: new RegExp(`^${source}$`), names, handler };
  const existing = routes.findIndex((r) => r.method === route.method && r.pattern === pattern);
  if (existing >= 0) routes[existing] = route;
  else routes.push(route);
}

let loaded: Promise<unknown> | null = null;
/** Handler files import this module, so they are loaded lazily to avoid an import cycle. */
function loadHandlers(): Promise<unknown> {
  loaded ??= Promise.all([import("./venue"), import("./guests"), import("./plan"), import("./live")]);
  return loaded;
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export async function resolveMock(method: string, path: string, body: unknown): Promise<unknown> {
  await loadHandlers();
  const [pathname, search = ""] = path.split("?");
  const query = Object.fromEntries(new URLSearchParams(search));
  for (const route of routes) {
    if (route.method !== method.toUpperCase()) continue;
    const match = route.regex.exec(pathname);
    if (!match) continue;
    const params = Object.fromEntries(route.names.map((name, i) => [name, decodeURIComponent(match[i + 1])]));
    await wait(FAKE_DELAY_MS);
    try {
      const result = await route.handler({ params, body, query });
      // A copy, like JSON over the wire: pages can never mutate the mock's own state.
      return result === undefined ? null : structuredClone(result);
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (err instanceof MockError) throw new ApiError(err.status, err.message);
      throw new ApiError(400, err instanceof Error ? err.message : "Mock failed");
    }
  }
  await wait(FAKE_DELAY_MS);
  throw new ApiError(404, `No mock for ${method.toUpperCase()} ${pathname}`);
}
