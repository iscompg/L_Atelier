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
export const words = (value: string | null | undefined) => (!value ? "–" : value === "service_staff" ? "Waiter" : (value.charAt(0).toUpperCase() + value.slice(1)).replace(/_/g, " "));
/** How long ago something happened, in the words a kitchen uses: "12 min", "2 h 5 min", "3 days". */
export function since(value: string | null | undefined, now = Date.now()) {
  const m = value ? Math.floor((now - new Date(value).getTime()) / 60_000) : NaN;
  if (Number.isNaN(m)) return "–";
  if (m < 1) return "just now";
  if (m < 60) return `${m} min`;
  if (m < 1440) return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
  return plural(Math.floor(m / 1440), "day");
}
/** Whether a moment falls on today's date in the restaurant's time zone. */
export const isToday = (value: string | null | undefined, now = Date.now()) => {
  const on = (v: string | number) => new Date(v).toLocaleDateString("en-CA", { timeZone: ZONE });
  return !!value && on(value) === on(now);
};
/** Rewrites machine formats in a sentence for reading: "INR 1234.5" becomes ₹1,234.50 and ISO dates become "3 Dec 2026". Figures never change. */
export const tidy = (text: string) =>
  text.replace(/\bINR\s?(\d[\d,]*(?:\.\d+)?)/g, (_, n: string) => rupees.format(Number(n.replace(/,/g, ""))))
    .replace(/\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})/g, (m) => (Number.isNaN(Date.parse(m)) ? m : dateTime(m)))
    .replace(/\b\d{4}-\d{2}-\d{2}\b(?![T\d-])/g, (m) => (Number.isNaN(Date.parse(m)) ? m : day(m)));
export const plural = (n: number, one: string, many = one + "s") => `${number.format(n)} ${n === 1 ? one : many}`;
