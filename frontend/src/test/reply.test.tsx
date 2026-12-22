import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AnswerText } from "../components/ui";

describe("answer text", () => {
  it("shows the server's **bold** names as bold, without the asterisks, and never as HTML", () => {
    const { container } = render(<AnswerText text={"Check:\n- **Paneer**: 2 kg left.\n- **<b>x</b>**: fine. 2 * 3 = 6"} />);
    expect(container.textContent).toBe("Check:Paneer: 2 kg left.<b>x</b>: fine. 2 * 3 = 6");
    expect([...container.querySelectorAll("strong")].map((s) => s.textContent)).toEqual(["Paneer", "<b>x</b>"]);
    expect(container.querySelector("b")).toBeNull();
  });
  it("turns lines into paragraphs, bullet and numbered lists", () => {
    const { container } = render(<AnswerText text={"I read this as stock.\n\nIn order:\n- one\n- two\n\n1. first\n2. second\nAfter."} />);
    expect([...container.querySelectorAll("p")].map((p) => p.textContent)).toEqual(["I read this as stock.", "In order:", "After."]);
    expect([...container.querySelectorAll("ul li")].map((li) => li.textContent)).toEqual(["one", "two"]);
    expect([...container.querySelectorAll("ol li")].map((li) => li.textContent)).toEqual(["first", "second"]);
  });
});
