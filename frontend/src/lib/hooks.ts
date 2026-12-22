import { useCallback, useEffect, useRef, useState } from "react";
import { message } from "../api/client";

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
export function useRoute(): [string, (to: string) => void] {
  const read = () => window.location.hash.replace(/^#\/?/, "") || "";
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const changed = () => setRoute(read());
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, []);
  return [route, (to: string) => (window.location.hash = "/" + to)];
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
