import { useCallback, useEffect, useSyncExternalStore } from "react";

/**
 * Colour theme. The preference ("light", "dark" or "system") is the only thing this app keeps in browser storage:
 * it is not sensitive, and public/theme.js reads it before the first paint. Changing it only swaps CSS variables,
 * so forms, results and requests on the page are untouched.
 */
export type ThemePref = "light" | "dark" | "system";
export const THEME_KEY = "latelier-theme";
const listeners = new Set<() => void>();
const media = () => (typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: dark)") : null);

export function readPref(): ThemePref {
  const v = document.documentElement.getAttribute("data-theme-pref");
  return v === "light" || v === "dark" ? v : "system";
}
export function resolve(pref: ThemePref): "light" | "dark" {
  return pref === "system" ? (media()?.matches ? "dark" : "light") : pref;
}
export function applyTheme(pref: ThemePref) {
  const root = document.documentElement;
  root.setAttribute("data-theme-pref", pref);
  root.setAttribute("data-theme", resolve(pref));
  try {
    if (pref === "system") window.localStorage.removeItem(THEME_KEY);
    else window.localStorage.setItem(THEME_KEY, pref);
  } catch { /* storage blocked: the choice lasts for this page only */ }
  listeners.forEach((l) => l());
}

export function useTheme(): [ThemePref, (pref: ThemePref) => void] {
  const pref = useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, readPref);
  useEffect(() => {
    // Smooth colour changes only after the first paint, so loading never animates.
    const id = requestAnimationFrame(() => document.documentElement.classList.add("theme-ready"));
    const m = media();
    if (!m) return () => cancelAnimationFrame(id);
    const follow = () => { if (readPref() === "system") applyTheme("system"); };
    m.addEventListener("change", follow);
    return () => { cancelAnimationFrame(id); m.removeEventListener("change", follow); };
  }, []);
  return [pref, useCallback((p: ThemePref) => applyTheme(p), [])];
}
