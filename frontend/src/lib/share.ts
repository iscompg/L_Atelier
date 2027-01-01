/** Puts text on the clipboard. False when the browser refuses, so the page can say so. */
export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** A cell for a CSV file. A value that a spreadsheet would run as a formula is stored as text. */
const cell = (v: string) => { const safe = /^[=+\-@\t]/.test(v) && Number.isNaN(Number(v)) ? "'" + v : v; return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe; };
export const toCsv = (rows: string[][]) => rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";

/** Saves text as a file. The mark in front lets Excel read ₹ and Hindi correctly. */
export function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}
