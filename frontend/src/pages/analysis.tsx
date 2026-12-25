/* Parts shared by Try a Scenario, the Restaurant Simulator and Kitchen Order Planning. */
import { useState, type ReactNode } from "react";
import { api, type S } from "../api/client";
import { Versus } from "../components/charts";
import { DataTable } from "../components/table";
import { Badge, Button, Field, Kind, List, Notice, type Tone } from "../components/ui";
import { num, words } from "../lib/format";
import { useAction, useResource } from "../lib/hooks";

export type Snapshot = S["SnapshotView"];
export type Analysis = S["Analysis"];
export type Question = S["Question-Output"];
export type Spread = S["Spread"] | null | undefined;
export type Policy = Question["current_policy"];
export type Preset = Question["preset"];
export type Summary = Record<string, Spread>;

/** Practical names for the ways of choosing the next order. The technical names are in docs/client-experience.md. */
export const POLICIES: Record<Policy, string> = {
  fifo: "First come, first served", feasible_first: "Oldest order that can start now", collaborative: "Start as many orders as possible",
  collaborative_protect_stock: "Protect stock", replanning: "Re-plan after every order",
};
export const HOW: Record<Policy, string> = {
  fifo: "Orders start strictly in the order they arrived. One order that must wait can hold up the ones behind it.",
  feasible_first: "The oldest order whose station and ingredients are free starts first. Others may pass an order that has to wait.",
  collaborative: "At every free moment, the largest number of orders that fit together is started.",
  collaborative_protect_stock: "Only orders that keep every ingredient at or above its reorder level are started.",
  replanning: "The whole queue is planned again after every change, to shorten waiting. Short orders tend to go first, so a long one can wait longer.",
};
const MEASURES: Record<string, string> = {
  completed: "Orders finished", throughput_per_hour: "Finished per hour", mean_wait: "Average wait (min)", p90_wait: "9 of 10 orders wait less than (min)",
  max_wait: "Longest wait (min)", mean_completion: "From order to finished (min)", waiting_at_end: "Still waiting at the end", blocked_at_end: "Unable to start at the end",
  shortage_ingredients: "Ingredients that ran short", below_reorder: "Ingredients below reorder level", kitchen_utilization: "Kitchen in use (%)", hard_violations: "Limits broken",
};
const EFFECT: Record<string, Tone> = { better: "good", worse: "bad", unclear: "warn", same: "neutral", neutral: "neutral" };
const spread = (v: Spread) => (v == null ? "n/a" : num(v.mean) + (v.sd ? ` ± ${num(v.sd)}` : ""));
export const seeds = (n: number) => Array.from({ length: Math.max(1, Math.min(10, n || 1)) }, (_, i) => i + 1);
export const signed = (n: number) => (n > 0 ? "+" : "") + num(n);
export const policyName = (p: string) => POLICIES[p as Policy] ?? words(p);
export const mean = (s: Summary, key: string) => s[key]?.mean ?? null;
/** The assumed ordinary rate, the same as NORMAL_RATE on the server. It is an assumption, not a record. */
export const ORDINARY = 10;
export const PERIODS: [number, string][] = [[60, "1 hour"], [120, "2 hours"], [180, "3 hours"], [240, "4 hours"], [480, "A whole day (8 hours)"]];
export const period = (m: number) => PERIODS.find(([v]) => v === m)?.[1].toLowerCase() ?? `${m} minutes`;

export function useSnapshot() {
  return useResource("snapshot", () => api<Snapshot>("/simulation/snapshot"));
}
/** Roles with fewer people available now than the minimum the restaurant set. */
export const shortRoles = (snap?: Snapshot) => (snap?.staffing ?? []).map((s) => ({ role: String(s.role), available: Number(s.available), minimum: Number(s.minimum ?? 0) })).filter((s) => s.available < s.minimum);
export const readable = (s: { role: string; available: number; minimum: number }) => `${s.role}: ${s.available} available, minimum ${s.minimum}`;

/** Labels every simulated result carries: that it is simulated, what it was for, and whether the records changed since. */
export function ResultHead({ scenario, fingerprint, snapshot }: { scenario: string; fingerprint: string; snapshot?: Snapshot }) {
  return (
    <>
      <div className="row"><Kind kind="simulated" /><span className="muted">{scenario}</span></div>
      {snapshot && snapshot.fingerprint !== fingerprint && <Notice tone="warn">The restaurant's records have changed since this run. Run it again before relying on it.</Notice>}
    </>
  );
}

const some = (n: number, one: string) => `${num(Math.abs(n), Math.abs(n) < 10 ? 1 : 0)} ${one}`;
/** What a change means, in words. Only for differences the comparison calls clear. */
function gain(d: S["Difference"]): string | null {
  if (d.effect !== "better" && d.effect !== "worse") return null;
  switch (d.measure) {
    case "completed": return `about ${some(d.change, d.change > 0 ? "more orders finished" : "fewer orders finished")}`;
    case "mean_wait": return `an average wait about ${some(d.change, d.change > 0 ? "minutes longer" : "minutes shorter")}`;
    case "max_wait": return `the longest wait about ${some(d.change, d.change > 0 ? "minutes longer" : "minutes shorter")}`;
    case "below_reorder": return `${some(d.change, d.change > 0 ? "more ingredients below the reorder level" : "fewer ingredients below the reorder level")}`;
    default: return null;
  }
}
export const gains = (rows: S["Difference"][], effect: "better" | "worse") => rows.filter((d) => d.effect === effect).map(gain).filter((x): x is string => !!x);
const listed = (x: string[]) => (x.length < 2 ? x.join("") : `${x.slice(0, -1).join(", ")} and ${x.at(-1)}`);

/** The recommendation in one or two sentences. It repeats what the comparison found and never adds a figure of its own. */
export function Advice({ result, titles }: { result: Analysis; titles: Record<string, string> }) {
  const a = result.recommendation, pick = result.candidates.find((c) => c.key === a.candidate);
  const rows = a.confirmation.length ? a.confirmation : pick?.differences ?? [], better = gains(rows, "better"), worse = gains(rows, "worse");
  const extra = result.candidates.find((c) => c.key === a.with_resources);
  return (
    <div className="stack">
      {a.status === "recommended" && pick && <Notice tone="good" title={`Suggested: ${titles[pick.key] ?? pick.title}.`}>{better.length > 0 && <>In the simulation this gave {listed(better)}.</>}{worse.length > 0 && <> The price: {listed(worse)}.</>}</Notice>}
      {a.status === "keep_current" && <Notice tone="info" title="Keep working as you do now.">Changing the order of work did not clearly help in this simulation.</Notice>}
      {a.status === "human_review" && (pick
        ? <Notice tone="warn" title={`${titles[pick.key] ?? pick.title} looks better, but check your team first.`}>{better.length > 0 && <>In the simulation it gave {listed(better)}. </>}No minimum team is set, so L'Atelier cannot tell whether enough people are there. <a href="#/operations">Set a minimum team</a>.</Notice>
        : <Notice tone="warn" title="A person needs to decide.">{a.reason}</Notice>)}
      {extra && <p style={{ margin: 0 }}>With something you don't have now ({extra.needs_resources.join("; ")}), <strong>{titles[extra.key] ?? extra.title}</strong> did better still.</p>}
      <p className="muted" style={{ margin: 0 }}>Simulated on a copy of your records, not observed in your restaurant. Nothing changes by itself.</p>
    </div>
  );
}

export function Differences({ rows }: { rows: S["Difference"][] }) {
  return (
    <DataTable rows={rows} rowKey={(d) => d.measure} caption="Differences" columns={[
      { key: "label", label: "Measure", value: (d) => MEASURES[d.measure] ?? d.label },
      { key: "change", label: "Change", align: "right", render: (d) => signed(d.change) },
      { key: "interval", label: "95% interval", align: "right", value: (d) => d.low, render: (d) => `${signed(d.low)} to ${signed(d.high)}` },
      { key: "effect", label: "Effect", render: (d) => <Badge tone={EFFECT[d.effect]}>{words(d.effect)}</Badge> },
    ]} />
  );
}

/** Every measure for every alternative, with its spread. The table behind the pictures. */
export function Compare({ candidates }: { candidates: { key: string; title: string; summary: Summary }[] }) {
  const rows = Object.entries(MEASURES).filter(([k]) => candidates.some((c) => k in c.summary));
  return (
    <div className="table-wrap">
      <table>
        <caption className="sr-only">Average and spread for each alternative</caption>
        <thead><tr><th scope="col">Measure</th>{candidates.map((c) => <th scope="col" key={c.key} className="num">{c.title}</th>)}</tr></thead>
        <tbody>
          {rows.map(([k, label]) => (
            <tr key={k}><th scope="row">{label}</th>{candidates.map((c) => <td key={c.key} data-label={c.title} className="num">{spread(c.summary[k])}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const whole = (n: number) => num(n, 0), mins = (n: number) => `${num(n, 0)} min`, percent = (n: number) => `${num(n, 0)}%`;
/** Two situations side by side on the measures an owner asks about. */
export function SideBySide({ a, b, names }: { a: Summary; b: Summary; names: [string, string] }) {
  const row = (label: string, key: string, format: (n: number) => string) => ({ label, a: mean(a, key), b: mean(b, key), format });
  return <Versus names={names} label={`${names[0]} compared with ${names[1]}`} rows={[
    row("Orders finished", "completed", whole), row("Average wait before an order starts", "mean_wait", mins),
    row("Orders still waiting at the end", "waiting_at_end", whole), row("Kitchen in use", "kitchen_utilization", percent),
  ].filter((r) => r.a !== null || r.b !== null)} />;
}

export function Assumptions({ items, notes }: { items: S["Assumption"][]; notes: ReactNode[] }) {
  return (
    <>
      <DataTable rows={items} rowKey={(a) => a.name + a.value} caption="Assumptions" empty="No assumptions beyond your records."
        columns={[{ key: "name", label: "What" }, { key: "value", label: "Value" }, { key: "origin", label: "From", value: (a) => (a.origin === "recorded" ? "Your records" : "Assumed") }]} />
      <List items={notes} />
    </>
  );
}

export function SubmitReview({ result, options, titles }: { result: Analysis; options: string[]; titles: Record<string, string> }) {
  const first = options.includes(result.recommendation.candidate ?? "") ? result.recommendation.candidate! : options[0];
  const [pick, setPick] = useState(first);
  const [sent, setSent] = useState<string | null>(null);
  const send = useAction(async () => {
    const made = await api<{ proposal: number }>("/monitor/what-if", {
      method: "POST", body: { question: result.question, candidate: pick, fingerprint: result.fingerprint }, timeoutMs: 60_000,
    });
    setSent(`Suggestion ${made.proposal} is waiting for a decision.`);
  });
  if (!options.length) return <Notice tone="info">No alternative could work within your recorded limits, so there is nothing to send.</Notice>;
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>Someone with permission then approves or rejects it under Alerts & Approvals. Approval records the decision and changes nothing in the restaurant.</p>
      <div className="form">
        <Field label="What to suggest">
          <select value={pick} onChange={(e) => { setPick(e.target.value); setSent(null); }}>
            {options.map((k) => <option key={k} value={k}>{titles[k] ?? k}</option>)}
          </select>
        </Field>
        <Button variant="primary" busy={send.busy} disabled={!!sent} onClick={() => void send.go()}>Send for approval</Button>
      </div>
      {send.error && <Notice tone="bad">{send.error}</Notice>}
      {sent && <Notice tone="good">{sent} <a href="#/operations">Open Alerts & Approvals</a></Notice>}
    </div>
  );
}

export function NumberField({ label, value, min, max, step, hint, onChange }: { label: string; value: number | string; min: number; max: number; step?: number | "any"; hint?: string; onChange: (v: string) => void }) {
  return <Field label={label} hint={hint}><input type="number" inputMode="decimal" min={min} max={max} step={step} value={value} onChange={(e) => onChange(e.target.value)} /></Field>;
}
export function PeriodField({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return <Field label="For how long?"><select value={value} onChange={(e) => onChange(Number(e.target.value))}>{PERIODS.map(([m, t]) => <option key={m} value={m}>{t}</option>)}</select></Field>;
}
export function PracticeField({ value, onChange }: { value: Policy; onChange: (p: Policy) => void }) {
  return (
    <Field label="How the kitchen chooses the next order today" hint={HOW[value]}>
      <select value={value} onChange={(e) => onChange(e.target.value as Policy)}>{(Object.keys(POLICIES) as Policy[]).map((k) => <option key={k} value={k}>{POLICIES[k]}</option>)}</select>
    </Field>
  );
}
export function RunsField({ value, min = 1, onChange }: { value: number; min?: number; onChange: (n: number) => void }) {
  return <NumberField label="Number of simulated runs" hint="Each run draws different order times (random seeds). More runs give a steadier average." min={min} max={10} value={value} onChange={(v) => onChange(Number(v))} />;
}
