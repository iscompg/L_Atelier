import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { columnName, explain, guess } from "../lib/datasets";
import { clearMemo } from "../lib/memo";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const snapshot = {
  mode: "current", taken_at: "2026-12-22T10:00:00Z", source: "observed", fingerprint: "f".repeat(64), queue: {}, orders: [], limitations: [], evidence: [], monitoring_enabled: true,
  dishes: [{ menu_id: 1, name: "Paneer Tikka" }],
  stations: [{ station: "Grill", slots: 2, in_progress: 0, free: 2 }], stock: [{ ingredient: "Paneer", unit: "kg", quantity: "2", reorder_level: "4" }], staffing: [{ role: "waiter", available: 1, minimum: 2 }],
};
/** Signs in as an owner, serves the given answers and collects what is sent to the API. */
function serve(routes: Record<string, unknown>) {
  const sent: { url: string; body: any }[] = []; // eslint-disable-line @typescript-eslint/no-explicit-any
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.body) sent.push({ url, body: JSON.parse(String(init.body)) });
    if (url === "/api/auth/me") return json(200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role: "owner" }] });
    const found = Object.keys(routes).find((r) => url.startsWith("/api" + r));
    return found ? json(200, routes[found]) : json(503, { detail: "Not available in this test." });
  }));
  return sent;
}
afterEach(() => { clearMemo(); vi.unstubAllGlobals(); window.location.hash = ""; });

describe("Try a Scenario", () => {
  it("sends no new orders as zero, not as the scenario's own rate", async () => {
    window.location.hash = "/what-if?try=fewer";
    const sent = serve({ "/simulation/snapshot": snapshot });
    render(<App />);
    const pick = await screen.findByLabelText(/How many fewer/);
    fireEvent.change(pick, { target: { value: "0" } });
    fireEvent.submit(pick.closest("form")!);
    await waitFor(() => expect(sent.some((s) => s.url.endsWith("/what-if/analyse"))).toBe(true));
    const { question } = sent.find((s) => s.url.endsWith("/what-if/analyse"))!.body;
    expect(question.scenario.arrivals_per_hour).toBe(0);
    expect(question.preset).toBe("low_demand");
    expect(question.minimum_staff).toBe(true);  // a question about customers is not answered by a missing waiter
  });
});

describe("minimum team", () => {
  it("is set with one number per role, and an empty role is left out", async () => {
    window.location.hash = "/operations";
    const sent = serve({ "/monitor": { config: { enabled: false, interval_seconds: 300, cooldown_seconds: 900, expiry_minutes: 60, kitchen_percent: 100, staffing: { chef: 2 }, include_context: false }, alerts: [], proposals: [], audit: [], runs: [] },
      "/staff": [{ id: 1, name: "A", role: "chef", available: 1 }, { id: 2, name: "B", role: "waiter", available: 1 }] });
    render(<App />);
    await screen.findByLabelText("Waiter");  // the team has loaded
    fireEvent.change(screen.getByLabelText("Chef"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(sent.some((s) => s.url.endsWith("/monitor/config"))).toBe(true));
    expect(await screen.findByText("Settings saved.")).toBeTruthy();
    expect(sent.find((s) => s.url.endsWith("/monitor/config"))!.body).toEqual(
      { enabled: false, interval_seconds: 300, cooldown_seconds: 900, expiry_minutes: 60, kitchen_percent: 100, staffing: { chef: 3 }, include_context: false });
  });
});

describe("restaurant data files", () => {
  it("matches columns by technical or everyday name, and never guesses anything else", () => {
    expect(guess("menu", "name", ["Dish Name", "Cost"])).toBe("Dish Name");
    expect(guess("menu", "prep_minutes", ["PREP MINUTES"])).toBe("PREP MINUTES");
    expect(guess("menu", "price_paise", ["Price"])).toBe("");  // rupees or paise? the person must say
  });
  it("puts a column's everyday name in front of a problem with it", () => {
    expect(explain("menu", "prep_minutes: must be above 0")).toBe("Preparation time in minutes: must be above 0");
    expect(explain("menu", "Row is empty")).toBe("Row is empty");
    expect(columnName("menu", "unknown_field")).toBe("unknown field");
  });
});
