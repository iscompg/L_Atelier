import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, message, onUnauthorized } from "../api/client";

const reply = (status: number, body: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("reads through the same origin with the session cookie and no CSRF header", async () => {
    const fetch = vi.fn().mockResolvedValue(reply(200, [{ id: 1 }]));
    vi.stubGlobal("fetch", fetch);
    expect(await api("/orders", { query: { limit: 5, empty: "", gone: undefined } })).toEqual([{ id: 1 }]);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/api/orders?limit=5");
    expect(init.credentials).toBe("same-origin");
    expect(init.headers["X-Latelier-CSRF"]).toBeUndefined();
    expect(init.headers.Authorization).toBeUndefined();
  });

  it("sends the CSRF header and a JSON body on every change", async () => {
    const fetch = vi.fn().mockResolvedValue(reply(201, { order_id: 4 }));
    vi.stubGlobal("fetch", fetch);
    await api("/orders", { method: "POST", body: { items: [{ menu_id: 1, quantity: 2 }] } });
    const init = fetch.mock.calls[0][1];
    expect(init.headers["X-Latelier-CSRF"]).toBe("1");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ items: [{ menu_id: 1, quantity: 2 }] });
  });

  it("reports an ended session once and returns a plain message", async () => {
    const ended = vi.fn();
    onUnauthorized(ended);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(401, { detail: "Sign in required." })));
    await expect(api("/orders")).rejects.toMatchObject({ status: 401, message: "Your session has ended. Sign in again." });
    expect(ended).toHaveBeenCalledTimes(1);
  });

  it("does not treat a wrong password as an ended session", async () => {
    const ended = vi.fn();
    onUnauthorized(ended);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(401, { detail: "Invalid credentials." })));
    await expect(api("/auth/browser-login", { method: "POST", body: {} })).rejects.toMatchObject({ status: 401, message: "Invalid credentials." });
    expect(ended).not.toHaveBeenCalled();
  });

  it("uses the server's reason when it is short text, otherwise a generic one", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(409, { detail: "Cannot transition from completed to preparing" })));
    await expect(api("/orders/1/status", { method: "PATCH", body: {} })).rejects.toThrow("Cannot transition from completed to preparing");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply(422, { detail: [{ loc: ["body"], msg: "bad" }] })));
    await expect(api("/orders", { method: "POST", body: {} })).rejects.toThrow("Some values are not valid. Check the form.");
  });

  it("explains an unreachable server and a timeout", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api("/menu")).rejects.toThrow("Cannot reach the server");
    vi.stubGlobal("fetch", vi.fn((_: string, init: RequestInit) => new Promise((_r, reject) => init.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))))));
    await expect(api("/menu", { timeoutMs: 5 })).rejects.toThrow("took too long");
  });

  it("never shows internal errors to the user", () => {
    expect(message(new ApiError(503, "A service is unavailable"))).toBe("A service is unavailable");
    expect(message(new Error("TypeError at line 4"))).toBe("Something went wrong. Try again.");
  });
});
