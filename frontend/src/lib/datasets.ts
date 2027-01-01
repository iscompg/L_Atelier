/** What each importable file is for, in an owner's words: what it makes possible, what must exist first, and what each column means. */
export interface Dataset { title: string; enables: string; first?: string; optional?: boolean; columns: Record<string, [name: string, example: string]> }
export const DATASETS: Record<string, Dataset> = {
  stations: { title: "Kitchen stations", enables: "Shows how full the kitchen is, and lets the simulator run.", columns: { id: ["Station number", "1"], name: ["Station name", "Grill"], capacity: ["Orders it can cook at once", "2"] } },
  menu: { title: "Menu", enables: "Lets your team take orders.", first: "Kitchen stations", columns: { id: ["Dish number", "1"], name: ["Dish name", "Paneer Tikka"], price_paise: ["Price in rupees", "240"], prep_minutes: ["Preparation time in minutes", "12"], station_id: ["Station number", "1"] } },
  inventory: { title: "Ingredients and stock", enables: "Warns you before an ingredient runs out.", columns: { id: ["Ingredient number", "1"], ingredient: ["Ingredient name", "Paneer"], unit: ["Unit", "kg"], quantity: ["In stock now", "8"], reorder_level: ["Reorder when below", "4"] } },
  recipes: { title: "Recipes", enables: "Takes ingredients off stock when an order starts, and shows which dishes can be made.", first: "Menu, and Ingredients and stock", columns: { menu_id: ["Dish number", "1"], ingredient_id: ["Ingredient number", "1"], quantity: ["Amount for one portion", "0.2"] } },
  staff: { title: "Team", enables: "Shows who is available and whether it is enough.", columns: { id: ["Person number", "1"], name: ["Name", "Chef A"], role: ["Role", "chef"], available: ["Available now (yes or no)", "yes"] } },
  tables: { title: "Tables", enables: "Lists your tables and seats.", optional: true, columns: { id: ["Table number", "1"], seats: ["Seats", "4"] } },
  suppliers: { title: "Suppliers", enables: "Names who to order from.", optional: true, columns: { id: ["Supplier number", "1"], name: ["Supplier name", "Fresh Supply"] } },
  supplier_items: { title: "What each supplier delivers", enables: "Adds the supplier and delivery time to every reorder suggestion.", first: "Suppliers, and Ingredients and stock", optional: true, columns: { ingredient_id: ["Ingredient number", "1"], supplier_id: ["Supplier number", "1"], lead_days: ["Days until delivery", "2"] } },
  sales_history: { title: "Past sales", enables: "Shows trends and best sellers. Expected Sales needs about 200 days.", optional: true, columns: { order_id: ["Sale number", "1001"], sale_date: ["Date (day/month/year)", "30/11/2026"], item_name: ["Dish name", "Paneer Tikka"], item_price: ["Price in rupees", "240"], quantity: ["Portions", "2"], transaction_amount: ["Total in rupees", "480"] } },
  order_log: { title: "Past orders with times", enables: "Lets you review a past day and measure real waiting times.", first: "Menu", optional: true, columns: { order_ref: ["Order number", "A-17"], menu_id: ["Dish number", "1"], quantity: ["Portions", "2"], received_at: ["Order taken at", "30/11/2026 19:05"], started_at: ["Cooking started at (may be empty)", "30/11/2026 19:09"], completed_at: ["Finished at (may be empty)", "30/11/2026 19:22"], cancelled_at: ["Cancelled at (may be empty)", ""] } },
};
/** A server message about a column, with the column's everyday name in front of its technical one. */
export const explain = (dataset: string, error: string) =>
  error.replace(/^price_paise: enter an integer\.?/, "price_paise: write a number, for example 240 or 240.50.").replace(/enter an integer/, "write a whole number")
    .replace(/^([a-z_]+): (.)/, (all, key: string, c: string) => (DATASETS[dataset]?.columns[key] ? `${DATASETS[dataset].columns[key][0]}: ${c}` : all));
/** Two rows that show what a filled file looks like, in the order the files build on each other. They are never saved by themselves. */
const EXAMPLES: Record<string, string[][]> = {
  stations: [["1", "Grill", "2"], ["2", "Curry range", "2"]], menu: [["1", "Paneer Tikka", "240", "12", "1"], ["2", "Dal Tadka", "180", "10", "2"]],
  inventory: [["1", "Paneer", "kg", "8", "4"], ["2", "Lentils", "kg", "6", "3"]], recipes: [["1", "1", "0.2"], ["2", "2", "0.15"]], staff: [["1", "Chef A", "chef", "yes"], ["2", "Waiter A", "waiter", "no"]],
  tables: [["1", "4"], ["2", "2"]], suppliers: [["1", "Fresh Supply"], ["2", "Pantry Supply"]], supplier_items: [["1", "1", "1"], ["2", "2", "2"]],
  sales_history: [["1001", "30/11/2026", "Paneer Tikka", "240", "2", "480"], ["1002", "30/11/2026", "Dal Tadka", "180", "1", "180"]],
  order_log: [["A-17", "1", "2", "30/11/2026 19:05", "30/11/2026 19:09", "30/11/2026 19:22", ""], ["A-18", "2", "1", "30/11/2026 19:10", "", "", "30/11/2026 19:15"]],
};
/** The column names of a template: everyday words, which the importer recognises again. */
export const templateHeaders = (dataset: string, fields: string[]) => fields.map((f) => columnName(dataset, f).replace(/\s*\(.*\)$/, ""));
export const exampleRows = (dataset: string) => EXAMPLES[dataset] ?? [];

const DAY = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:[ T](\d{1,2}):(\d{2})(?::\d{2})?)?$/, two = (v: string) => v.padStart(2, "0");
/** One cell as people write it, in the form the server checks: 30/11/2026, ₹1,240 or yes. What is not recognised stays as it is, and the server then names the problem. */
function plain(field: string, raw: string, rupees: boolean): string {
  const v = raw.trim();
  if (field === "available") return /^(yes|y|true|available|haan|ha)$/i.test(v) ? "1" : /^(no|n|false|not available|nahi)$/i.test(v) ? "0" : v;
  if (field === "sale_date" || field.endsWith("_at")) {
    const m = v.match(DAY), iso = v.match(/^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)$/);
    if (field !== "sale_date" && iso) return `${iso[1]}T${iso[2].length === 5 ? iso[2] + ":00" : iso[2]}+05:30`;
    if (!m || Number(m[2]) > 12 || Number(m[1]) > 31) return v;
    const date = `${m[3]}-${two(m[2])}-${two(m[1])}`;
    return field === "sale_date" ? date : m[4] ? `${date}T${two(m[4])}:${m[5]}:00+05:30` : v;
  }
  if (["item_price", "transaction_amount", "price_paise", "quantity", "reorder_level", "capacity"].includes(field)) {
    const n = v.replace(/^(?:₹|rs\.?|inr)\s*/i, "").replace(/^\d{1,3}(?:,\d{2,3})+(?=\.|$)/, (x) => x.replace(/,/g, ""));
    return field === "price_paise" && rupees && /^\d+(\.\d{1,2})?$/.test(n) ? String(Math.round(Number(n) * 100)) : n;
  }
  return v;
}
/** Whether the price column of a menu file is in rupees. Only a column that says paise is taken as paise. */
export const inRupees = (header: string) => !/paise/i.test(header);
/** The rows in the form the server checks, and a sentence for every kind of value that was read differently from how it is written. */
export function prepare(dataset: string, mapping: Record<string, string>, source: { headers: string[]; rows: string[][] }, rupees: boolean) {
  const at = Object.entries(mapping).map(([f, h]) => [source.headers.indexOf(h), f] as const).filter(([i]) => i >= 0), seen = new Map<string, string>();
  const rows = source.rows.map((r) => {
    const out = [...r];
    for (const [i, f] of at) {
      const next = plain(f, r[i] ?? "", rupees);
      if (i < r.length && next !== (r[i] ?? "").trim() && !seen.has(f)) seen.set(f, `${columnName(dataset, f).replace(/\s*\(.*\)$/, "")}: “${r[i]}” is read as ${f === "price_paise" ? `₹${(Number(next) / 100).toLocaleString("en-IN")}` : f === "available" ? (next === "1" ? "available" : "not available") : f.endsWith("_at") || f === "sale_date" ? `${next.slice(8, 10)} ${["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][Number(next.slice(5, 7)) - 1]} ${next.slice(0, 4)}${next.length > 10 ? `, ${next.slice(11, 16)} Indian time` : ""}` : next}.`);
      if (i < r.length) out[i] = next;
    }
    return out;
  });
  return { rows, notes: [...seen.values()] };
}
export const columnName = (dataset: string, key: string) => DATASETS[dataset]?.columns[key]?.[0] ?? key.replace(/_/g, " ");
/** The column of an uploaded file that most likely holds a field: the same name, ignoring case, spaces and underscores, or nothing. */
export function guess(dataset: string, field: string, headers: string[]) {
  const bare = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, ""), names = [field, columnName(dataset, field).replace(/\s*\(.*\)$/, ""), ...(field === "price_paise" ? ["price in paise"] : [])].map(bare);
  return headers.find((h) => names.includes(bare(h))) ?? "";
}
