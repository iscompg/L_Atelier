import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearMemo } from "../lib/memo";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const reply = {
  reply: "**Order 9**: the Rice cooker is full.", spoken: "Order 9 can't start because the Rice cooker is full.", advice_key: null, details: null, detail: "standard", completion: "complete", understood_by: "rules",
  model_calls: 0, elapsed_ms: 10, context: null, suggestions: [], facts: [], recommendations: [], parts: [], participants: [], evidence: [], approved_context: [], conflicts: [], revisions: [], checks: [],
  limitations: [], agent_trace: [],
};
const menu = [{ id: 1, name: "Paneer Tikka", price_paise: 24000, prep_minutes: 12, active: true }, { id: 2, name: "Dal Tadka", price_paise: 18000, prep_minutes: 10, active: true }];

function backend(role: string, answer: object = reply, advice: unknown = null) {
  const sent: { url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    if (init?.body) sent.push({ url, body: JSON.parse(String(init.body)) });
    if (url === "/api/auth/me") return Promise.resolve(json(200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role }] }));
    if (url === "/api/agents/assistant/suggestions") return Promise.resolve(json(200, { questions: ["What needs my attention?"] }));
    if (url === "/api/agents/assistant/advice") return Promise.resolve(json(200, advice));
    if (url === "/api/agents/assistant") return Promise.resolve(json(200, answer));
    if (url.startsWith("/api/menu")) return Promise.resolve(json(200, menu));
    if (url.startsWith("/api/orders")) return Promise.resolve(json(200, []));
    return Promise.resolve(json(404, { detail: "Not found" }));
  }));
  return sent;
}

afterEach(() => { clearMemo(); vi.unstubAllGlobals(); window.location.hash = ""; });

const openFinder = async () => { await screen.findByRole("button", { name: /^Find a page/ }); fireEvent.keyDown(window, { key: "k", ctrlKey: true }); return screen.findByRole("combobox", { name: "Page or question" }); };

describe("the finder", () => {
  it("opens with Ctrl K and finds a page by an everyday word", async () => {
    window.location.hash = "/assistant";
    backend("owner");
    render(<App />);
    const field = await openFinder();
    fireEvent.change(field, { target: { value: "delivery" } });
    expect(within(screen.getByRole("listbox", { name: "Results" })).getAllByRole("option")[0].textContent).toContain("Inventory");
    fireEvent.keyDown(field, { key: "Enter" });
    await waitFor(() => expect(window.location.hash).toContain("inventory"));
  });

  it("offers a sentence as a question first", async () => {
    window.location.hash = "/assistant";
    backend("owner");
    render(<App />);
    fireEvent.change(await openFinder(), { target: { value: "who is available today" } });
    expect(within(screen.getByRole("listbox", { name: "Results" })).getAllByRole("option")[0].textContent).toContain("Ask:");
  });

  it("lists only pages that the role may open", async () => {
    window.location.hash = "/orders";
    backend("service_staff");
    render(<App />);
    fireEvent.change(await openFinder(), { target: { value: "forecast" } });
    expect(screen.getByRole("listbox", { name: "Results" }).textContent).toBe("No page has that name.");
  });
});

describe("answers", () => {
  it("say the situation first and the recorded points below", async () => {
    window.location.hash = "/assistant";
    backend("owner");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "What needs my attention?" }));
    const said = await screen.findByText(/can't start because/);
    expect(said.compareDocumentPosition(screen.getByText("Order 9")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText("General advice, written by AI")).toBeNull();
  });

  it("mark the model's general advice as such", async () => {
    window.location.hash = "/assistant";
    const sent = backend("owner", { ...reply, reply: "Your records can't answer this one.", spoken: null, advice_key: "k1" }, { status: "given", text: "Greet regulars by name.", reason: null });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "What needs my attention?" }));
    const section = await screen.findByRole("region", { name: "General advice" });
    expect(await within(section).findByText("Greet regulars by name.")).toBeTruthy();
    expect(within(section).getByText("General advice, written by AI")).toBeTruthy();
    expect(sent.filter((s) => s.url.endsWith("/advice"))).toEqual([{ url: "/api/agents/assistant/advice", body: { key: "k1" } }]);
  });

  it("say so when the advice was refused", async () => {
    window.location.hash = "/assistant";
    backend("owner", { ...reply, reply: "Your records can't answer this one.", spoken: null, advice_key: "k1" }, { status: "refused", text: null, reason: "figure" });
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "What needs my attention?" }));
    expect(await screen.findByText(/did not pass our checks/)).toBeTruthy();
  });
});

describe("taking an order", () => {
  it("counts every tap, also two quick ones on different dishes", async () => {
    window.location.hash = "/orders";
    backend("service_staff");
    render(<App />);
    const one = await screen.findByRole("button", { name: "Add Paneer Tikka" }), two = screen.getByRole("button", { name: "Add Dal Tadka" });
    fireEvent.click(one); fireEvent.click(two); fireEvent.click(two);
    expect(screen.getByRole("button", { name: /Place order/ }).textContent).toContain("3 items");
    expect(screen.getByText("₹600.00")).toBeTruthy();
  });
});
