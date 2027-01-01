import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearMemo } from "../lib/memo";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const answer = (reply: string) => ({
  reply, details: null, detail: "standard", completion: "complete", understood_by: "rules", model_calls: 0, elapsed_ms: 10, context: null, suggestions: [], facts: [],
  recommendations: [], parts: [], participants: [], evidence: [], approved_context: [], conflicts: [], revisions: [], checks: [], limitations: [], agent_trace: [], layout: null, notes: [], spoken: null, language: "en",
});

/** A backend whose assistant answers are decided per call: a reply, an error status, or "hang" until the request is aborted. */
function backend(asks: (string | number | object)[], questions: string[] | null = ["How much paneer should we order?"]) {
  const sent: string[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    if (url === "/api/auth/me") return Promise.resolve(json(200, { id: 7, username: "asha", restaurant_id: 3, memberships: [{ id: 3, name: "Cafe B", role: "manager" }] }));
    if (url === "/api/ai/health") return Promise.resolve(json(200, { status: "ok", model: "m" }));
    if (url === "/api/agents/assistant/suggestions") return Promise.resolve(questions ? json(200, { questions }) : json(503, { detail: "Restaurant analytics unavailable." }));
    if (url === "/api/agents/assistant") {
      sent.push(JSON.parse(String(init.body)).message);
      const next = asks.shift();
      if (next === "hang")
        return new Promise<Response>((_, reject) => init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError"))));
      return Promise.resolve(typeof next === "number" ? json(next, { detail: "Restaurant analytics unavailable." }) : json(200, typeof next === "object" ? { ...answer("The written answer."), ...next } : answer(String(next))));
    }
    return Promise.resolve(json(404, { detail: "Not found" }));
  }));
  return sent;
}

afterEach(() => {
  clearMemo();  // conversations are kept while signed in
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("Ask L'Atelier", () => {
  it("offers questions drawn from the restaurant's own records", async () => {
    window.location.hash = "/assistant";
    backend(["You need 2 kg of paneer."]);
    render(<App />);
    expect((await screen.findByRole("button", { name: "Suggested" })).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(await screen.findByRole("button", { name: "How much paneer should we order?" }));
    expect(await screen.findByText("You need 2 kg of paneer.")).toBeTruthy();
  });

  it("falls back to general questions when suggestions cannot be read", async () => {
    window.location.hash = "/assistant";
    backend([], null);
    render(<App />);
    expect(await screen.findByRole("button", { name: "Which ingredients should we reorder?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Kitchen", pressed: false }));
    expect(screen.getByRole("button", { name: "Are any orders blocked?" })).toBeTruthy();
  });

  it("stops waiting on request, then asks the same question again on Try again", async () => {
    window.location.hash = "/assistant";
    const sent = backend(["hang", "Paneer is low."]);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "How much paneer should we order?" }));
    expect(await screen.findByRole("status")).toBeTruthy();  // the loading indicator
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(await screen.findByText(/You stopped this answer\. Nothing was changed\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Paneer is low.")).toBeTruthy();
    expect(sent).toEqual(["How much paneer should we order?", "How much paneer should we order?"]);
    expect(screen.queryByText(/You stopped this answer/)).toBeNull();  // the failed turn is replaced, not kept
  });

  it("offers Try again for a temporary failure but not for a refused request", async () => {
    window.location.hash = "/assistant";
    backend([503, 403]);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "How much paneer should we order?" }));
    expect(await screen.findByText(/Restaurant analytics unavailable/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(/Restaurant analytics unavailable/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  const ask = async (next: object) => {
    window.location.hash = "/assistant";
    backend([next]);
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "How much paneer should we order?" }));
    const head = await screen.findByText("How we found your answer (advanced)");
    return head.closest(".turn") as HTMLElement;
  };
  const layout = { lead: "", tiles: [], issues_title: "", issues: [], tables: [], comparison_title: "", names: [], comparison: [], points_title: "", points: [], actions_title: "", actions: [] };
  const part = (topic: string, when: string | null) => ({ text: "q", topic, agents: [], when, status: "complete", missing: [] });
  const order = { action: "Order 2.8 kg of Paneer to reach its reorder level.", evidence_index: 0 };

  it("shows a stock answer as a compact table, once, with the written answer and sources folded", async () => {
    const turn = await ask({ parts: [part("reorder", "today")], recommendations: [order], evidence: [{ source: "Restaurant operations", detail: "Paneer has 1.8 kg.", citation: null }],
      layout: { ...layout, lead: "Order Paneer first.", tables: [{ title: "What to order", columns: ["Ingredient", "Order", "Earliest arrival"], rows: [["Paneer", "2.8 kg", "Tomorrow"]], note: "" }] } });
    expect(turn.querySelector("table td[data-label='Earliest arrival']")?.textContent).toBe("Tomorrow");
    expect(screen.queryByText("What you could do")).toBeNull();
    for (const name of ["Full written answer", "Where this comes from (1)"]) expect((screen.getByText(name).closest("details") as HTMLDetailsElement).open).toBe(false);
  });

  it("compares a simulation with no change in numbers as well as bars", async () => {
    const turn = await ask({ parts: [part("what_if", null)], layout: { ...layout, lead: "The kitchen would not keep up.", comparison_title: "Compared with no change", names: ["An ordinary period", "With this change"],
      comparison: [{ label: "Average wait before cooking", before: 18, after: 39, minutes: true }], points_title: "What it means for you", points: ["Waiting time goes up."] } });
    expect(turn.querySelector(".versus")?.textContent).toMatch(/Average wait before cooking18 min39 min/);
    expect(screen.getByText("What it means for you")).toBeTruthy();
  });

  it.each([["today", "Plan tonight's service"], ["tomorrow", "Plan tomorrow's preparation"], ["the weekend", "Plan the weekend"], ["12 March 2027", null]])("offers the plan for the day asked about: %s", async (when, label) => {
    await ask({ parts: [part("prepare", when)] });
    expect(screen.queryAllByRole("link").map((a) => a.textContent).filter((x) => x?.startsWith("Plan "))).toEqual(label ? [label] : []);
  });

  it("keeps a suggestion only when the answer does not say it already", async () => {
    await ask({ reply: "Paneer: order 2.8 kg.", recommendations: [order, { action: "Order 4 kg of Chicken to reach its reorder level.", evidence_index: 0 }] });
    expect(screen.queryByText(/Order 2\.8 kg of Paneer/)).toBeNull();
    expect(screen.getByText(/Order 4 kg of Chicken/)).toBeTruthy();
  });

  it("answers Hindi in Hindi and folds the English text, but shows it when the Hindi only points to it", async () => {
    await ask({ language: "hi", spoken: "पनीर कम है।", read_as: "q" });
    expect((screen.getByText("The written answer.").closest("details") as HTMLDetailsElement).open).toBe(false);
  });

  it("shows the English text when a Hindi answer is not in the records", async () => {
    await ask({ language: "hi", spoken: "रिकॉर्ड में नहीं मिला।", completion: "missing", read_as: "q" });
    expect(screen.getByText("The written answer.").closest("details")).toBeNull();
  });
});
