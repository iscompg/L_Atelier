import { useEffect, useRef, useState, type PointerEvent } from "react";

/** Small SVG charts with no chart library. Each has a text alternative for screen readers, and every value can be read without the colour. */
export function Bars({ rows, format = String, label, max: top }: { rows: { label: string; value: number; hint?: string }[]; format?: (n: number) => string; label: string; max?: number }) {
  const max = top ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <figure className="bars" aria-label={label}>
      {rows.map((r) => (
        <div className="bar-row" key={r.label} title={r.hint ?? `${r.label}: ${format(r.value)}`}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${Math.min(100, (100 * Math.max(0, r.value)) / max)}%` }} /></span>
          <span className="bar-value">{format(r.value)}</span>
        </div>
      ))}
    </figure>
  );
}

/** One measure per row, before and after. Each row has its own scale, because the measures have different units. */
export function Versus({ rows, names, label }: { rows: { label: string; a: number | null; b: number | null; format?: (n: number) => string }[]; names: [string, string]; label: string }) {
  const bar = (v: number | null, max: number, tone: "a" | "b", text: string, name: string) => (
    <div className="bar-row pair" title={`${name}: ${text}`}>
      <span className="bar-track"><span className={`bar-fill fill-${tone}`} style={{ width: `${v === null ? 0 : (100 * Math.max(0, v)) / max}%` }} /></span>
      <span className="bar-value">{text}</span>
    </div>
  );
  return (
    <figure className="bars versus" aria-label={label}>
      <figcaption className="legend"><span className="key series-a">{names[0]}</span><span className="key series-b">{names[1]}</span></figcaption>
      <div className="versus-grid">
        {rows.map((r) => {
          const max = Math.max(r.a ?? 0, r.b ?? 0, 1e-9), show = (v: number | null) => (v === null ? "n/a" : (r.format ?? String)(v));
          return <div key={r.label} className="versus-row"><strong>{r.label}</strong>{bar(r.a, max, "a", show(r.a), names[0])}{bar(r.b, max, "b", show(r.b), names[1])}</div>;
        })}
      </div>
    </figure>
  );
}

export interface Point { x: string; y: number | null; low?: number | null; high?: number | null }
const compare = (a: string, b: string) => (a !== "" && b !== "" && !Number.isNaN(Number(a)) && !Number.isNaN(Number(b)) ? Number(a) - Number(b) : a.localeCompare(b));
const tick = (n: number) => (Math.abs(n) >= 100_000 ? `${+(n / 100_000).toFixed(1)}L` : Math.abs(n) >= 1000 ? `${+(n / 1000).toFixed(1)}k` : String(+n.toFixed(1)));
/** Round steps, so an axis reads 0, 5, 10 and never 0, 3.2, 6.5. */
function scale(max: number) {
  const raw = max / 4 || 1, power = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw)!;
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

/** Where a step belongs on the axis: a minute or a date by its value, so equal distances mean equal time; anything else by its place in the list. */
export function places(xs: string[]) {
  const value = xs.every((v) => v !== "" && !Number.isNaN(Number(v))) ? xs.map(Number) : xs.every((v) => /^\d{4}-\d\d-\d\d$/.test(v)) ? xs.map((v) => Date.parse(v)) : xs.map((_, i) => i);
  const first = value[0], width = value.at(-1)! - first;
  return value.map((v) => (width ? (v - first) / width : 0.5));
}
const nearest = (at: number[], to: number) => at.reduce((best, v, i) => (Math.abs(v - to) < Math.abs(at[best] - to) ? i : best), 0);

/** Lines over dates or steps, with the values under the pointer. A null value leaves a gap: a day without records is not a zero. */
export function Lines({ series: given, label, height = 230, yLabel, xLabel = (v) => (v.length > 10 ? v.slice(5, 10) : v) }:
  { series: { name: string; points: Point[]; tone: "a" | "b" }[]; label: string; height?: number; yLabel?: string; xLabel?: (x: string) => string }) {
  const series = given.map((s) => ({ ...s, points: [...s.points].sort((a, b) => compare(a.x, b.x)) }));
  const box = useRef<HTMLElement>(null);
  const [W, setW] = useState(640);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([e]) => setW(Math.max(260, Math.round(e.contentRect.width))));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  const xs = [...new Set(series.flatMap((s) => s.points.map((p) => p.x)))].sort(compare);
  const values = series.flatMap((s) => s.points.flatMap((p) => [p.y, p.low, p.high])).filter((v): v is number => typeof v === "number");
  if (!xs.length || !values.length) return null;
  const H = height, L = 44, R = 10, B = 24, T = 10;
  const ticks = scale(Math.max(...values, 1)), top = ticks.at(-1)!;
  const at01 = places(xs), x = (v: string) => L + (W - L - R) * at01[xs.indexOf(v)];
  const y = (v: number) => T + (H - T - B) * (1 - v / top);
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - r.left) / (r.width || 1)) * W;
    setAt(nearest(at01, (px - L) / (W - L - R)));
  };
  const picked = at === null ? null : xs[at];
  return (
    <figure className="lines" ref={box}>
      {(series.length > 1 || yLabel) && <figcaption className="legend">
        {series.length > 1 && series.map((s) => <span key={s.name} className={`key series-${s.tone}`}>{s.name}</span>)}
        {yLabel && <span className="muted">{yLabel}</span>}
      </figcaption>}
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setAt(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W - R} y1={y(t)} y2={y(t)} className="grid-line" />
            <text x={L - 8} y={y(t) + 4} textAnchor="end" className="axis">{tick(t)}</text>
          </g>
        ))}
        {[...new Set([0, nearest(at01, 0.5), xs.length - 1])].map((i, n, all) => (
          <text key={i} x={x(xs[i])} y={H - 6} textAnchor={n === 0 && all.length > 1 ? "start" : n === all.length - 1 && all.length > 1 ? "end" : "middle"} className="axis">{xLabel(xs[i])}</text>
        ))}
        {picked !== null && <line x1={0} x2={0} y1={T} y2={H - B} className="crosshair" style={{ transform: `translateX(${x(picked)}px)` }} />}
        {series.map((s) => {
          const segments: string[] = [];
          let open = false;
          for (const p of s.points) {
            if (p.y === null) { open = false; continue; }
            segments.push(`${open ? "L" : "M"}${x(p.x).toFixed(1)},${y(p.y).toFixed(1)}`);
            open = true;
          }
          return (
            <g key={s.name} className={`series-${s.tone}`}>
              {s.points.map((p) => typeof p.low === "number" && typeof p.high === "number" && (
                <line key={"r" + p.x} x1={x(p.x)} x2={x(p.x)} y1={y(p.low)} y2={y(p.high)} className="band" />
              ))}
              <path d={segments.join(" ")} className="line" pathLength={1} />
              {s.tone === "a" && s.points.length > 1 && s.points.every((p) => p.y !== null) && <path d={`${segments.join(" ")} L${x(s.points.at(-1)!.x).toFixed(1)},${y(0)} L${x(s.points[0].x).toFixed(1)},${y(0)} Z`} className="area" fill="var(--series-a)" fillOpacity=".09" />}
              {s.points.map((p, i) => p.y !== null && (s.points.length <= 16 || p.x === picked || (s.points[i - 1]?.y ?? null) === null && (s.points[i + 1]?.y ?? null) === null) && <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r={p.x === picked ? 5 : 4} className="dot" />)}
            </g>
          );
        })}
      </svg>
      {picked !== null && (
        <div className="tip" style={x(picked) > W / 2 ? { right: `${100 - (100 * x(picked)) / W + 2}%` } : { left: `${(100 * x(picked)) / W + 2}%` }}>
          <strong>{xLabel(picked)}</strong>
          {series.map((s) => {
            const p = s.points.find((q) => q.x === picked);
            return p && p.y !== null ? <span key={s.name} className={`key series-${s.tone}`}>{s.name}: {+p.y.toFixed(1)}{typeof p.low === "number" && typeof p.high === "number" ? ` (${+p.low.toFixed(1)}–${+p.high.toFixed(1)})` : ""}</span> : null;
          })}
        </div>
      )}
    </figure>
  );
}
