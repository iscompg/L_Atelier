/** Small SVG charts with no chart library. Each has a text alternative for screen readers. */
export function Bars({ rows, format = String, label }: { rows: { label: string; value: number; hint?: string }[]; format?: (n: number) => string; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <figure className="bars" aria-label={label}>
      {rows.map((r) => (
        <div className="bar-row" key={r.label} title={r.hint}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${(100 * Math.max(0, r.value)) / max}%` }} /></span>
          <span className="bar-value">{format(r.value)}</span>
        </div>
      ))}
    </figure>
  );
}

export interface Point { x: string; y: number | null; low?: number | null; high?: number | null }
/** Lines over dates or steps. A null value leaves a gap: a day without records is not a zero. */
export function Lines({ series, label, height = 220, yLabel }: { series: { name: string; points: Point[]; tone: "a" | "b" }[]; label: string; height?: number; yLabel?: string }) {
  const xs = [...new Set(series.flatMap((s) => s.points.map((p) => p.x)))].sort();
  const values = series.flatMap((s) => s.points.flatMap((p) => [p.y, p.low, p.high])).filter((v): v is number => typeof v === "number");
  if (!xs.length || !values.length) return null;
  const W = 640, H = height, L = 44, B = 24, T = 10;
  const top = Math.max(...values, 1) * 1.08, bottom = Math.min(0, ...values);
  const x = (v: string) => L + (xs.length === 1 ? (W - L) / 2 : ((W - L - 8) * xs.indexOf(v)) / (xs.length - 1));
  const y = (v: number) => T + (H - T - B) * (1 - (v - bottom) / (top - bottom || 1));
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => bottom + f * (top - bottom));
  return (
    <figure className="lines">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} preserveAspectRatio="none">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={L} x2={W} y1={y(t)} y2={y(t)} className="grid-line" />
            <text x={L - 6} y={y(t) + 4} textAnchor="end" className="axis">{Math.round(t)}</text>
          </g>
        ))}
        {[xs[0], xs[Math.floor(xs.length / 2)], xs[xs.length - 1]].map((v, i) => (
          <text key={i} x={x(v)} y={H - 6} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="axis">{v.length > 10 ? v.slice(5, 10) : v}</text>
        ))}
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
              <path d={segments.join(" ")} className="line" />
              {s.points.length < 40 && s.points.map((p) => p.y !== null && <circle key={p.x} cx={x(p.x)} cy={y(p.y)} r={3} className="dot" />)}
            </g>
          );
        })}
      </svg>
      <figcaption className="legend">
        {series.map((s) => <span key={s.name} className={`key series-${s.tone}`}>{s.name}</span>)}
        {yLabel && <span className="muted"> · {yLabel}</span>}
      </figcaption>
    </figure>
  );
}
