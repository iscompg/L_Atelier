import type { Role } from "./api/types";

/** A page. `roles` lists the restaurant roles that see it; "admin" pages are for platform administrators only. */
export interface NavItem { id: string; label: string; roles: Role[] | "any" | "admin"; group: string; /** What the page is for, in one line: shown on hover and in the finder. */ why: string }
const ALL: Role[] = ["owner", "manager", "kitchen_staff", "service_staff"];
const LEAD: Role[] = ["owner", "manager"];
const KITCHEN: Role[] = ["owner", "manager", "kitchen_staff"];

/**
 * Which pages each role sees, grouped into the menu's six sections. The API enforces the same rules on every request; this only hides what
 * would be refused. Labels are the everyday names; route ids and API paths keep their technical names (see docs/navigation.md).
 */
export const NAV: NavItem[] = [
  { id: "overview", label: "Overview", roles: LEAD, group: "Overview", why: "What needs attention now and how the day is going" },
  { id: "operations", label: "Alerts & Approvals", roles: LEAD, group: "Overview", why: "Decide on suggestions and set your minimum team" },
  { id: "assistant", label: "Ask L'Atelier", roles: LEAD, group: "Business Assistant", why: "Ask about your restaurant in your own words" },
  { id: "orders", label: "Orders", roles: ALL, group: "Daily Operations", why: "Take orders and follow them" },
  { id: "kitchen", label: "Kitchen", roles: KITCHEN, group: "Daily Operations", why: "Start and finish tickets, station by station" },
  { id: "inventory", label: "Inventory", roles: KITCHEN, group: "Daily Operations", why: "See what is low, order it and record deliveries" },
  { id: "menu", label: "Menu", roles: LEAD, group: "Daily Operations", why: "Dishes, recipes, suppliers and tables" },
  { id: "staff", label: "Team", roles: LEAD, group: "Daily Operations", why: "Who is here, who is away and who works when" },
  { id: "agents", label: "Smart Planning", roles: LEAD, group: "Smart Planning", why: "One prioritised plan for a goal such as tonight" },
  { id: "what-if", label: "Try a Scenario", roles: LEAD, group: "Smart Planning", why: "What a rush or a late supplier would mean" },
  { id: "twin", label: "Restaurant Simulator", roles: LEAD, group: "Smart Planning", why: "How many orders you can handle" },
  { id: "scheduling", label: "Kitchen Order Planning", roles: LEAD, group: "Smart Planning", why: "Which order to start next, and why" },
  { id: "sales", label: "Sales", roles: LEAD, group: "Business Insights", why: "What sells, and how sales develop" },
  { id: "forecasting", label: "Expected Sales", roles: LEAD, group: "Business Insights", why: "What you will probably sell in the coming days" },
  { id: "setup", label: "Restaurant Data", roles: LEAD, group: "Settings", why: "Add your menu, stock, team and history from a file" },
  { id: "knowledge", label: "Restaurant Documents", roles: "any", group: "Settings", why: "House rules and recipes the assistant can quote" },
  { id: "memory", label: "Saved Preferences", roles: "any", group: "Settings", why: "What the assistant should remember" },
  { id: "account", label: "Account & Access", roles: "any", group: "Settings", why: "Password and who may sign in" },
  { id: "new-restaurant", label: "Request a Restaurant", roles: ["owner"], group: "Settings", why: "Ask for another restaurant to be added" },
  { id: "platform", label: "Platform Administration", roles: "admin", group: "Settings", why: "Restaurants and owner invitations" },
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
