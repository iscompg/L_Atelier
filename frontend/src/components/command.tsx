import { useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import type { NavItem } from "../nav";
import { Icon } from "./icons";

/** Words people use for a page besides its name. */
const ALSO: Record<string, string> = {
  overview: "home start dashboard today aaj आज", operations: "warnings approve decisions", assistant: "chat ai question help poocho sawal पूछो सवाल", orders: "new order take order cancel ऑर्डर", kitchen: "tickets cook rasoi रसोई", inventory: "stock ingredients delivery waste reorder saamaan maal सामान स्टॉक",
  menu: "dishes recipes suppliers tables vyanjan मेन्यू", staff: "people shifts waiter chef karmchari log कर्मचारी", sales: "revenue history best sellers bikri बिक्री", forecasting: "forecast demand", agents: "plan goals tonight yojana योजना", "what-if": "what if rush late supplier",
  twin: "simulation digital twin", scheduling: "order of work queue", setup: "import upload data profile", knowledge: "files house rules", memory: "remember", account: "password users invite access", platform: "admin restaurants",
};

/** One field to reach any page or ask a question: Ctrl K, or the button in the header. It lists only pages the role may open. */
export function CommandBar({ items, go }: { items: NavItem[]; go: (to: string) => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const canAsk = items.some((i) => i.id === "assistant");
  const show = () => { const d = ref.current; if (!d || d.open) return; setText(""); setAt(0); if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", ""); };
  const hide = () => { const d = ref.current; if (d?.open) { if (typeof d.close === "function") d.close(); else d.removeAttribute("open"); } };
  // Before the page is shown, so that no key press is lost between seeing the page and listening for it.
  useLayoutEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); show(); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const rows = useMemo(() => {
    const q = text.trim().toLowerCase();
    const pages = items.filter((i) => !q || q.split(/\s+/).every((w) => `${i.label} ${i.group} ${i.why} ${ALSO[i.id] ?? ""}`.toLowerCase().includes(w))).map((i) => ({ to: i.id, icon: i.id, title: i.label, note: i.why }));
    const ask = canAsk && q.length > 2 ? [{ to: "assistant?ask=" + encodeURIComponent(text.trim().slice(0, 400)), icon: "assistant", title: `Ask: “${text.trim()}”`, note: "L'Atelier answers from your records" }] : [];
    // A sentence is a question; a word or two is a page.
    return q.split(/\s+/).length > 2 ? [...ask, ...pages] : [...pages, ...ask];
  }, [text, items, canAsk]);
  const open = (n: number) => { const row = rows[n]; if (!row) return; hide(); go(row.to); };
  const key = (e: KeyboardEvent) => {
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step && rows.length) { e.preventDefault(); const next = (at + step + rows.length) % rows.length; setAt(next); document.getElementById(`${id}-${next}`)?.scrollIntoView?.({ block: "nearest" }); }
    if (e.key === "Enter") { e.preventDefault(); open(at); }
  };
  return (
    <>
      <button type="button" className="finder" onClick={show} aria-haspopup="dialog" aria-label={canAsk ? "Find a page or ask a question" : "Find a page"}>
        <span className="finder-mark"><Icon name="spark" /></span><span className="finder-text">{canAsk ? "Find a page or ask a question" : "Find a page"}</span><kbd aria-hidden="true">Ctrl K</kbd>
      </button>
      <dialog ref={ref} className="command" aria-label="Find a page or ask" onClick={(e) => { if (e.target === e.currentTarget) hide(); }}>
        <div className="command-box">
          <div className="command-field"><Icon name="search" />
            <input value={text} onChange={(e) => { setText(e.target.value); setAt(0); }} onKeyDown={key} placeholder={canAsk ? "Type a page, or a question in your own words" : "Type a page"} maxLength={400}
              role="combobox" aria-expanded="true" aria-controls={id} aria-activedescendant={rows.length ? `${id}-${at}` : undefined} aria-label="Page or question" autoComplete="off" />
          </div>
          <ul id={id} role="listbox" aria-label="Results">
            {rows.map((r, i) => (
              <li key={r.to} id={`${id}-${i}`} role="option" aria-selected={i === at} onPointerMove={() => i !== at && setAt(i)} onClick={() => open(i)}>
                <Icon name={r.icon} /><span>{r.title}</span><span className="muted">{r.note}</span>
              </li>
            ))}
            {rows.length === 0 && <li className="muted" role="presentation">No page has that name.</li>}
          </ul>
        </div>
      </dialog>
    </>
  );
}
