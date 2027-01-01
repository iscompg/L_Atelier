import type { ReactNode } from "react";
import { useCount } from "../lib/motion";

/** Small gauges. The figure and its label are text; the drawing only repeats them. */
export function Dial({ value, total, label, tone }: { value: number; total: number; label: string; tone: "sky" | "butter" | "plain" | "ember" }) {
  const share = total ? (100 * value) / total : 0;
  return (
    <div className="dial">
      <strong>{Math.round(useCount(value))}</strong>
      <svg viewBox="0 0 100 100" aria-hidden="true">
        {Array.from({ length: 12 }, (_, i) => <line key={i} x1="50" y1="3" x2="50" y2="8" className="tickmark" transform={`rotate(${i * 30} 50 50)`} />)}
        <circle cx="50" cy="50" r="36" className="dial-face" />
        <circle cx="50" cy="50" r="17" pathLength={100} className={`dial-slice ${tone}`} strokeDasharray={`${share} 100`} transform="rotate(-90 50 50)" />
      </svg>
      <span>{label}</span>
    </div>
  );
}

/** A half circle that fills from left to right. */
export function Arc({ value, total, children }: { value: number; total: number; children: ReactNode }) {
  const share = total ? Math.min(100, (100 * value) / total) : 0;
  return (
    <div className="arc">
      <svg viewBox="0 0 200 108" aria-hidden="true">
        <path d="M14 100 A86 86 0 0 1 186 100" className="arc-track" pathLength={100} />
        <path d="M14 100 A86 86 0 0 1 186 100" className={"arc-fill" + (share >= 100 ? " full" : "")} pathLength={100} strokeDasharray={`${share} 100`} />
      </svg>
      <div className="arc-text">{children}</div>
    </div>
  );
}

export function Count({ value, format = (n) => String(Math.round(n)) }: { value: number; format?: (n: number) => string }) {
  return <>{format(useCount(value))}</>;
}

/** Upright bars for a few days. Every bar carries its figure as text. */
export function Columns({ rows, label, picked, onPick }: { rows: { label: string; value: number; now?: boolean }[]; label: string; picked?: number | null; onPick?: (i: number) => void }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="columns" aria-label={label}>
      {rows.map((r, i) => (
        <li key={r.label + i} className={[r.now && "now", picked === i && "picked"].filter(Boolean).join(" ") || undefined}>
          {onPick && <button type="button" className="column-pick" aria-pressed={picked === i} aria-label={`${r.label}: ${r.value}. Show this day`} onClick={() => onPick(i)} />}
          <span className="column-value">{r.value}</span>
          <span className="column-room"><span className="column" style={{ height: `${Math.max(3, (100 * r.value) / max)}%`, animationDelay: `${i * 45}ms` }} /></span>
          <span className="column-label">{r.label}</span>
        </li>
      ))}
    </ul>
  );
}
