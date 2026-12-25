/** What each importable file is for, in an owner's words: what it makes possible, what must exist first, and what each column means. */
export interface Dataset { title: string; enables: string; first?: string; optional?: boolean; columns: Record<string, [name: string, example: string]> }
export const DATASETS: Record<string, Dataset> = {
  stations: { title: "Kitchen stations", enables: "Shows how full the kitchen is, and lets the simulator run.", columns: { id: ["Station number", "1"], name: ["Station name", "Grill"], capacity: ["Orders it can cook at once", "2"] } },
  menu: { title: "Menu", enables: "Lets your team take orders.", first: "Kitchen stations", columns: { id: ["Dish number", "1"], name: ["Dish name", "Paneer Tikka"], price_paise: ["Price in paise (₹240 is 24000)", "24000"], prep_minutes: ["Preparation time in minutes", "12"], station_id: ["Station number", "1"] } },
  inventory: { title: "Ingredients and stock", enables: "Warns you before an ingredient runs out.", columns: { id: ["Ingredient number", "1"], ingredient: ["Ingredient name", "Paneer"], unit: ["Unit", "kg"], quantity: ["In stock now", "8"], reorder_level: ["Reorder when below", "4"] } },
  recipes: { title: "Recipes", enables: "Takes ingredients off stock when an order starts, and shows which dishes can be made.", first: "Menu, and Ingredients and stock", columns: { menu_id: ["Dish number", "1"], ingredient_id: ["Ingredient number", "1"], quantity: ["Amount for one portion", "0.2"] } },
  staff: { title: "Team", enables: "Shows who is available and whether it is enough.", columns: { id: ["Person number", "1"], name: ["Name", "Chef A"], role: ["Role", "chef"], available: ["Available now (1 yes, 0 no)", "1"] } },
  tables: { title: "Tables", enables: "Lists your tables and seats.", optional: true, columns: { id: ["Table number", "1"], seats: ["Seats", "4"] } },
  suppliers: { title: "Suppliers", enables: "Names who to order from.", optional: true, columns: { id: ["Supplier number", "1"], name: ["Supplier name", "Fresh Supply"] } },
  supplier_items: { title: "What each supplier delivers", enables: "Adds the supplier and delivery time to every reorder suggestion.", first: "Suppliers, and Ingredients and stock", optional: true, columns: { ingredient_id: ["Ingredient number", "1"], supplier_id: ["Supplier number", "1"], lead_days: ["Days until delivery", "2"] } },
  sales_history: { title: "Past sales", enables: "Shows trends and best sellers. Expected Sales needs about 200 days.", optional: true, columns: { order_id: ["Sale number", "1001"], sale_date: ["Date (year-month-day)", "2026-11-30"], item_name: ["Dish name", "Paneer Tikka"], item_price: ["Price in rupees", "240"], quantity: ["Portions", "2"], transaction_amount: ["Total in rupees", "480"] } },
  order_log: { title: "Past orders with times", enables: "Lets you review a past day and measure real waiting times.", first: "Menu", optional: true, columns: { order_ref: ["Order number", "A-17"], menu_id: ["Dish number", "1"], quantity: ["Portions", "2"], received_at: ["Order taken at", "2026-11-30T19:05:00+05:30"], started_at: ["Cooking started at (may be empty)", "2026-11-30T19:09:00+05:30"], completed_at: ["Finished at (may be empty)", "2026-11-30T19:22:00+05:30"], cancelled_at: ["Cancelled at (may be empty)", ""] } },
};
/** A server message about a column, with the column's everyday name in front of its technical one. */
export const explain = (dataset: string, error: string) =>
  error.replace(/^([a-z_]+): (.)/, (all, key: string, c: string) => (DATASETS[dataset]?.columns[key] ? `${DATASETS[dataset].columns[key][0]}: ${c}` : all));
export const columnName = (dataset: string, key: string) => DATASETS[dataset]?.columns[key]?.[0] ?? key.replace(/_/g, " ");
/** The column of an uploaded file that most likely holds a field: the same name, ignoring case, spaces and underscores, or nothing. */
export function guess(dataset: string, field: string, headers: string[]) {
  const plain = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, ""), names = [field, columnName(dataset, field).replace(/\s*\(.*\)$/, "")].map(plain);
  return headers.find((h) => names.includes(plain(h))) ?? "";
}
