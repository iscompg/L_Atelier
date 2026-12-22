import { describe, expect, it } from "vitest";
import { allowed, home, NAV } from "../nav";

const ids = (role: Parameters<typeof allowed>[0], admin = false) => allowed(role, admin).map((i) => i.id);

describe("role navigation", () => {
  it("gives owners every restaurant page, managers the same less restaurant requests", () => {
    expect(ids("owner")).toContain("operations");
    expect(ids("owner")).toContain("new-restaurant");
    expect(ids("manager")).toEqual(ids("owner").filter((i) => i !== "new-restaurant"));
    expect(ids("owner")).not.toContain("platform");
  });
  it("gives kitchen staff the kitchen pages only", () => {
    expect(ids("kitchen_staff")).toEqual(["orders", "kitchen", "inventory", "knowledge", "memory", "account"]);
    expect(home("kitchen_staff")).toBe("kitchen");
  });
  it("gives service staff orders only", () => {
    expect(ids("service_staff")).toEqual(["orders", "knowledge", "memory", "account"]);
    expect(home("service_staff")).toBe("orders");
  });
  it("offers only account and a restaurant request without a membership", () => {
    expect(ids(null)).toEqual(["account", "new-restaurant"]);
    expect(home(null)).toBe("new-restaurant");
  });
  it("gives a platform administrator the console and no restaurant pages", () => {
    expect(ids(null, true)).toEqual(["account", "platform"]);
    expect(home(null, true)).toBe("platform");
  });
  it("uses the everyday names, grouped into the twelve sections", () => {
    const labels = NAV.map((i) => i.label);
    for (const name of ["Ask L'Atelier", "Smart Planning", "Restaurant Documents", "Saved Preferences", "Restaurant Simulator", "Try a Scenario", "Expected Sales"]) expect(labels).toContain(name);
    for (const old of ["AI Manager", "Digital twin", "Knowledge base", "Agent memory", "What-if analysis", "Demand forecasting"]) expect(labels).not.toContain(old);
    expect([...new Set(NAV.map((i) => i.group))]).toEqual(["Overview", "Orders", "Kitchen", "Inventory", "Menu", "Team", "Reports", "Ask L'Atelier", "Smart Planning", "Data & Documents", "Alerts & Approvals", "Settings"]);
  });
});
