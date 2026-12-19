// The one way the frontend talks to the backend (contract 11.2).
//   api.get<T>(path, { public? })  api.post / put / patch / del
// Coordinator calls carry the Cognito ID token; public calls (guest, table, kiosk pages) carry none.
// With VITE_USE_MOCKS=true every request is answered by src/mocks instead of the network.
import { fetchAuthSession } from "aws-amplify/auth";

export interface RequestOptions {
  /** No Authorization header: the guest token in the path or body is the credential. */
  public?: boolean;
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export const USE_MOCKS = import.meta.env.VITE_USE_MOCKS === "true";
const BASE_URL = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

async function idToken(): Promise<string> {
  try {
    const session = await fetchAuthSession();
    const token = session.tokens?.idToken?.toString();
    if (token) return token;
  } catch {
    // fall through: not signed in
  }
  throw new ApiError(401, "Please sign in again");
}

async function request<T>(method: string, path: string, body: unknown, opts?: RequestOptions): Promise<T> {
  if (USE_MOCKS) {
    const { resolveMock } = await import("@/mocks");
    return (await resolveMock(method, path, body)) as T;
  }
  if (!BASE_URL) throw new ApiError(0, "VITE_API_URL is not set (or set VITE_USE_MOCKS=true)");

  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (!opts?.public) headers.Authorization = `Bearer ${await idToken()}`;

  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "No connection. Check the network and try again.");
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    const fromServer = data && typeof data === "object" ? (data as { error?: unknown; message?: unknown }) : {};
    const message = fromServer.error ?? fromServer.message;
    throw new ApiError(response.status, typeof message === "string" ? message : `Request failed (${response.status})`);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string, opts?: RequestOptions) => request<T>("GET", path, undefined, opts),
  post: <T>(path: string, body?: unknown, opts?: RequestOptions) => request<T>("POST", path, body ?? {}, opts),
  put: <T>(path: string, body?: unknown, opts?: RequestOptions) => request<T>("PUT", path, body ?? {}, opts),
  patch: <T>(path: string, body?: unknown, opts?: RequestOptions) => request<T>("PATCH", path, body ?? {}, opts),
  del: <T>(path: string, opts?: RequestOptions) => request<T>("DELETE", path, undefined, opts),
};
