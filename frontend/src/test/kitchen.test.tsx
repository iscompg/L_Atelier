import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const me = { id: 7, username: "ravi", restaurant_id: 3, memberships: [{ id: 3, name: "Test Kitchen", role: "kitchen_staff" }] };
const orders = [
  { id: 12, created_at: "2026-12-22T10:00:00Z", status: "pending", total_paise: 48000, items: [{ menu_id: 1, name: "Paneer Tikka", quantity: 2 }, { menu_id: 4, name: null, quantity: 1 }] },
  { id: 11, created_at: "2026-12-22T09:00:00Z", status: "completed", total_paise: 9000, items: [{ menu_id: 2, name: "Dal Makhani", quantity: 1 }] },
];

afterEach(() => {
  vi.unstubAllGlobals();
  window.location.hash = "";
});

describe("kitchen tickets", () => {
  it("lists each open ticket's dishes and quantities from the order response", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url === "/api/auth/me") return json(200, me);
      if (url === "/api/orders") return json(200, orders);
      if (url.startsWith("/api/analytics/operations/")) return json(200, []);
      return json(404, { detail: "Not found" });
    }));
    window.location.hash = "/kitchen";
    render(<App />);
    const lines = await screen.findByRole("list", { name: "Dishes in order 12" });
    const items = within(lines).getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toEqual(["2 × Paneer Tikka", "1 × Dish 4"]);
    expect(screen.queryByRole("list", { name: "Dishes in order 11" })).toBeNull();
  });
});
