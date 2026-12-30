import { render, screen } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { afterEach, expect, it } from "vitest";
import { useRoute } from "../lib/hooks";

afterEach(() => { window.location.hash = ""; });

it("follows an address that changes before the page listens", async () => {
  window.location.hash = "/orders";
  function Page() {
    const [route] = useRoute();
    useLayoutEffect(() => { window.location.hash = "/kitchen"; }, []);
    return <p>{route}</p>;
  }
  render(<Page />);
  expect(await screen.findByText("kitchen")).toBeTruthy();
});
