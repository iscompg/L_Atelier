/** Shapes of endpoints that declare no response model, as the API returns them. */
export type Role = "owner" | "manager" | "kitchen_staff" | "service_staff";
export interface Membership { id: number; name: string; role: Role }
export interface Me { id: number; username: string; restaurant_id: number | null; memberships: Membership[]; platform_admin?: boolean }
export interface Member { user_id: number; username: string; role: Role }
export interface OrderLine { menu_id: number; name: string | null; quantity: number }
export interface Order { id: number; created_at: string; status: "pending" | "preparing" | "completed" | "cancelled"; total_paise: number | null; items: OrderLine[]; changed_at?: string | null }
export interface MenuItem { id: number; name: string; price_paise: number; prep_minutes: number; station_id?: number | null }
export interface StockItem { id: number; ingredient: string; unit: string; quantity: number | string; reorder_level: number | string }
export interface StaffMember { id: number; name: string; role: string; available: number }
export interface Records<T> { source: string; records: T[] }
export interface Recipe { menu_id: number; ingredient_id: number; quantity: number | string; ingredient: string; unit: string; station_id: number | null }
export interface KitchenStation { id: number; name: string; capacity: number; occupied: number }
export interface Supplier { id: number; name: string; ingredient_id: number | null; lead_days: number | null }
export interface PlannedShift { staff_id: number; starts_at: string; ends_at: string }
export interface TableRow { id: number; seats: number }
export interface StockMovement {
  id: number; ingredient: string; kind: "delivery" | "waste"; quantity: number | string; unit: string; occurred_at: string;
  ordered_at: string | null; supplier: string | null; cost_paise: number | null; reference: string | null; reason: string | null;
}
export interface Summary {
  scope: string; currency: string; total_orders: number; completed_orders: number; pending_orders: number; preparing_orders: number;
  cancelled_orders: number; completed_order_revenue_paise: number; available_staff: number; low_stock_items: number;
}
export interface AgentCard { name: string; title: string; goal: string; tools: string[]; roles: string[]; constraints: string[]; limitations: string[] }
export interface MonitorConfig {
  enabled: boolean; interval_seconds: number; cooldown_seconds: number; expiry_minutes: number; kitchen_percent: number;
  staffing: Record<string, number>; include_context: boolean; next_run?: string;
}
export interface Alert { id: number; kind: string; resource: string; severity: string; evidence: Record<string, unknown>; first_seen: string; last_seen: string; resolved_at: string | null }
export interface Proposal {
  id: number; alert_id: number; action: string; evidence: unknown; trace: unknown; status: string; effective_status: string; created_at: string;
  expires_at: string; reviewer: number | null; reviewed_at: string | null; feedback: string;
}
export interface AuditEntry { id: number; actor: number | null; event: string; alert_id: number | null; proposal_id: number | null; detail: unknown; recorded_at: string }
export interface Monitor { config: MonitorConfig | null; alerts: Alert[]; proposals: Proposal[]; audit: AuditEntry[] }
export interface Doc { id: number; name: string; audience: "team" | "management" | "owner"; indexed_at: string | null }
export interface MemoryRecord {
  id: string; kind: string; audience: string; topic: string; secondary: string; choice: string; text: string; author: number; editor: number;
  approved_by: number | null; created_at: string; updated_at: string; approved_at: string | null; expires_at: string; revision: number; expired: boolean;
}
export interface MemoryOptions { topics: Record<string, string>; options: Record<string, Record<string, string>> }
export interface SavedRun { id: string; goal_id: string; status: string; updated_at: string }
export interface SetupConfig { restaurant: { id: number; name: string; location: string | null; cuisine: string | null; operating_hours: string | null }; datasets: Record<string, string[]> }
export interface ImportResult {
  status: string; errors: { row: number; message: string }[]; error_count: number; preview?: Record<string, unknown>[]; added: number; unchanged: number; warnings: string[];
}
export interface Readiness { ready: boolean; missing: string[]; items: { key: string; label: string; required: boolean; count: number; ready: boolean; hint: string }[] }
export interface StaffInvitation { id: number; username: string; role: Role; created_at: string; expires_at: string; accepted_at: string | null; revoked_at: string | null }
