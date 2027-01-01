/* How an answer is laid out: a short summary, cards, ranked issues, compact tables or a comparison. The server writes every word and figure. */
import type { S } from "../api/client";
import { num } from "../lib/format";
import { Versus } from "./charts";
import { AnswerText, Badge, List, Stat } from "./ui";

export type Layout = S["Layout"];

/** The layout as plain text, for copying. */
export function plainLayout(l: Layout) {
  return [l.lead, l.tiles.map((t) => `${t.label}: ${t.value}${t.hint ? ` (${t.hint})` : ""}`).join("\n"),
    l.issues.map((i, n) => `${n + 1}. ${i.title}: ${i.text} ${i.action}`.trim()).join("\n"),
    ...l.tables.map((t) => [t.title, ...t.rows.map((r) => "- " + r.map((cell, i) => (i ? `${t.columns[i]}: ${cell}` : cell)).join(", "))].join("\n")),
    l.comparison.map((m) => `${m.label}: ${m.before ?? "–"} → ${m.after ?? "–"}`).join("\n"), l.points.join("\n"), l.actions.join("\n")].filter(Boolean).join("\n\n");
}

function Table({ table: t }: { table: Layout["tables"][number] }) {
  return (
    <section className="answer-block" aria-label={t.title}>
      <h3 className="answer-head">{t.title}</h3>
      <div className="table-wrap compact">
        <table>
          <thead><tr>{t.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>{t.rows.map((r, i) => <tr key={i}>{r.map((cell, j) => <td key={j} data-label={t.columns[j]}>{j ? cell : <strong>{cell}</strong>}</td>)}</tr>)}</tbody>
        </table>
      </div>
      {t.note && <p className="muted answer-note">{t.note}</p>}
    </section>
  );
}

function Block({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return title ? <section className="answer-block" aria-label={title}><h3 className="answer-head">{title}</h3><List items={items} /></section>
    : <div className="muted answer-note">{items.map((x) => <p key={x}>{x}</p>)}</div>;
}

const minutes = (n: number) => `${num(n, 0)} min`, whole = (n: number) => num(n, 0);

export function AnswerLayout({ layout: l }: { layout: Layout }) {
  return (
    <div className="laid-out">
      <AnswerText className="reply md spoken" text={l.lead} />
      {l.tiles.length > 0 && <div className="kpis answer-tiles">{l.tiles.map((t) => <Stat key={t.label} label={t.label} value={t.value} hint={t.hint} tone={t.tone} />)}</div>}
      {l.issues.length > 0 && (
        <section className="answer-block" aria-label={l.issues_title}>
          <h3 className="answer-head">{l.issues_title}</h3>
          <ol className="issues">
            {l.issues.map((i, n) => (
              <li key={n} className={i.urgent ? "urgent" : undefined}>
                <div className="issue-head"><strong>{i.title}</strong><Badge tone={i.urgent ? "bad" : "neutral"}>{i.label}</Badge></div>
                <p>{i.text}{i.action && <> <span className="issue-do">{i.action}</span></>}</p>
              </li>
            ))}
          </ol>
        </section>
      )}
      {l.tables.map((t) => <Table key={t.title} table={t} />)}
      {l.comparison.length > 0 && (
        <section className="answer-block" aria-label={l.comparison_title}>
          <h3 className="answer-head">{l.comparison_title}</h3>
          <Versus names={[l.names[0], l.names[1]]} label={`${l.names[0]} / ${l.names[1]}`} rows={l.comparison.map((m) => ({ label: m.label, a: m.before, b: m.after, format: m.minutes ? minutes : whole }))} />
        </section>
      )}
      <Block title={l.points_title} items={l.points} />
      <Block title={l.actions_title} items={l.actions} />
    </div>
  );
}
