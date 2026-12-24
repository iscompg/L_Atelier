import { afterEach, describe, expect, it, vi } from "vitest";
import { reloadWhenRestored } from "../lib/restore";

const show = (persisted: boolean) => window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted }));
afterEach(() => { document.body.hidden = false; });

describe("a page restored from the browser's memory", () => {
  it("is hidden and loaded again, but an ordinary load is left alone", () => {
    const reload = vi.fn();
    const stop = reloadWhenRestored(reload);
    show(false);
    expect(reload).not.toHaveBeenCalled();
    expect(document.body.hidden).toBe(false);
    show(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(document.body.hidden).toBe(true);
    stop();
  });
});
