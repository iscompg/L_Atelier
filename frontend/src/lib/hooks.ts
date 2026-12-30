import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { message } from "../api/client";
import { glideTo } from "./motion";

export interface Resource<T> { data?: T; error: string | null; loading: boolean; reload: () => void }

/**
 * Loads data for a key; a new key loads again and a stale answer never overwrites a newer one. `null` waits.
 * While a reload runs the previous data stays on screen; a new key shows nothing until its own data arrives.
 */
export function useResource<T>(key: string | null, load: () => Promise<T>): Resource<T> {
  const [round, setRound] = useState(0);
  const [state, setState] = useState<{ key: string | null; round: number; data?: T; error: string | null }>({ key: null, round: -1, error: null });
  const loader = useRef(load);
  useEffect(() => {
    loader.current = load;
  });
  useEffect(() => {
    if (key === null) return;
    let live = true;
    loader.current().then(
      (data) => live && setState({ key, round, data, error: null }),
      (error) => live && setState((s) => ({ key, round, data: s.key === key ? s.data : undefined, error: message(error) })),
    );
    return () => {
      live = false;
    };
  }, [key, round]);
  const reload = useCallback(() => setRound((n) => n + 1), []);
  const same = state.key === key;
  return { data: same ? state.data : undefined, error: same ? state.error : null, loading: key !== null && (!same || state.round !== round), reload };
}

/** Runs one action at a time and keeps its outcome for the form that started it. */
export function useAction<A extends unknown[], T>(run: (...args: A) => Promise<T>) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const runner = useRef(run);
  useEffect(() => {
    runner.current = run;
  });
  const go = useCallback(async (...args: A): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await runner.current(...args);
    } catch (e) {
      setError(message(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { go, busy, error, setError };
}

/** The current hash route, such as "orders" for #/orders. */
const readRoute = () => window.location.hash.replace(/^#\/?/, "") || "";
let shownRoute = readRoute();
const routeListeners = new Set<() => void>();
// One listener for the whole app, so everything that depends on the address changes in the same step of one transition.
const routeChanged = () => {
  const next = readRoute();
  if (next !== shownRoute) glideTo(() => { shownRoute = next; routeListeners.forEach((l) => l()); });
};
function followRoute(listener: () => void) {
  if (routeListeners.size === 0) {
    window.addEventListener("hashchange", routeChanged);
    shownRoute = readRoute();  // the address may have changed between the first drawing and now
  }
  routeListeners.add(listener);
  return () => {
    routeListeners.delete(listener);
    if (routeListeners.size === 0) window.removeEventListener("hashchange", routeChanged);
  };
}
export function useRoute(): [string, (to: string) => void] {
  // Nobody listens before the first page is mounted, so the address is read again then.
  const route = useSyncExternalStore(followRoute, () => (routeListeners.size === 0 ? (shownRoute = readRoute()) : shownRoute));
  return [route, (to: string) => (window.location.hash = "/" + to)];
}

/** A value handed over in the address, such as #/assistant?ask=…, so one page can open another on the same subject. */
export function routeParam(name: string): string {
  return new URLSearchParams(window.location.hash.split("?")[1] ?? "").get(name)?.slice(0, 500) ?? "";
}

/** A file read as base64, for the upload endpoints. */
export function readBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

/** The current time, refreshed while the page is visible, for "12 min ago" labels. `each` runs at the same moment, for example to reload. */
export function useNow(ms = 60_000, each?: () => void) {
  const [now, setNow] = useState(() => Date.now());
  const run = useRef(each);
  useEffect(() => {
    run.current = each;
  });
  useEffect(() => {
    const id = window.setInterval(() => {
      if (document.visibilityState === "hidden") return;
      setNow(Date.now());
      run.current?.();
    }, ms);
    return () => window.clearInterval(id);
  }, [ms]);
  return now;
}

/** Brings a new result (the element with id "result") into view, because on a phone it starts below the form that asked for it. */
export const showResult = () => setTimeout(() => document.getElementById("result")?.scrollIntoView?.({ block: "start" }), 60);
