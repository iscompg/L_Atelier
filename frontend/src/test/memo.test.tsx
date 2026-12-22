import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { clearMemo, setMemoScope, useKept } from "../lib/memo";

function Probe() {
  const [value, set] = useKept("probe", "initial");
  return <><p>{value}</p><input aria-label="value" onChange={(e) => set(e.target.value)} /></>;
}
const type = (v: string) => act(() => { fireEvent.change(screen.getByLabelText("value"), { target: { value: v } }); });

describe("kept page state", () => {
  it("survives leaving and returning to a page", () => {
    setMemoScope(1);
    const first = render(<Probe />);
    type("evaluated");
    first.unmount();
    render(<Probe />);
    expect(screen.getByText("evaluated")).toBeTruthy();
  });

  it("is forgotten when the restaurant changes", () => {
    setMemoScope(1);
    const first = render(<Probe />);
    type("restaurant one");
    first.unmount();
    setMemoScope(2);
    const second = render(<Probe />);
    expect(screen.getByText("initial")).toBeTruthy();
    second.unmount();
    setMemoScope(1);
    render(<Probe />);
    expect(screen.getByText("initial")).toBeTruthy();
  });

  it("is forgotten on sign-out", () => {
    setMemoScope(1);
    const first = render(<Probe />);
    type("kept");
    first.unmount();
    clearMemo();
    render(<Probe />);
    expect(screen.getByText("initial")).toBeTruthy();
  });
});
