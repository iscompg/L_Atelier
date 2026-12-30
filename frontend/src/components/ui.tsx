import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type CSSProperties, type ReactNode, type KeyboardEvent } from "react";
import { tidy } from "../lib/format";
import { useGlide } from "../lib/motion";
import type { Resource } from "../lib/hooks";
import { Icon } from "./icons";

export type Tone = "neutral" | "good" | "warn" | "bad" | "info";

export function Page({ title, eyebrow, intro, actions, children }: { title: string; eyebrow?: string; intro?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="page" aria-labelledby="page-title">
      <header className="page-head">
        <div>
          {eyebrow && <p className="eyebrow">{eyebrow}</p>}
          <h1 id="page-title" tabIndex={-1}>{title}</h1>
          {intro && <p className="intro">{intro}</p>}
        </div>
        {actions && <div className="page-actions">{actions}</div>}
      </header>
      {children}
    </section>
  );
}

export function Card({ title, actions, children, className = "" }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={"card lit " + className}>
      {(title || actions) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </div>
  );
}

export function Grid({ children, min = 220 }: { children: ReactNode; min?: number }) {
  return <div className="grid" style={{ gridTemplateColumns: `repeat(auto-fit, minmax(min(${min}px, 100%), 1fr))` }}>{children}</div>;
}

export function Stat({ label, value, hint, tone = "neutral" }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone }) {
  return (
    <div className={`stat lit tone-${tone}`}>
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

export function Badge({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge tone-${tone}`}>{children}</span>;
}

export function Notice({ tone = "info", title, children }: { tone?: Tone; title?: ReactNode; children?: ReactNode }) {
  return (
    <div className={`notice tone-${tone}`} role={tone === "bad" ? "alert" : "status"}>
      {title && <strong>{title} </strong>}
      {children}
    </div>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
export function Button({ variant = "secondary", busy, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button type="button" {...rest} className={`btn btn-${variant} ${rest.className ?? ""}`} disabled={rest.disabled || busy} aria-busy={busy || undefined}>
      {busy && <span className="spinner" aria-hidden="true" />}
      {children}
    </button>
  );
}

export function Field({ label, hint, children, wide }: { label: string; hint?: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <label className={"field" + (wide ? " wide" : "")}>
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}

/** Placeholder lines while a request is open. It shows that something is loading, never how far along it is. */
export function Loading({ label = "Loading", lines = 3 }: { label?: string; lines?: number }) {
  return (
    <div className="loading" role="status">
      <span className="loading-label"><span className="spinner" aria-hidden="true" />{label}…</span>
      {Array.from({ length: lines }, (_, i) => <span key={i} className="skeleton" style={{ width: `${92 - i * 17}%` }} aria-hidden="true" />)}
    </div>
  );
}

/**
 * A button that asks before acting, in a modal dialog with focus kept inside it. Escape or Cancel closes it without acting.
 * Used for actions that delete or cannot be undone.
 */
export function ConfirmButton({ label, title, body, confirm = label, onConfirm, busy, variant = "danger" }:
  { label: string; title: string; body: ReactNode; confirm?: string; onConfirm: () => void; busy?: boolean; variant?: Variant }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) { if (typeof d.showModal === "function") d.showModal(); else d.setAttribute("open", ""); }
    if (!open && d.open) { if (typeof d.close === "function") d.close(); else d.removeAttribute("open"); }
  }, [open]);
  return (
    <>
      <Button variant={variant} busy={busy} onClick={() => setOpen(true)}>{label}</Button>
      <dialog ref={ref} className="confirm" aria-labelledby={`${title}-t`} onClose={() => setOpen(false)} onCancel={() => setOpen(false)}>
        <h2 id={`${title}-t`}>{title}</h2>
        <div className="muted">{body}</div>
        <div className="row">
          <Button variant="ghost" onClick={() => setOpen(false)} autoFocus>Cancel</Button>
          <Button variant={variant === "danger" ? "danger" : "primary"} onClick={() => { setOpen(false); onConfirm(); }}>{confirm}</Button>
        </div>
      </dialog>
    </>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}

export function Failure({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <Notice tone="bad">
      {error} {retry && <Button variant="ghost" onClick={retry}>Try again</Button>}
    </Notice>
  );
}

/** Renders a resource's loading and error states, then its data. */
export function Async<T>({ res, label, children }: { res: Resource<T>; label?: string; children: (data: T) => ReactNode }) {
  if (res.error && res.data === undefined) return <Failure error={res.error} retry={res.reload} />;
  if (res.data === undefined) return <Loading label={label} />;
  return <>{children(res.data)}</>;
}

/** Accessible tabs: arrow keys move between tabs, as in the WAI-ARIA pattern. */
export function Tabs<K extends string>({ tabs, value, onChange, label }: { tabs: { id: K; label: string }[]; value: K; onChange: (id: K) => void; label: string }) {
  const id = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const box = useGlide<HTMLDivElement>("[aria-selected=true]", value, tabs.length);
  const key = (e: KeyboardEvent, i: number) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = (i + step + tabs.length) % tabs.length;
    onChange(tabs[next].id);
    refs.current[next]?.focus();
  };
  return (
    <div ref={box} className="tabs glide" role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button key={t.id} ref={(el) => { refs.current[i] = el; }} role="tab" id={`${id}-${t.id}`} aria-selected={t.id === value}
          tabIndex={t.id === value ? 0 : -1} className="tab" onClick={() => onChange(t.id)} onKeyDown={(e) => key(e, i)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Pairs({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="pairs">
      {rows.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Where this page's subject continues: the next page a person would need, never a dead end. */
export function Related({ links, label = "Where to go next" }: { links: { to: string; label: string; why: string }[]; label?: string }) {
  return (
    <nav className="related" aria-label={label}>
      {links.map((l) => <a key={l.to + l.label} className="lit" href={"#/" + l.to}><Icon name={l.to.split("?")[0]} /><span><strong>{l.label}</strong><span className="muted">{l.why}</span></span></a>)}
    </nav>
  );
}

/** A large choice: a title, what it answers, and an icon. Used for goals and scenarios. */
export function Choice({ icon, title, text, onClick, selected, disabled }: { icon: string; title: string; text: string; onClick: () => void; selected?: boolean; disabled?: boolean }) {
  return (
    <button type="button" className="choice lit" aria-pressed={selected} disabled={disabled} onClick={onClick}>
      <Icon name={icon} /><span><strong>{title}</strong><span className="muted">{text}</span></span>
    </button>
  );
}

/** A folded section for detail most people do not need. */
export function Advanced({ title = "Advanced settings", children, open }: { title?: string; children: ReactNode; open?: boolean }) {
  return <details className="advanced fold" open={open}><summary>{title}</summary><div className="stack fold-body">{children}</div></details>;
}

export function List({ items }: { items: ReactNode[] }) {
  return items.length ? <ul className="list">{items.map((item, i) => <li key={i}>{item}</li>)}</ul> : null;
}

/** States whether figures are recorded, forecast or simulated, so the three are never confused. */
export function Kind({ kind }: { kind: "observed" | "forecast" | "simulated" | "recommendation" | "synthetic" }) {
  const label = { observed: "Recorded", forecast: "Estimate", simulated: "Simulated", recommendation: "Suggestion", synthetic: "Demo data" }[kind];
  const tone: Tone = { observed: "good", forecast: "info", simulated: "warn", recommendation: "neutral", synthetic: "warn" }[kind] as Tone;
  return <Badge tone={tone}>{label}</Badge>;
}

function inline(text: string): ReactNode[] {
  return text.split(/\*\*([^*\n]+)\*\*/g).map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : p));
}
/**
 * An answer's text, with the small Markdown subset the server writes: paragraphs, "- " and "1. " lists, "#" headings and **bold**.
 * Everything is rendered as React text nodes, never as HTML, so nothing in an answer can inject markup.
 */
export function AnswerText({ text, className = "reply md", style }: { text: string; className?: string; style?: CSSProperties }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let para: string[] = [];
  const flushPara = () => { if (para.length) blocks.push(<p key={blocks.length}>{inline(para.join("\n"))}</p>); para = []; };
  const flushList = () => {
    if (!list) return;
    const items = list.items.map((t, i) => <li key={i}>{inline(t)}</li>);
    blocks.push(list.ordered ? <ol key={blocks.length}>{items}</ol> : <ul key={blocks.length}>{items}</ul>);
    list = null;
  };
  for (const line of tidy(text).split("\n")) {
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/), numbered = line.match(/^\s*\d+[.)]\s+(.*)$/), heading = line.match(/^#{1,4}\s+(.*)$/);
    if (bullet || numbered) {
      flushPara();
      const ordered = !!numbered && !bullet;
      if (list && list.ordered !== ordered) flushList();
      list ??= { ordered, items: [] };
      list.items.push((bullet ?? numbered)![1]);
    } else if (heading) { flushPara(); flushList(); blocks.push(<h3 key={blocks.length}>{inline(heading[1])}</h3>); }
    else if (!line.trim()) { flushPara(); flushList(); }
    else { flushList(); para.push(line); }
  }
  flushPara(); flushList();
  return <div className={className} style={style}>{blocks}</div>;
}
