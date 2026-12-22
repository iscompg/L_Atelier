import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeSwitch } from "../components/theme";
import { THEME_KEY } from "../lib/theme";

function system(dark: boolean) {
  const listeners: (() => void)[] = [];
  const query = { matches: dark, addEventListener: (_: string, l: () => void) => listeners.push(l), removeEventListener: () => undefined };
  vi.stubGlobal("matchMedia", () => query);
  return { set: (d: boolean) => { query.matches = d; listeners.forEach((l) => l()); } };
}
const root = document.documentElement;
/** A plain Storage stand-in, so the test sees exactly which keys are written. */
function storage() {
  const data = new Map<string, string>();
  const store = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v), removeItem: (k: string) => void data.delete(k), keys: () => [...data.keys()] };
  vi.stubGlobal("localStorage", store);
  return store;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  root.removeAttribute("data-theme");
  root.removeAttribute("data-theme-pref");
});

describe("colour theme", () => {
  it("stores only the chosen theme, under its own key, and applies it to the page", () => {
    system(false);
    const store = storage();
    render(<ThemeSwitch />);
    fireEvent.click(screen.getByLabelText("Dark theme"));
    expect(root.dataset.theme).toBe("dark");
    expect(store.getItem(THEME_KEY)).toBe("dark");
    expect(store.keys()).toEqual([THEME_KEY]);
    fireEvent.click(screen.getByLabelText("Light theme"));
    expect(root.dataset.theme).toBe("light");
  });

  it("follows the system setting when System is chosen, and forgets the stored choice", () => {
    const media = system(true);
    const store = storage();
    render(<ThemeSwitch />);
    fireEvent.click(screen.getByLabelText("Dark theme"));
    fireEvent.click(screen.getByLabelText("System theme"));
    expect(store.getItem(THEME_KEY)).toBeNull();
    expect(root.dataset.theme).toBe("dark");
    act(() => media.set(false));
    expect(root.dataset.theme).toBe("light");
    expect((screen.getByLabelText("System theme") as HTMLInputElement).checked).toBe(true);
  });
});
