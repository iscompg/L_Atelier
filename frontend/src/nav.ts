import type { Role } from "./api/types";

/** A page. `roles` lists the restaurant roles that see it; "admin" pages are for platform administrators only. */
export interface NavItem { id: string; label: string; roles: Role[] | "any" | "admin"; group: string }
const ALL: Role[] = ["owner", "manager", "kitchen_staff", "service_staff"];
const LEAD: Role[] = ["owner", "manager"];
const KITCHEN: Role[] = ["owner", "manager", "kitchen_staff"];

/**
 * Which pages each role sees, grouped into the menu's six sections. The API enforces the same rules on every request; this only hides what
 * would be refused. Labels are the everyday names; route ids and API paths keep their technical names (see docs/navigation.md).
 */
export const NAV: NavItem[] = [
  { id: "overview", label: "Overview", roles: LEAD, group: "Overview" },
  { id: "operations", label: "Alerts & Approvals", roles: LEAD, group: "Overview" },
  { id: "assistant", label: "Ask L'Atelier", roles: LEAD, group: "Business Assistant" },
  { id: "orders", label: "Orders", roles: ALL, group: "Daily Operations" },
  { id: "kitchen", label: "Kitchen", roles: KITCHEN, group: "Daily Operations" },
  { id: "inventory", label: "Inventory", roles: KITCHEN, group: "Daily Operations" },
  { id: "menu", label: "Menu", roles: LEAD, group: "Daily Operations" },
  { id: "staff", label: "Team", roles: LEAD, group: "Daily Operations" },
  { id: "agents", label: "Smart Planning", roles: LEAD, group: "Smart Planning" },
  { id: "what-if", label: "Try a Scenario", roles: LEAD, group: "Smart Planning" },
  { id: "twin", label: "Restaurant Simulator", roles: LEAD, group: "Smart Planning" },
  { id: "scheduling", label: "Kitchen Order Planning", roles: LEAD, group: "Smart Planning" },
  { id: "sales", label: "Sales", roles: LEAD, group: "Business Insights" },
  { id: "forecasting", label: "Expected Sales", roles: LEAD, group: "Business Insights" },
  { id: "setup", label: "Restaurant Data", roles: LEAD, group: "Settings" },
  { id: "knowledge", label: "Restaurant Documents", roles: "any", group: "Settings" },
  { id: "memory", label: "Saved Preferences", roles: "any", group: "Settings" },
  { id: "account", label: "Account & Access", roles: "any", group: "Settings" },
  { id: "new-restaurant", label: "Request a Restaurant", roles: ["owner"], group: "Settings" },
  { id: "platform", label: "Platform Administration", roles: "admin", group: "Settings" },
];

/** Pages for a restaurant role (null: no restaurant chosen). Platform administrators also see the administration console. */
export function allowed(role: Role | null, admin = false): NavItem[] {
  return NAV.filter((item) => {
    if (item.roles === "admin") return admin;
    if (!role) return item.id === "account" || (item.id === "new-restaurant" && !admin);
    return item.roles === "any" || item.roles.includes(role);
  });
}
export const home = (role: Role | null, admin = false) =>
  !role ? (admin ? "platform" : "new-restaurant") : role === "owner" || role === "manager" ? "overview" : role === "kitchen_staff" ? "kitchen" : "orders";
