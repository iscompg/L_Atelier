import { describe, expect, it } from "vitest";
import { day, inr, minutes, num, paise, pct, plural, qty, since, tidy, words } from "../lib/format";

describe("formats", () => {
  it("shows money as Indian rupees", () => {
    expect(paise(123456)).toBe("₹1,234.56");
    expect(inr("250000")).toBe("₹2,50,000.00");
    expect(paise(null)).toBe("–");
  });
  it("rewrites machine formats inside a sentence without changing a figure", () => {
    expect(tidy("Sales were INR 1234.5 on 2026-12-03.")).toBe("Sales were ₹1,234.50 on 3 Dec 2026.");
    expect(tidy("Finished at 2026-12-03T14:00:00Z")).not.toMatch(/T14|Z$/);
    expect(tidy("Order 2.4 kg of paneer.")).toBe("Order 2.4 kg of paneer.");
  });
  it("says how long ago in kitchen words", () => {
    const now = Date.parse("2026-12-22T12:00:00Z");
    expect(since("2026-12-22T11:48:00Z", now)).toBe("12 min");
    expect(since("2026-12-22T09:55:00Z", now)).toBe("2 h 5 min");
    expect(since("2026-12-19T12:00:00Z", now)).toBe("3 days");
    expect(since(null, now)).toBe("–");
  });
  it("shows quantities, shares and durations", () => {
    expect(qty("2.500000", "kg")).toBe("2.5 kg");
    expect(pct(87.456)).toBe("87.46%");
    expect(minutes(12)).toBe("12 min");
    expect(num(1234.5678, 1)).toBe("1,234.6");
    expect(plural(1, "order")).toBe("1 order");
    expect(plural(3, "order")).toBe("3 orders");
  });
  it("shows dates in the restaurant's time zone and words for codes", () => {
    expect(day("2024-03-05")).toMatch(/5 Mar 2024/);
    expect(words("kitchen_staff")).toBe("Kitchen staff");
    expect(words(null)).toBe("–");
  });
});
