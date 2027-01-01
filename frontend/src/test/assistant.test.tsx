import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { clearMemo } from "../lib/memo";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const answer = (reply: string) => ({
  reply, details: null, detail: "standard", completion: "complete", understood_by: "rules", model_calls: 0, elapsed_ms: 10, context: null, suggestions: [], facts: [],
  recommendations: [], parts: [], participants: [], evidence: [], approved_context: [], conflicts: [], revisions: [], checks: [], limitations: [], agent_trace: [],
});

/** A backend whose assistant answers are decided per call: a reply, an error status, or "hang" until the request is aborted. */
function backend(asks: (string | number)[], questions: string[] | null = ["How much paneer should we order?"]) {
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
      return Promise.resolve(typeof next === "number" ? json(next, { detail: "Restaurant analytics unavailable." }) : json(200, answer(String(next))));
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
});
