import { useCallback, useState } from "react";

/**
 * Page state that survives leaving and returning to a page, held in memory only (never in browser storage).
 * Keys are scoped to the restaurant, and everything is cleared on sign-out or when the restaurant changes.
 */
const store = new Map<string, unknown>();
let scope = "";

export function setMemoScope(restaurant: number | null) {
  const next = String(restaurant ?? "");
  if (next !== scope) store.clear();
  scope = next;
}
export function clearMemo() {
  store.clear();
}

export function useKept<T>(key: string, initial: T): [T, (value: T | ((old: T) => T)) => void] {
  const full = `${scope}:${key}`;
  const [value, setValue] = useState<T>(() => (store.has(full) ? (store.get(full) as T) : initial));
  const set = useCallback((next: T | ((old: T) => T)) => {
    setValue((old) => {
      const v = typeof next === "function" ? (next as (o: T) => T)(old) : next;
      store.set(full, v);
      return v;
    });
  }, [full]);
  return [value, set];
}
