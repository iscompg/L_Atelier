import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DataTable } from "../components/table";

const rows = Array.from({ length: 30 }, (_, i) => ({ id: i + 1, name: `Dish ${i + 1}`, price: (i * 37) % 100 }));
const columns = [{ key: "name", label: "Dish" }, { key: "price", label: "Price", align: "right" as const }];

describe("DataTable", () => {
  it("pages long tables", () => {
    render(<DataTable rows={rows} columns={columns} pageSize={10} caption="Dishes" search={(r) => r.name} rowKey={(r) => r.id} />);
    expect(screen.getAllByRole("row")).toHaveLength(11);
    expect(screen.getByText(/Page 1 of 3/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Dish 11")).toBeTruthy();
  });

  it("sorts by a column and says so to assistive technology", () => {
    render(<DataTable rows={rows.slice(0, 5)} columns={columns} />);
    fireEvent.click(screen.getByRole("button", { name: /Price/ }));
    const header = screen.getByRole("columnheader", { name: /Price/ });
    expect(header.getAttribute("aria-sort")).toBe("ascending");
    const prices = screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("cell")[1].textContent);
    expect(prices).toEqual(["0", "11", "37", "48", "74"]);
    fireEvent.click(screen.getByRole("button", { name: /Price/ }));
    expect(header.getAttribute("aria-sort")).toBe("descending");
  });

  it("searches and reports no match or nothing recorded", () => {
    const { rerender } = render(<DataTable rows={rows} columns={columns} caption="Dishes" search={(r) => r.name} />);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search Dishes" }), { target: { value: "Dish 30" } });
    expect(screen.getAllByRole("row")).toHaveLength(2);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "soup" } });
    expect(screen.getByText("No match.")).toBeTruthy();
    rerender(<DataTable rows={[]} columns={columns} empty="No dishes yet." />);
    expect(screen.getByText("No dishes yet.")).toBeTruthy();
  });

  it("names a column of buttons, and does not offer to sort it", () => {
    render(<DataTable rows={rows.slice(0, 2)} columns={[...columns, { key: "actions", label: "Actions", value: () => "", render: () => <button>Remove</button> }]} />);
    expect(within(screen.getByRole("columnheader", { name: "Actions" })).queryByRole("button")).toBeNull();
  });

  it("labels each cell for the narrow-screen card layout", () => {
    render(<DataTable rows={rows.slice(0, 1)} columns={columns} />);
    expect(screen.getAllByRole("cell").map((c) => c.getAttribute("data-label"))).toEqual(["Dish", "Price"]);
  });
});
