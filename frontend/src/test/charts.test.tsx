import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Lines } from "../components/charts";

describe("line chart", () => {
  it("orders numbered points as numbers, so minute 10 comes after minute 9", () => {
    const { container } = render(<Lines label="Waiting" yLabel="Orders" series={[{ name: "Waiting", tone: "a", points: [{ x: "10", y: 3 }, { x: "9", y: 2 }, { x: "0", y: 1 }] }]} />);
    const ys = [...container.querySelector("path[d], polyline")!.outerHTML.matchAll(/[ML ,"](\d+\.?\d*)[ ,](\d+\.?\d*)/g)].map((m) => Number(m[2]));
    expect(ys.length).toBeGreaterThan(2);
    expect([...ys].sort((a, b) => b - a)).toEqual(ys);  // 1, 2, 3 rises steadily only in numeric order
  });
});
