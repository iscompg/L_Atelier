import { useMemo, useState, type ReactNode } from "react";
import { Empty } from "./ui";

export interface Column<T> {
  key: string;
  label: string;
  render?: (row: T) => ReactNode;
  value?: (row: T) => string | number | null | undefined;
  align?: "right";
}

/** A column with the key "actions" holds buttons: it is named but cannot be sorted. */
/** A table with sorting, an optional search box and pages. On narrow screens each row becomes a card (see .table-wrap in styles). */
export function DataTable<T>({ rows, columns, search, pageSize = 25, empty = "Nothing recorded.", caption, rowKey }: {
  rows: T[]; columns: Column<T>[]; search?: (row: T) => string; pageSize?: number; empty?: ReactNode; caption?: string; rowKey?: (row: T, i: number) => string | number;
}) {
  const [sort, setSort] = useState<{ key: string; up: boolean } | null>(null);
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const value = (c: Column<T>, r: T) => (c.value ? c.value(r) : (r as Record<string, unknown>)[c.key]) as string | number | null | undefined;
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    let out = q && search ? rows.filter((r) => search(r).toLowerCase().includes(q)) : rows;
    const column = sort && columns.find((c) => c.key === sort.key);
    if (column) {
      out = [...out].sort((a, b) => {
        const x = value(column, a), y = value(column, b);
        if (x === y) return 0;
        if (x === null || x === undefined) return 1;
        if (y === null || y === undefined) return -1;
        const n = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "en", { numeric: true });
        return sort!.up ? n : -n;
      });
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, query, sort]);
  const pages = Math.max(1, Math.ceil(shown.length / pageSize));
  const at = Math.min(page, pages - 1);
  const slice = shown.slice(at * pageSize, at * pageSize + pageSize);
  return (
    <div className="table-block">
      {search && rows.length > 8 && (
        <input className="search" type="search" placeholder="Search" aria-label={`Search ${caption ?? "table"}`} value={query}
          onChange={(e) => { setQuery(e.target.value); setPage(0); }} />
      )}
      {!rows.length ? <Empty>{empty}</Empty> : !shown.length ? <Empty>No match.</Empty> : (
        <div className="table-wrap">
          <table>
            {caption && <caption className="sr-only">{caption}</caption>}
            <thead>
              <tr>
                {columns.map((c) => {
                  const active = sort?.key === c.key;
                  return (
                    <th key={c.key} scope="col" className={c.align === "right" ? "num" : undefined} aria-sort={active ? (sort!.up ? "ascending" : "descending") : undefined}>
                      {c.key === "actions" ? c.label : <button type="button" className="sort" onClick={() => setSort({ key: c.key, up: active ? !sort!.up : true })}>
                        {c.label}<span aria-hidden="true">{active ? (sort!.up ? " ▲" : " ▼") : ""}</span>
                      </button>}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {slice.map((r, i) => (
                <tr key={rowKey ? rowKey(r, i) : i}>
                  {columns.map((c) => (
                    <td key={c.key} data-label={c.label} className={c.align === "right" ? "num" : c.key === "actions" ? "actions" : undefined}>
                      {c.render ? c.render(r) : String(value(c, r) ?? "–")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <nav className="pager" aria-label="Pages">
          <button type="button" className="btn btn-ghost" disabled={at === 0} onClick={() => setPage(at - 1)}>Previous</button>
          <span>Page {at + 1} of {pages} · {shown.length} rows</span>
          <button type="button" className="btn btn-ghost" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>Next</button>
        </nav>
      )}
    </div>
  );
}
