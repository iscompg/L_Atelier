import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AnswerText } from "../components/ui";

describe("answer text", () => {
  it("shows the server's **bold** names as bold, without the asterisks, and never as HTML", () => {
    const { container } = render(<AnswerText text={"Check:\n- **Paneer**: 2 kg left.\n- **<b>x</b>**: fine. 2 * 3 = 6"} />);
    expect(container.textContent).toBe("Check:\n- Paneer: 2 kg left.\n- <b>x</b>: fine. 2 * 3 = 6");
    expect([...container.querySelectorAll("strong")].map((s) => s.textContent)).toEqual(["Paneer", "<b>x</b>"]);
    expect(container.querySelector("b")).toBeNull();
  });
});
