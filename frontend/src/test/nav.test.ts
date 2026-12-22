import { describe, expect, it } from "vitest";
import { allowed, home } from "../nav";

const ids = (role: Parameters<typeof allowed>[0]) => allowed(role).map((i) => i.id);

describe("role navigation", () => {
  it("gives owners and managers every page", () => {
    expect(ids("owner")).toContain("operations");
    expect(ids("manager")).toEqual(ids("owner"));
  });
  it("gives kitchen staff the kitchen pages only", () => {
    expect(ids("kitchen_staff")).toEqual(["orders", "kitchen", "inventory", "knowledge", "memory", "account", "new-restaurant"]);
    expect(home("kitchen_staff")).toBe("kitchen");
  });
  it("gives service staff orders only", () => {
    expect(ids("service_staff")).toEqual(["orders", "knowledge", "memory", "account", "new-restaurant"]);
    expect(home("service_staff")).toBe("orders");
  });
  it("offers only account and a new restaurant without a membership", () => {
    expect(ids(null)).toEqual(["account", "new-restaurant"]);
    expect(home(null)).toBe("new-restaurant");
  });
});
