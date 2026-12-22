import type { Role } from "./api/types";

export interface NavItem { id: string; label: string; roles: Role[] | "any"; group: string }
const ALL: Role[] = ["owner", "manager", "kitchen_staff", "service_staff"];
const LEAD: Role[] = ["owner", "manager"];
const KITCHEN: Role[] = ["owner", "manager", "kitchen_staff"];

/**
 * Which pages each role sees. The API enforces the same rules on every request; this only hides what would be refused.
 * Matches the Streamlit dashboard's role navigation.
 */
export const NAV: NavItem[] = [
  { id: "overview", label: "Overview", roles: LEAD, group: "Overview" },
  { id: "orders", label: "Orders", roles: ALL, group: "Operations" },
  { id: "kitchen", label: "Kitchen", roles: KITCHEN, group: "Operations" },
  { id: "inventory", label: "Inventory", roles: KITCHEN, group: "Operations" },
  { id: "menu", label: "Menu & recipes", roles: LEAD, group: "Operations" },
  { id: "staff", label: "Staff", roles: LEAD, group: "Operations" },
  { id: "sales", label: "Sales", roles: LEAD, group: "Intelligence and analytics" },
  { id: "forecasting", label: "Demand forecasting", roles: LEAD, group: "Intelligence and analytics" },
  { id: "assistant", label: "AI Manager", roles: LEAD, group: "Knowledge and AI" },
  { id: "agents", label: "Agent workspace", roles: LEAD, group: "Knowledge and AI" },
  { id: "knowledge", label: "Knowledge base", roles: "any", group: "Knowledge and AI" },
  { id: "memory", label: "Agent memory", roles: "any", group: "Knowledge and AI" },
  { id: "scheduling", label: "Scheduling", roles: LEAD, group: "Planning and simulation" },
  { id: "what-if", label: "What-if analysis", roles: LEAD, group: "Planning and simulation" },
  { id: "twin", label: "Digital twin", roles: LEAD, group: "Planning and simulation" },
  { id: "operations", label: "Operations center", roles: LEAD, group: "Administration" },
  { id: "setup", label: "Setup & data", roles: LEAD, group: "Administration" },
  { id: "account", label: "Account & access", roles: "any", group: "Administration" },
  { id: "new-restaurant", label: "Add restaurant", roles: "any", group: "Administration" },
];

export function allowed(role: Role | null): NavItem[] {
  if (!role) return NAV.filter((item) => item.id === "new-restaurant" || item.id === "account");
  return NAV.filter((item) => item.roles === "any" || item.roles.includes(role));
}
export const home = (role: Role | null) => (!role ? "new-restaurant" : role === "owner" || role === "manager" ? "overview" : role === "kitchen_staff" ? "kitchen" : "orders");
