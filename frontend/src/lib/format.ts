/** One place for how money, quantities, dates and times look. Indian rupees and the restaurant's local time zone. */
const ZONE = "Asia/Kolkata";
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export const inr = (value: number | string | null | undefined) => (value === null || value === undefined || value === "" ? "–" : rupees.format(Number(value)));
export const paise = (value: number | null | undefined) => (value === null || value === undefined ? "–" : rupees.format(value / 100));
export const num = (value: number | string | null | undefined, digits = 2) =>
  value === null || value === undefined || value === "" ? "–" : new Intl.NumberFormat("en-IN", { maximumFractionDigits: digits }).format(Number(value));
export const qty = (value: number | string | null | undefined, unit?: string) => (value === null || value === undefined ? "–" : `${number.format(Number(value))}${unit ? " " + unit : ""}`);
export const pct = (value: number | string | null | undefined) => (value === null || value === undefined ? "–" : `${number.format(Number(value))}%`);
export const minutes = (value: number | null | undefined) => (value === null || value === undefined ? "–" : `${number.format(value)} min`);

function parse(value: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(value + "T00:00:00") : new Date(value);
}
export const day = (value: string | null | undefined) =>
  !value ? "–" : parse(value).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", ...(value.length > 10 ? { timeZone: ZONE } : {}) });
export const dateTime = (value: string | null | undefined) =>
  !value ? "–" : new Date(value).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: ZONE });
export const time = (value: string | null | undefined) => (!value ? "–" : new Date(value).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", timeZone: ZONE }));
export const words = (value: string | null | undefined) => (!value ? "–" : (value.charAt(0).toUpperCase() + value.slice(1)).replace(/_/g, " "));
export const plural = (n: number, one: string, many = one + "s") => `${number.format(n)} ${n === 1 ? one : many}`;
