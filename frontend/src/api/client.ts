import type { components } from "./schema";

/** Response and request models generated from the API's OpenAPI description (npm run types). */
export type S = components["schemas"];

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Query = Record<string, string | number | boolean | null | undefined>;
interface Options {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Query;
  timeoutMs?: number;
  /** Lets the caller stop waiting, as the Stop button does. */
  signal?: AbortSignal;
}

const GENERIC: Record<number, string> = {
  400: "The request could not be processed.",
  403: "You do not have permission for this.",
  404: "Not found. It may have been removed.",
  409: "The records changed in the meantime. Refresh and try again.",
  413: "The file or request is too large.",
  422: "Some values are not valid. Check the form.",
  429: "Too many attempts. Wait a few minutes.",
  500: "The server could not complete this. Try again shortly.",
  502: "The service is not responding. Try again shortly.",
  503: "A service is unavailable at the moment. Try again shortly.",
  504: "The request took too long. Try again.",
};

let unauthorized: () => void = () => undefined;
/** Called once when any request finds the session gone, so the shell can return to the sign-in screen. */
export function onUnauthorized(handler: () => void) {
  unauthorized = handler;
}

/**
 * The only way the frontend reaches the backend. Same origin only: the session lives in an HttpOnly cookie that scripts cannot read,
 * and every request that changes something carries the CSRF header the API requires. Nothing is logged to the console.
 */
export async function api<T>(path: string, { method = "GET", body, query, timeoutMs = 30_000, signal }: Options = {}): Promise<T> {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  const url = "/api" + path + (params.size ? "?" + params : "");
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-Latelier-CSRF"] = "1";
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), timeoutMs);
  const stop = () => abort.abort();
  signal?.addEventListener("abort", stop);
  let response: Response;
  try {
    response = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: "same-origin", signal: abort.signal });
  } catch {
    if (signal?.aborted) throw new ApiError(-1, "Stopped.");
    throw new ApiError(0, abort.signal.aborted ? "The request took too long. Try again." : "Cannot reach the server. Check your connection.");
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", stop);
  }
  if (response.ok) return (response.status === 204 ? undefined : await response.json()) as T;
  let detail: unknown;
  try {
    detail = (await response.json()).detail;
  } catch {
    detail = undefined;
  }
  if (response.status === 401 && path !== "/auth/browser-login") {
    unauthorized();
    throw new ApiError(401, "Your session has ended. Sign in again.");
  }
  const text = typeof detail === "string" && detail.length < 300 ? detail : GENERIC[response.status] ?? `The server returned an error (${response.status}).`;
  throw new ApiError(response.status, text);
}

export function message(error: unknown) {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}
