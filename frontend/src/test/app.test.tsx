import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

type Route = (url: string, init: RequestInit) => [number, unknown];
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
function server(route: Route) {
  const fetch = vi.fn(async (url: string, init: RequestInit) => json(...route(url, init)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const me = (role: string) => ({ id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Test Kitchen", role }] });

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("sign-in and session", () => {
  it("signs in through the cookie endpoint and shows only the pages the role allows", async () => {
    let signedIn = false;
    const fetch = server((url) => {
      if (url === "/api/auth/me") return signedIn ? [200, me("service_staff")] : [401, { detail: "Sign in required." }];
      if (url === "/api/auth/options") return [200, { registration: false }];
      if (url === "/api/auth/browser-login") { signedIn = true; return [200, { ok: true }]; }
      if (url === "/api/orders") return [200, []];
      if (url === "/api/menu") return [200, []];
      return [404, { detail: "Not found" }];
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "asha" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct horse" } });
    expect(screen.queryByText(/Create an account/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Orders" })).toBeTruthy();
    const login = fetch.mock.calls.find(([u]) => u === "/api/auth/browser-login")!;
    expect((login[1].headers as Record<string, string>)["X-Latelier-CSRF"]).toBe("1");
    const links = screen.getAllByRole("link").map((a) => a.textContent);
    expect(links).toContain("Orders");
    expect(links).not.toContain("Inventory");
    expect(links).not.toContain("Alerts & Approvals");
    expect(document.cookie).toBe("");
  });

  it("shows a wrong password without leaving the sign-in screen", async () => {
    server((url) => (url === "/api/auth/me" ? [401, {}] : url === "/api/auth/options" ? [200, { registration: true }] : [401, { detail: "Invalid credentials." }]));
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "asha" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Invalid credentials.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Create an account/ })).toBeTruthy();
  });

  it("returns to sign-in when the session ends during use", async () => {
    let alive = true;
    server((url) => {
      if (url === "/api/auth/me") return alive ? [200, me("kitchen_staff")] : [401, {}];
      if (url === "/api/auth/options") return [200, { registration: false }];
      if (url.startsWith("/api/orders")) return alive ? [200, []] : [401, {}];
      return alive ? [200, []] : [401, {}];
    });
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Kitchen" })).toBeTruthy();
    alive = false;
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Your session has ended. Sign in again.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
  });

  it("refuses a page the role does not have, even by address", async () => {
    window.location.hash = "/operations";
    server((url) => (url === "/api/auth/me" ? [200, me("service_staff")] : [200, []]));
    render(<App />);
    expect(await screen.findByText(/not available for your role/)).toBeTruthy();
    expect(screen.getByRole("heading", { level: 1, name: "Orders" })).toBeTruthy();
  });

  it("says when the service cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    render(<App />);
    await waitFor(() => expect(screen.getByText("The service cannot be reached")).toBeTruthy());
  });
});
