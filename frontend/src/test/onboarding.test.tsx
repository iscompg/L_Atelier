import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearMemo } from "../lib/memo";

type Route = (url: string, init: RequestInit) => [number, unknown];
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
function server(route: Route) {
  const fetch = vi.fn(async (url: string, init: RequestInit) => json(...route(url, init)));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  clearMemo();  // conversations are kept while signed in
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("platform administration and onboarding", () => {
  it("gives a platform administrator the console and no restaurant pages", async () => {
    server((url) => {
      if (url === "/api/auth/me") return [200, { id: 1, username: "admin", restaurant_id: null, memberships: [], platform_admin: true }];
      if (url === "/api/platform/restaurants") return [200, [{ id: 4, name: "Cafe B", location: "Pune", cuisine: "Cafe", owners: [], members: 0, open_invitations: 1 }]];
      if (url === "/api/platform/requests") return [200, []];
      return [404, { detail: "Not found" }];
    });
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Platform Administration" })).toBeTruthy();
    expect(await screen.findByText("Cafe B")).toBeTruthy();
    const links = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").map((a) => a.textContent);
    expect(links).toEqual(["Account & Access", "Platform Administration"]);
    expect(screen.getByText("Platform administrator")).toBeTruthy();
  });

  it("activates an invited owner from the link, with a password they choose", async () => {
    window.location.hash = "/activate?token=abc123";
    const fetch = server((url) => {
      if (url === "/api/auth/invitations/inspect") return [200, { restaurant: "Cafe B", role: "owner", username: "priya", expires_at: "2026-12-29T10:00:00Z", existing_account: false }];
      if (url === "/api/auth/invitations/accept") return [200, { username: "priya", restaurant: "Cafe B", role: "owner" }];
      if (url === "/api/auth/browser-login") return [200, { ok: true }];
      return [401, {}];
    });
    render(<App />);
    expect(await screen.findByText("priya")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/^Choose a password/), { target: { value: "a long new password" } });
    fireEvent.change(screen.getByLabelText("Repeat password"), { target: { value: "a long new password" } });
    fireEvent.click(screen.getByRole("button", { name: "Activate and sign in" }));
    expect(await screen.findByText(/You now have access to Cafe B as owner/, {}, { timeout: 5000 })).toBeTruthy();
    const accept = fetch.mock.calls.find(([u]) => u === "/api/auth/invitations/accept")!;
    expect(JSON.parse(String(accept[1].body))).toEqual({ token: "abc123", password: "a long new password" });
  }, 15_000);  // longer than the wait above, so a stuck page is printed instead of a bare timeout

  it("says plainly when an invitation link cannot be used", async () => {
    window.location.hash = "/activate?token=used";
    server((url) => (url === "/api/auth/invitations/inspect" ? [404, { detail: "This invitation is not valid, has expired or has already been used." }] : [401, {}]));
    render(<App />);
    expect(await screen.findByText("This invitation cannot be used")).toBeTruthy();
    expect(screen.queryByLabelText(/^Choose a password/)).toBeNull();
  });

  it("shows what is still missing before the restaurant is ready", async () => {
    window.location.hash = "/setup";
    server((url) => {
      if (url === "/api/auth/me") return [200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role: "owner" }] }];
      if (url === "/api/setup/readiness") return [200, { ready: false, missing: ["Menu", "Recipes"], items: [
        { key: "menu", label: "Menu", required: true, count: 0, ready: false, hint: "Import the dishes you sell." },
        { key: "stations", label: "Kitchen stations", required: true, count: 2, ready: true, hint: "" },
        { key: "sales_history", label: "Sales history", required: false, count: 0, ready: false, hint: "Optional." },
      ] }];
      if (url === "/api/setup/configuration") return [200, { restaurant: { id: 3, name: "Cafe B", location: "Pune", cuisine: "Cafe", operating_hours: "9-5" }, datasets: {} }];
      return [404, { detail: "Not found" }];
    });
    render(<App />);
    expect(await screen.findByText("Getting your restaurant ready")).toBeTruthy();
    expect(screen.getByText("1 of 2 needed parts done")).toBeTruthy();
    expect(screen.getByText("Menu", { selector: "p strong" })).toBeTruthy();  // the next step is named
    expect(screen.getByText("Import the dishes you sell.")).toBeTruthy();
    expect(await screen.findByDisplayValue("Pune")).toBeTruthy();
  });
});

describe("answers", () => {
  it("put the summary and suggested actions first and keep agents and steps in a closed advanced section", async () => {
    window.location.hash = "/assistant";
    server((url) => {
      if (url === "/api/auth/me") return [200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role: "manager" }] }];
      if (url === "/api/ai/health") return [200, { status: "ok", model: "m" }];
      if (url === "/api/agents/assistant") return [200, {
        reply: "Paneer is below its reorder level.", completion: "partial", understood_by: "rules", model_calls: 0, elapsed_ms: 1200, context: null, suggestions: [],
        facts: [{ kind: "forecast_units", subject: "Paneer", values: { units: 4 }, evidence: 0 }], recommendations: [{ action: "Reorder paneer.", evidence_index: 0 }],
        parts: [{ text: "stock", topic: "inventory", when: null, status: "partial", missing: ["supplier lead time"] }],
        participants: [{ agent: "inventory", status: "complete", tasks: ["stock"], tools: ["stock_report"], evidence: [0], elapsed_ms: 30 }],
        evidence: [{ source: "inventory", detail: "Paneer 1 kg, reorder at 2 kg", citation: null }], approved_context: [], conflicts: [], revisions: [], checks: [], limitations: [],
        agent_trace: [{ node: "inventory", outcome: "complete", tool: "stock_report", elapsed_ms: 30 }],
      }];
      return [404, { detail: "Not found" }];
    });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Which ingredients should we reorder?" }));
    const reply = (await screen.findByText("Paneer is below its reorder level.")).closest(".turn") as HTMLElement;
    const order = [...reply.querySelectorAll("p, h3, summary")].map((e) => e.textContent ?? "");
    const at = (t: string) => order.findIndex((x) => x.includes(t));
    expect(at("Paneer is below")).toBeLessThan(at("What you could do"));
    const sure = within(reply).getByLabelText("How sure this is");
    const after = (a: Element, b: Element) => Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(after(within(reply).getByText("What you could do"), sure)).toBe(true);
    expect(after(sure, within(reply).getByText(/Sources and evidence/))).toBe(true);
    expect(at("Sources and evidence")).toBeLessThan(at("How we found your answer"));
    expect(within(reply).getByText("Not in the records: supplier lead time")).toBeTruthy();
    const advanced = reply.querySelector("details.advanced") as HTMLDetailsElement;
    expect(advanced.open).toBe(false);
    expect(within(advanced).getByText(/Inventory · Done/)).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: "Ask L'Atelier" })).toBeTruthy());
  });
});

describe("answer length", () => {
  it("sends the chosen length and shows the fuller answer on View details", async () => {
    window.location.hash = "/assistant";
    const sent: unknown[] = [];
    server((url, init) => {
      if (url === "/api/auth/me") return [200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role: "manager" }] }];
      if (url === "/api/ai/health") return [200, { status: "ok", model: "m" }];
      if (url === "/api/agents/assistant") {
        sent.push(JSON.parse(String(init?.body)));
        return [200, {
          reply: "Expect about 23 units tomorrow.", details: "Expect about 23 units tomorrow. In past tests this forecast was off by 11 units.", detail: "brief",
          completion: "complete", understood_by: "rules", model_calls: 0, elapsed_ms: 10, context: null, suggestions: [], facts: [], recommendations: [], parts: [],
          participants: [], evidence: [], approved_context: [], conflicts: [], revisions: [], checks: [], limitations: [], agent_trace: [],
        }];
      }
      return [404, { detail: "Not found" }];
    });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Answer length"), { target: { value: "brief" } });
    fireEvent.click(await screen.findByRole("button", { name: "How busy is the kitchen?" }));
    await screen.findByText("Expect about 23 units tomorrow.");
    expect((sent[0] as { detail: string }).detail).toBe("brief");
    expect(screen.queryByText(/off by 11 units/)).toBeNull();
    expect(screen.queryByText("Complete")).toBeNull();  // no badge on a complete answer
    fireEvent.click(screen.getByRole("button", { name: "View details" }));
    expect(await screen.findByText(/off by 11 units/)).toBeTruthy();
  });
});
