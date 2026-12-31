import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { flushSync } from "react-dom";

/**
 * Movement for the whole app. It explains what changed (where a page came from, which item is chosen) and never delays an action:
 * scrolling is the browser's own, only transform and opacity move, and everything is off when the device asks for reduced motion.
 */
export const calm = () => typeof window.matchMedia !== "function" || window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Runs a change of page as a short cross-fade where the browser can, and at once where it cannot. */
export function glideTo(change: () => void) {
  const d = document as Document & { startViewTransition?: (run: () => void) => { finished: Promise<void>; ready: Promise<void> } };
  if (!d.startViewTransition || calm() || document.visibilityState === "hidden") return change();
  const t = d.startViewTransition(() => flushSync(change));
  // A faster second click replaces the first transition; that is not an error.
  t.ready.catch(() => undefined);
  t.finished.catch(() => undefined);
}

/** Moves one highlight behind the chosen item of a menu, tab list or switch (class "glide"; the look is in styles.css). */
export function useGlide<T extends HTMLElement>(selector: string, ...when: unknown[]): RefObject<T | null> {
  const box = useRef<T>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const place = () => {
      const on = el.querySelector<HTMLElement>(selector);
      el.classList.toggle("has-glide", !!on && on.offsetWidth > 0);
      if (!on) return;
      const a = on.getBoundingClientRect(), b = el.getBoundingClientRect();
      const set = (k: string, v: number) => el.style.setProperty(k, `${Math.round(v * 10) / 10}px`);
      set("--gx", a.left - b.left - el.clientLeft + el.scrollLeft); set("--gy", a.top - b.top - el.clientTop + el.scrollTop); set("--gw", a.width); set("--gh", a.height);
    };
    place();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(place);
    watch.observe(el);
    for (const child of el.children) watch.observe(child);
    return () => watch.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selector, ...when]);
  return box;
}

/** Counts from the last figure to the new one, so a change is noticed. The final figure is always the exact one. */
export function useCount(value: number, ms = 600): number {
  const [shown, setShown] = useState(() => (calm() ? value : 0));
  const last = useRef(shown);
  useEffect(() => {
    const from = last.current;
    last.current = value;
    let frame = 0;
    const began = performance.now();
    const step = (now: number) => {
      const t = calm() || from === value ? 1 : Math.min(1, (now - began) / ms);
      setShown(t === 1 ? value : from + (value - from) * (1 - (1 - t) ** 4));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, ms]);
  return shown;
}

/** A soft light under the pointer on cards and tiles. One listener for the page, at most one update per frame, mouse only. */
export function usePointerLight() {
  useEffect(() => {
    if (calm() || !window.matchMedia("(hover: hover)").matches) return;
    let frame = 0;
    const move = (e: PointerEvent) => {
      if (frame || e.pointerType !== "mouse") return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const el = (e.target as Element | null)?.closest?.<HTMLElement>(".lit");
        if (!el) return;
        const r = el.getBoundingClientRect();
        el.style.setProperty("--mx", `${e.clientX - r.left}px`);
        el.style.setProperty("--my", `${e.clientY - r.top}px`);
      });
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => { window.removeEventListener("pointermove", move); cancelAnimationFrame(frame); };
  }, []);
}
