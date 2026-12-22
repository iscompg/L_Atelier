import { useId, useRef, type ButtonHTMLAttributes, type CSSProperties, type ReactNode, type KeyboardEvent } from "react";
import type { Resource } from "../lib/hooks";

export type Tone = "neutral" | "good" | "warn" | "bad" | "info";

export function Page({ title, intro, actions, children }: { title: string; intro?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="page" aria-labelledby="page-title">
      <header className="page-head">
        <div>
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
    <div className={"card " + className}>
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
    <div className={`stat tone-${tone}`}>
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

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden="true" /> {label}…
    </div>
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
  const key = (e: KeyboardEvent, i: number) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = (i + step + tabs.length) % tabs.length;
    onChange(tabs[next].id);
    refs.current[next]?.focus();
  };
  return (
    <div className="tabs" role="tablist" aria-label={label}>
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

export function List({ items }: { items: ReactNode[] }) {
  return items.length ? <ul className="list">{items.map((item, i) => <li key={i}>{item}</li>)}</ul> : null;
}

/** States whether figures are recorded, forecast or simulated, so the three are never confused. */
export function Kind({ kind }: { kind: "observed" | "forecast" | "simulated" | "recommendation" | "synthetic" }) {
  const label = { observed: "Recorded", forecast: "Forecast", simulated: "Simulated", recommendation: "Recommendation", synthetic: "Synthetic demo data" }[kind];
  const tone: Tone = { observed: "good", forecast: "info", simulated: "warn", recommendation: "neutral", synthetic: "warn" }[kind] as Tone;
  return <Badge tone={tone}>{label}</Badge>;
}

/** An answer's text. The server marks names in bold with **…**; those become <strong>, everything else stays plain text (never HTML). */
export function AnswerText({ text, className = "reply", style }: { text: string; className?: string; style?: CSSProperties }) {
  const parts = text.split(/\*\*([^*\n]+)\*\*/g);
  return <div className={className} style={style}>{parts.map((p, i) => (i % 2 ? <strong key={i}>{p}</strong> : p))}</div>;
}
