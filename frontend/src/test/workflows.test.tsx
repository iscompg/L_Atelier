import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { exampleRows, guess, inRupees, prepare, templateHeaders, DATASETS } from "../lib/datasets";
import { clearMemo } from "../lib/memo";
import { toCsv } from "../lib/share";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
/** A signed-in person with a role; `routes` answers everything else, and an unknown path is a 404 the page must survive. */
function server(role: string, routes: Record<string, unknown | ((init: RequestInit) => unknown)>) {
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return json(200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role }] });
    const key = `${init?.method ?? "GET"} ${url.replace(/^\/api/, "").split("?")[0]}`, found = routes[key];
    return found === undefined ? json(404, { detail: "Not found" }) : json(200, typeof found === "function" ? (found as (i: RequestInit) => unknown)(init) : found);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const sent = (fetch: ReturnType<typeof server>, method: string, path: string) => fetch.mock.calls.filter(([u, i]) => u === "/api" + path && i?.method === method).map(([, i]) => JSON.parse(String(i.body)));
const ago = (min: number) => new Date(Date.now() - min * 60_000).toISOString();

afterEach(() => { clearMemo(); vi.unstubAllGlobals(); window.location.hash = ""; });

describe("restaurant files", () => {
  it("reads rupees, dates and yes or no, and says what it read differently", () => {
    const menu = prepare("menu", { price_paise: "Price in rupees", name: "Dish" }, { headers: ["Dish", "Price in rupees"], rows: [["Thali", "₹1,240.50"], ["Chai", "20"]] }, true);
    expect(menu.rows).toEqual([["Thali", "124050"], ["Chai", "2000"]]);
    expect(menu.notes[0]).toContain("₹1,240.5");
    const sales = prepare("sales_history", { sale_date: "d" }, { headers: ["d"], rows: [["05/11/2026"], ["2026-11-06"], ["31/13/2026"]] }, true);
    expect(sales.rows).toEqual([["2026-11-05"], ["2026-11-06"], ["31/13/2026"]]);
    expect(sales.notes).toEqual(["Date: “05/11/2026” is read as 05 November 2026."]);
    expect(prepare("order_log", { placed_at: "p" }, { headers: ["p"], rows: [["30/11/2026 19:05"], [""]] }, true).rows).toEqual([["2026-11-30T19:05:00+05:30"], [""]]);
    expect(prepare("staff", { available: "a" }, { headers: ["a"], rows: [["Yes"], ["no"], ["maybe"]] }, true).rows).toEqual([["1"], ["0"], ["maybe"]]);
  });
  it("leaves paise alone, and takes only a column that says paise as paise", () => {
    expect(inRupees("price_paise")).toBe(false);
    expect(inRupees("Price")).toBe(true);
    expect(prepare("menu", { price_paise: "price_paise" }, { headers: ["price_paise"], rows: [["24000"]] }, false)).toEqual({ rows: [["24000"]], notes: [] });
  });
  it("gives every template columns the importer recognises again, and a filled example of the same width", () => {
    for (const [name, d] of Object.entries(DATASETS)) {
      const fields = Object.keys(d.columns), heads = templateHeaders(name, fields);
      expect(fields.map((f) => guess(name, f, heads)), name).toEqual(heads);
      expect(exampleRows(name).length, name).toBeGreaterThan(0);
      for (const row of exampleRows(name)) expect(row.length, name).toBe(heads.length);
    }
  });
  it("never writes a cell a spreadsheet would run", () => {
    expect(toCsv([["=1+1", "@x", "-5", 'a "b", c']])).toBe("'=1+1,'@x,-5,\"a \"\"b\"\", c\"\r\n");
  });
  it("shows each problem next to what the row contains", async () => {
    window.location.hash = "/setup";
    server("owner", {
      "GET /setup/readiness": { ready: false, missing: ["Kitchen stations"], items: [{ key: "stations", label: "Kitchen stations", required: true, count: 0, ready: false, hint: "" }] },
      "GET /setup/configuration": { restaurant: { id: 3, name: "Cafe B", location: null, cuisine: null }, datasets: { stations: ["id", "name", "capacity"] }, history: [], counts: {} },
      "POST /setup/file": { headers: ["id", "name", "capacity"], rows: [["1", "Grill", "two"]] },
      "POST /setup/imports/stations/preview": { status: "rejected", processed: 1, accepted: 0, rejected: 1, error_count: 1, errors: [{ row: 2, message: "capacity: enter an integer." }], preview: [] },
    });
    render(<App />);
    fireEvent.click(await screen.findByText("Add data"));
    fireEvent.change(await screen.findByLabelText("Data for Cafe B"), { target: { value: "stations" } });
    fireEvent.change(await screen.findByLabelText("Your file"), { target: { files: [new File(["id,name,capacity\n1,Grill,two\n"], "s.csv")] } });
    fireEvent.click(await screen.findByText("Check the file"));
    expect(await screen.findByText("Row 2")).toBeTruthy();
    expect(screen.getByText("Orders it can cook at once: write a whole number.")).toBeTruthy();
    expect(screen.getAllByText("Grill").length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Download these rows with the problem" })).toBeTruthy();
  });
});

describe("service pages", () => {
  const items = (menu_id: number, name: string) => [{ menu_id, name, quantity: 2, price_paise: 10000 }];
  const order = (id: number, status: string, min: number, dish: [number, string], changed: number | null = null) =>
    ({ id, status, created_at: ago(min), table_number: null, total_paise: 20000, items: items(...dish), changed_at: changed === null ? null : ago(changed) });
  const kitchen = {
    "GET /orders": [order(1, "pending", 30, [1, "Tikka"]), order(2, "pending", 20, [2, "Dal"]), order(3, "pending", 10, [1, "Tikka"])],
    "GET /analytics/operations/bottlenecks": [{ order_id: 1, reason: "insufficient_stock", resource: "Paneer" }],
    "GET /analytics/operations/kitchen": [{ id: 1, name: "Grill", capacity: 2, occupied: 0, remaining: 2 }, { id: 2, name: "Range", capacity: 2, occupied: 0, remaining: 2 }],
    "GET /operations/recipes": { source: null, records: [{ menu_id: 1, station_id: 1 }, { menu_id: 2, station_id: 2 }] },
  };
  it("shows one station's tickets, and hints at the oldest order nothing holds back", async () => {
    window.location.hash = "/kitchen";
    server("kitchen_staff", kitchen);
    render(<App />);
    expect((await screen.findByText("Start next")).closest("strong")!.textContent).toContain("Order 2");
    const stations = await screen.findByRole("group", { name: "Show one station" });
    fireEvent.click(within(stations).getByRole("button", { name: /^Grill/ }));
    await waitFor(() => expect(screen.queryByText(/^Order 2/)).toBeNull());
    expect(screen.getByText("Start next").closest("strong")!.textContent).toContain("Order 3");
  });
  it("never hints at an order left open since an earlier day", async () => {
    window.location.hash = "/kitchen";
    server("kitchen_staff", { ...kitchen, "GET /orders": [order(1, "pending", 3000, [1, "Tikka"]), order(3, "pending", 10, [1, "Tikka"])], "GET /analytics/operations/bottlenecks": [] });
    render(<App />);
    expect((await screen.findByText("Start next")).closest("strong")!.textContent).toContain("Order 3");
  });
  it("tells waiting staff which orders the kitchen has just finished", async () => {
    window.location.hash = "/orders";
    server("service_staff", { "GET /orders": [order(8, "completed", 40, [1, "Tikka"], 5), order(9, "completed", 90, [2, "Dal"], 50), order(7, "completed", 40, [2, "Dal"])], "GET /menu": [] });
    render(<App />);
    const list = await screen.findByRole("list", { name: /finished in the last 30 minutes/ });
    expect(within(list).getAllByRole("listitem").map((l) => l.textContent)).toEqual([expect.stringContaining("Order 8")]);
  });
  it("marks a team member away without a file", async () => {
    window.location.hash = "/staff";
    const fetch = server("manager", { "GET /staff": [{ id: 4, name: "Ravi", role: "chef", available: true }], "GET /operations/shifts": { source: null, records: [] },
      "GET /monitor": { config: { staffing: { chef: 2 } }, alerts: [], proposals: [] }, "PATCH /staff/4": { id: 4, available: false } });
    render(<App />);
    expect(await screen.findByText("1 short of your minimum of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mark Ravi as not available" }));
    await waitFor(() => expect(sent(fetch, "PATCH", "/staff/4")).toEqual([{ available: false }]));
  });
});

describe("planning and the simulator", () => {
  it("groups a plan by urgency, says who does it, and lets steps be ticked off", async () => {
    window.location.hash = "/agents";
    const step = (action: string, priority: string, who: string) => ({ action, why: "Because.", benefit: null, approval: "A person does this.", page: null, priority, who });
    server("owner", { "GET /agents/goals": [{ key: "tonight", title: "Prepare for tonight", question: "Are we ready?" }],
      "POST /agents/goals": { status: "planned", goal: "tonight", title: "Tonight", reply: "Two things.", situation: [], concerns: [], steps: [step("Order paneer", "later", "Manager"), step("Free the grill", "now", "Kitchen")],
        unknown: [], evidence: [], limitations: [], departments: [], agent_trace: [], orders: false, choices: [] } });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: /Prepare for tonight/ }));
    const now = await screen.findByRole("region", { name: "Do now" });
    expect(now.textContent).toContain("Free the grill");
    expect(within(now).getByText("Kitchen")).toBeTruthy();
    expect(screen.getByRole("region", { name: "When there is time" }).textContent).toContain("Order paneer");
    expect(screen.queryByRole("region", { name: "Today" })).toBeNull();
    fireEvent.click(screen.getByRole("checkbox", { name: "Done: Free the grill" }));
    expect(screen.getByText("1 of 2 done")).toBeTruthy();
  });
  it("finds the order rate where the kitchen falls behind, and takes it into the full simulation", async () => {
    window.location.hash = "/twin";
    const load = (rate: number, copes: boolean) => ({ rate, orders: rate * 2, completed: copes ? rate * 2 : rate, mean_wait: copes ? 3 : 25, copes });
    const fetch = server("owner", {
      "GET /simulation/snapshot": { fingerprint: "f", read_at: ago(1), dishes: [{ id: 1 }], stations: [{ station: "Grill", capacity: 2 }], stock: [], staffing: [], pending: {}, preparing: {} },
      "POST /simulation/capacity": { minutes: 120, policy: "fifo", runs: 5, snapshot_fingerprint: "f", loads: [load(5, true), load(10, true), load(20, false)], keeps_up_to: 10, falls_behind_at: 20, held_by: ["space at Grill"], assumed_team: [], assumptions: [] } });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Find our limit" }));
    expect(await screen.findByText(/keeps up at 10 orders an hour and falls behind at 20/)).toBeTruthy();
    expect(sent(fetch, "POST", "/simulation/capacity")).toEqual([{ minutes: 120, policy: "fifo", full_team: false }]);
    fireEvent.click(screen.getByRole("button", { name: "Look closer at 20 orders an hour" }));
    expect((screen.getByLabelText(/New orders an hour/) as HTMLInputElement).value).toBe("20");
  });
});
