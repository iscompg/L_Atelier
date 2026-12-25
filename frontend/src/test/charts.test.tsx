import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Lines, places } from "../components/charts";

describe("line chart", () => {
  it("orders numbered points as numbers, so minute 10 comes after minute 9", () => {
    const { container } = render(<Lines label="Waiting" yLabel="Orders" series={[{ name: "Waiting", tone: "a", points: [{ x: "10", y: 3 }, { x: "9", y: 2 }, { x: "0", y: 1 }] }]} />);
    const ys = [...container.querySelector("path[d], polyline")!.outerHTML.matchAll(/[ML ,"](\d+\.?\d*)[ ,](\d+\.?\d*)/g)].map((m) => Number(m[2]));
    expect(ys.length).toBeGreaterThan(2);
    expect([...ys].sort((a, b) => b - a)).toEqual(ys);  // 1, 2, 3 rises steadily only in numeric order
  });
});

test("equal distances on the axis mean equal time", () => {
  expect(places(["0", "30", "120"])).toEqual([0, 0.25, 1]);
  expect(places(["2026-12-01", "2026-12-02", "2026-12-05"])).toEqual([0, 0.25, 1]);
  expect(places(["Week 1", "Week 2", "Week 3"])).toEqual([0, 0.5, 1]);
  expect(places(["7"])).toEqual([0.5]);
});
