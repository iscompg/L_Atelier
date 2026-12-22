import { useState, type ReactNode } from "react";
import { api, type S } from "../api/client";
import { Bars, Lines } from "../components/charts";
import { DataTable } from "../components/table";
import { Async, Badge, Button, Card, Empty, Field, Grid, Kind, List, Notice, Page, Tabs, type Tone } from "../components/ui";
import { dateTime, num, words } from "../lib/format";
import { useAction, useResource } from "../lib/hooks";
import { useKept } from "../lib/memo";

export default function Planning({ route }: { route: string }) {
  if (route === "what-if") return <WhatIf />;
  if (route === "twin") return <Twin />;
  return <Scheduling />;
}

type Snapshot = S["SnapshotView"];
type Analysis = S["Analysis"];
type Question = S["Question-Output"];
type Spread = S["Spread"] | null | undefined;
type Policy = Question["current_policy"];
type Preset = Question["preset"];

const POLICIES: Record<Policy, string> = {
  fifo: "Strictly by arrival (FIFO)", feasible_first: "Oldest order that fits", collaborative: "As many orders as possible",
  collaborative_protect_stock: "Protect stock", replanning: "Replanning (search)",
};
const MEASURES: Record<string, string> = {
  completed: "Completed orders", throughput_per_hour: "Completed per hour", mean_wait: "Mean wait (min)", p90_wait: "90th percentile wait (min)",
  max_wait: "Longest wait (min)", mean_completion: "Mean completion (min)", waiting_at_end: "Still waiting at end", blocked_at_end: "Blocked at end",
  shortage_ingredients: "Short ingredients", below_reorder: "Below reorder level", kitchen_utilization: "Kitchen use %", hard_violations: "Hard limits broken",
  fallback_decisions: "Replanning fallbacks",
};
const EFFECT: Record<string, Tone> = { better: "good", worse: "bad", unclear: "warn", same: "neutral", neutral: "neutral" };
const spread = (v: Spread) => (v == null ? "n/a" : num(v.mean) + (v.sd ? ` ± ${num(v.sd)}` : ""));
const seeds = (n: number) => Array.from({ length: Math.max(1, Math.min(10, n || 1)) }, (_, i) => i + 1);
const signed = (n: number) => (n > 0 ? "+" : "") + num(n);
const policyName = (p: string) => POLICIES[p as Policy] ?? words(p);

/** The exact scenario behind a result, read from the result and never from the form, which may have changed since. */
function evaluated(q: Question) {
  const rate = q.scenario.arrivals_per_hour ? `, ${num(q.scenario.arrivals_per_hour)} orders an hour` : "";
  return `${words(q.preset)}${rate}, ${q.scenario.minutes} minutes, ${q.seeds.length} random seeds, current practice ${POLICIES[q.current_policy]}`;
}

function useSnapshot() {
  return useResource("snapshot", () => api<Snapshot>("/simulation/snapshot"));
}

/** Labels every simulated result carries: what it was for, that it is simulated, and whether the records changed since. */
function ResultBanner({ scenario, synthetic, fingerprint, snapshot }: { scenario: string; synthetic: boolean; fingerprint: string; snapshot?: Snapshot }) {
  return (
    <div className="stack" aria-live="polite">
      <div className="row"><Kind kind="simulated" /><strong>Results for:</strong> <span>{scenario}</span></div>
      {synthetic && <Notice tone="warn">This scenario uses assumed conditions, listed under assumptions. It is not a prediction of real trading.</Notice>}
      {snapshot && snapshot.fingerprint !== fingerprint && (
        <Notice tone="warn">The restaurant's records have changed since this run. Run it again before relying on it or sending it for review.</Notice>
      )}
    </div>
  );
}

function Advice({ result, titles }: { result: Analysis; titles: Record<string, string> }) {
  const a = result.recommendation;
  const name = a.candidate ? titles[a.candidate] ?? a.candidate : "";
  return (
    <Card title="What the simulation suggests" actions={<Kind kind="recommendation" />}>
      {a.status === "recommended" && <Notice tone="good" title={`Recommended in simulation: ${name}`}>{a.reason}</Notice>}
      {a.status === "human_review" && <Notice tone="bad" title="A person needs to decide">{a.reason}</Notice>}
      {a.status === "keep_current" && <Notice tone="info" title="Keep the current practice">{a.reason}</Notice>}
      {a.trade_offs.length > 0 && <p><strong>Gets worse:</strong> {a.trade_offs.join("; ")}.</p>}
      {a.with_resources && <p>With resources the restaurant does not have now, <strong>{titles[a.with_resources] ?? a.with_resources}</strong> did better in simulation.</p>}
      {a.confirmation.length > 0 && <details><summary>Check on separate seeds</summary><Differences rows={a.confirmation} /></details>}
      <p className="muted" style={{ marginBottom: 0 }}>
        Simulated from today's records, not observed in the restaurant. Preparation times are the menu's recorded minutes. Nothing changes until a person
        approves it, and approval only records the decision.
      </p>
    </Card>
  );
}

function Differences({ rows }: { rows: S["Difference"][] }) {
  return (
    <DataTable rows={rows} rowKey={(d) => d.measure} caption="Differences from no change" columns={[
      { key: "label", label: "Measure" },
      { key: "change", label: "Change", align: "right", render: (d) => signed(d.change) },
      { key: "interval", label: "95% interval", align: "right", value: (d) => d.low, render: (d) => `${signed(d.low)} to ${signed(d.high)}` },
      { key: "effect", label: "Effect", render: (d) => <Badge tone={EFFECT[d.effect]}>{words(d.effect)}</Badge> },
    ]} />
  );
}

function Compare({ candidates }: { candidates: { key: string; title: string; summary: Record<string, Spread> }[] }) {
  const rows = Object.entries(MEASURES).filter(([k]) => candidates.some((c) => k in c.summary));
  return (
    <div className="table-wrap">
      <table>
        <caption className="sr-only">Mean and standard deviation for each alternative</caption>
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

function Assumptions({ items, notes }: { items: S["Assumption"][]; notes: ReactNode[] }) {
  return (
    <>
      <DataTable rows={items} rowKey={(a) => a.name} caption="Assumptions" empty="No assumptions beyond the recorded state."
        columns={[{ key: "name", label: "What" }, { key: "value", label: "Value" }, { key: "origin", label: "From" }]} />
      <List items={notes} />
    </>
  );
}

function SubmitReview({ result, options, titles }: { result: Analysis; options: string[]; titles: Record<string, string> }) {
  const first = options.includes(result.recommendation.candidate ?? "") ? result.recommendation.candidate! : options[0];
  const [pick, setPick] = useState(first);
  const [sent, setSent] = useState<string | null>(null);
  const send = useAction(async () => {
    const made = await api<{ proposal: number }>("/monitor/what-if", {
      method: "POST", body: { question: result.question, candidate: pick, fingerprint: result.fingerprint }, timeoutMs: 60_000,
    });
    setSent(`Proposal ${made.proposal} is waiting under Alerts & Approvals → Review and Approve.`);
  });
  if (!options.length) return <Notice tone="info">Every alternative breaks a recorded limit, so there is nothing to send.</Notice>;
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>A reviewer decides under Alerts & Approvals → Review and Approve. Approval records the decision and changes nothing in the restaurant.</p>
      <div className="form">
        <Field label="Alternative to review">
          <select value={pick} onChange={(e) => { setPick(e.target.value); setSent(null); }}>
            {options.map((k) => <option key={k} value={k}>{titles[k] ?? k}</option>)}
          </select>
        </Field>
        <Button variant="primary" busy={send.busy} disabled={!!sent} onClick={() => void send.go()}>Submit for human review</Button>
      </div>
      <p style={{ margin: 0 }}>This sends <strong>{titles[pick] ?? pick}</strong>, evaluated for {evaluated(result.question)}.</p>
      {send.error && <Notice tone="bad">{send.error}</Notice>}
      {sent && <Notice tone="good">{sent}</Notice>}
    </div>
  );
}

function PresetField({ snapshot, value, onChange }: { snapshot: Snapshot; value: string; onChange: (p: Preset) => void }) {
  return (
    <Field label="Scenario" wide hint={snapshot.presets[value]}>
      <select value={value} onChange={(e) => onChange(e.target.value as Preset)}>
        {Object.keys(snapshot.presets).map((p) => <option key={p} value={p}>{words(p)}</option>)}
      </select>
    </Field>
  );
}

function NumberField({ label, value, min, max, step, hint, onChange }: { label: string; value: number | string; min: number; max: number; step?: number | "any"; hint?: string; onChange: (v: string) => void }) {
  return <Field label={label} hint={hint}><input type="number" inputMode="decimal" min={min} max={max} step={step} value={value} onChange={(e) => onChange(e.target.value)} /></Field>;
}

/* What-if: alternatives, including assumed resources, compared with making no change. */

function WhatIf() {
  const snapshot = useSnapshot();
  const [form, setForm] = useKept("whatif.form", {
    message: "", preset: "current" as Preset, minutes: 120, seeds: 10, priority: "completed" as Question["priority"], current: "fifo" as Policy,
    delivery: "", station: "", cover: "", assist: false,
  });
  const [answer, setAnswer] = useKept<S["WhatIfAnswer"] | null>("whatif.answer", null);
  const [tab, setTab] = useKept<"compare" | "detail" | "assumptions" | "submit">("whatif.tab", "compare");
  const [picked, setPicked] = useState("");
  const run = useAction(async () => {
    const question = {
      preset: form.preset, scenario: { minutes: form.minutes }, current_policy: form.current, priority: form.priority, seeds: seeds(form.seeds),
      delivery_minutes: form.delivery === "" ? null : Number(form.delivery), cover_minutes: form.cover === "" ? null : Number(form.cover),
      extra_slots: form.station ? { [form.station]: 1 } : {},
    };
    setAnswer(null);
    setAnswer(await api<S["WhatIfAnswer"]>("/what-if/analyse", { method: "POST", body: { question, assist: form.assist, message: form.message.trim() || undefined }, timeoutMs: 120_000 }));
    setTab("compare");
    setPicked("");
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const result = answer?.analysis;
  const titles = Object.fromEntries((result?.candidates ?? []).map((c) => [c.key, c.title]));
  const chosen = result?.candidates.find((c) => c.key === (picked || result.candidates[1]?.key));
  return (
    <Page title="Try a Scenario" intro="Try alternatives on a copy of the current records and compares each with making no change. Nothing is carried out.">
      <Async res={snapshot} label="Reading the current records">
        {(snap) => (
          <Card title="Question">
            <form className="form" onSubmit={(e) => { e.preventDefault(); void run.go(); }}>
              <Field label="Question (optional)" wide hint="The scenario below is used unless the wording names one.">
                <input value={form.message} maxLength={1500} placeholder="What if we get 30 orders an hour and a delivery in 25 minutes?" onChange={(e) => set({ message: e.target.value })} />
              </Field>
              <PresetField snapshot={snap} value={form.preset} onChange={(preset) => set({ preset })} />
              <NumberField label="Minutes to simulate" min={10} max={720} step={10} value={form.minutes} onChange={(v) => set({ minutes: Number(v) })} />
              <NumberField label="Random seeds" min={1} max={10} value={form.seeds} onChange={(v) => set({ seeds: Number(v) })} />
              <Field label="Most important">
                <select value={form.priority} onChange={(e) => set({ priority: e.target.value as Question["priority"] })}>
                  <option value="completed">Orders completed</option><option value="waiting">Short waits</option><option value="stock">Keeping stock</option>
                </select>
              </Field>
              <Field label="How the kitchen chooses orders now">
                <select value={form.current} onChange={(e) => set({ current: e.target.value as Policy })}>{Object.entries(POLICIES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              </Field>
              <NumberField label="Delivery arrives after (min)" hint="Empty: the recorded lead time." min={0} max={720} value={form.delivery} onChange={(delivery) => set({ delivery })} />
              <Field label="One extra slot at">
                <select value={form.station} onChange={(e) => set({ station: e.target.value })}>
                  <option value="">None</option>{snap.stations.map((s) => String(s.station)).map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </Field>
              <NumberField label="Staff cover arrives after (min)" min={0} max={720} value={form.cover} onChange={(cover) => set({ cover })} />
              <label className="check"><input type="checkbox" checked={form.assist} onChange={(e) => set({ assist: e.target.checked })} />Let the local model choose the scenario when the wording is unclear</label>
              <Button variant="primary" type="submit" busy={run.busy}>Analyse</Button>
            </form>
            <p className="muted">Resources entered here are assumptions to test, not changes.</p>
            {run.busy && <p className="muted">Simulating the alternatives…</p>}
            {run.error && <Notice tone="bad">{run.error}</Notice>}
          </Card>
        )}
      </Async>
      {answer && !result && <Notice tone="info">{answer.reply}</Notice>}
      {answer && result && (
        <>
          <ResultBanner scenario={evaluated(result.question)} synthetic={result.synthetic} fingerprint={result.snapshot_fingerprint} snapshot={snapshot.data} />
          {answer.interpretation.length > 0 && <List items={answer.interpretation} />}
          <Advice result={result} titles={titles} />
          <Card>
            <Tabs label="Analysis detail" value={tab} onChange={setTab} tabs={[
              { id: "compare", label: "Side by side" }, { id: "detail", label: "Differences" }, { id: "assumptions", label: "Assumptions and limits" }, { id: "submit", label: "Send for review" },
            ]} />
            <div className="stack" style={{ marginTop: 12 }}>
              {tab === "compare" && (
                <>
                  <p className="muted" style={{ margin: 0 }}>Mean ± standard deviation over {result.question.seeds.length} seeds. Every alternative starts from the same records and meets the same orders.</p>
                  <Compare candidates={result.candidates} />
                  <DataTable rows={result.candidates} rowKey={(c) => c.key} caption="Alternatives" columns={[
                    { key: "title", label: "Alternative" },
                    { key: "feasibility", label: "Feasibility", render: (c) => <Badge tone={c.feasibility === "feasible" ? "good" : c.feasibility === "infeasible" ? "bad" : "warn"}>{words(c.feasibility)}</Badge> },
                    { key: "reasons", label: "Why", value: (c) => c.reasons.join(" ") },
                    { key: "needs", label: "Needs", value: (c) => c.needs_resources.join("; ") || "Current resources" },
                    { key: "efficient", label: "Not beaten on every objective", value: (c) => (c.efficient ? "Yes" : "No") },
                  ]} />
                </>
              )}
              {tab === "detail" && chosen && (
                <>
                  <Field label="Alternative">
                    <select value={chosen.key} onChange={(e) => setPicked(e.target.value)}>{result.candidates.slice(1).map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</select>
                  </Field>
                  <p style={{ margin: 0 }}>{chosen.description}</p>
                  <Differences rows={chosen.differences} />
                </>
              )}
              {tab === "assumptions" && <Assumptions items={result.assumptions} notes={[...result.skipped.map((s) => `Not tested: ${s.title}. ${s.reason}`), ...result.limitations]} />}
              {tab === "submit" && <SubmitReview result={result} titles={titles} options={result.candidates.slice(1).filter((c) => c.feasibility !== "infeasible").map((c) => c.key)} />}
            </div>
          </Card>
        </>
      )}
    </Page>
  );
}

/* Scheduling: strategies for choosing the next order, the order sequences and waits they produce, and replay of a recorded day. */

type Run = S["Run"];
interface Wait { order: string; arrived: number; started: number; waited: number }

/** Minutes each order waited in one simulated run, from its timeline. */
function waits(run: Run): Wait[] {
  const arrived = new Map<string, number>();
  const out: Wait[] = [];
  for (const e of run.timeline) {
    if (e.kind === "arrival") arrived.set(e.subject, e.minute);
    else if (e.kind === "start") out.push({ order: e.subject, arrived: arrived.get(e.subject) ?? 0, started: e.minute, waited: e.minute - (arrived.get(e.subject) ?? 0) });
  }
  return out;
}
const longest = (w: Wait[]) => (w.length ? Math.max(...w.map((x) => x.waited)) : null);
const mean = (w: Wait[]) => (w.length ? w.reduce((a, b) => a + b.waited, 0) / w.length : null);

function Scheduling() {
  const snapshot = useSnapshot();
  const [form, setForm] = useKept("scheduling.form", { preset: "normal" as Preset, minutes: 120, seeds: 10, current: "fifo" as Policy, priority: "waiting" as Question["priority"] });
  const [saved, setSaved] = useKept<{ analysis: Analysis; runs: S["SimulationAnswer"] } | null>("scheduling.result", null);
  const [tab, setTab] = useKept<"compare" | "sequence" | "fairness" | "limits" | "submit">("scheduling.tab", "compare");
  const [policy, setPolicy] = useState("replanning");
  const run = useAction(async () => {
    const question = { preset: form.preset, scenario: { minutes: form.minutes }, current_policy: form.current, priority: form.priority, seeds: seeds(form.seeds) };
    setSaved(null);
    const analysis = (await api<S["WhatIfAnswer"]>("/what-if/analyse", { method: "POST", body: { question }, timeoutMs: 120_000 })).analysis;
    if (!analysis) throw new Error("No analysis was returned for this scenario.");
    // The order sequences come from the simulator with the same preset, minutes and seeds as the comparison.
    const runs = await api<S["SimulationAnswer"]>("/simulation/run", { method: "POST", body: { preset: form.preset, scenario: { minutes: form.minutes }, seeds: seeds(form.seeds) }, timeoutMs: 120_000 });
    setSaved({ analysis, runs });
    setTab("compare");
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const result = saved?.analysis;
  const strategies = (result?.candidates ?? []).filter((c) => c.key === "no_change" || c.key in POLICIES);
  const titles: Record<string, string> = Object.fromEntries(strategies.map((c) => [c.key, c.key === "no_change" && result ? `No change: ${POLICIES[result.question.current_policy]}` : policyName(c.key)]));
  const examples = saved?.runs.examples ?? [];
  const one = examples.find((r) => r.policy === policy) ?? examples[0];
  return (
    <Page title="Kitchen Order Planning" intro="Compares ways of choosing which order the kitchen starts next, on a copy of the current records. Results come from the simulator only; nothing here starts an order, uses stock or changes a roster.">
      <Async res={snapshot} label="Reading the current records">
        {(snap) => (
          <Card title="Scenario">
            <form className="form" onSubmit={(e) => { e.preventDefault(); void run.go(); }}>
              <PresetField snapshot={snap} value={form.preset} onChange={(preset) => set({ preset })} />
              <NumberField label="Minutes" min={30} max={480} step={30} value={form.minutes} onChange={(v) => set({ minutes: Number(v) })} />
              <NumberField label="Random seeds" min={5} max={10} value={form.seeds} onChange={(v) => set({ seeds: Number(v) })} />
              <Field label="Current practice">
                <select value={form.current} onChange={(e) => set({ current: e.target.value as Policy })}>
                  {(Object.keys(POLICIES) as Policy[]).slice(0, 4).map((k) => <option key={k} value={k}>{POLICIES[k]}</option>)}
                </select>
              </Field>
              <Field label="Most important">
                <select value={form.priority} onChange={(e) => set({ priority: e.target.value as Question["priority"] })}><option value="waiting">Short waits</option><option value="completed">Orders completed</option></select>
              </Field>
              <Button variant="primary" type="submit" busy={run.busy}>Compare strategies</Button>
            </form>
            {run.busy && <p className="muted">Simulating every strategy…</p>}
            {run.error && <Notice tone="bad">{run.error}</Notice>}
          </Card>
        )}
      </Async>
      {result && saved && (
        <>
          <ResultBanner scenario={evaluated(result.question)} synthetic={result.synthetic} fingerprint={result.snapshot_fingerprint} snapshot={snapshot.data} />
          {saved.runs.snapshot_fingerprint !== result.snapshot_fingerprint && <Notice tone="warn">The records changed between the comparison and the order sequences. Run it again.</Notice>}
          <Advice result={result} titles={titles} />
          <Card>
            <Tabs label="Scheduling detail" value={tab} onChange={setTab} tabs={[
              { id: "compare", label: "Strategies" }, { id: "sequence", label: "Order sequence" }, { id: "fairness", label: "Waiting trade-offs" },
              { id: "limits", label: "Resources and assumptions" }, { id: "submit", label: "Send for review" },
            ]} />
            <div className="stack" style={{ marginTop: 12 }}>
              {tab === "compare" && (
                <>
                  <p className="muted" style={{ margin: 0 }}>Mean ± standard deviation over {result.question.seeds.length} seeds. Every strategy meets the same orders.</p>
                  <Compare candidates={strategies.map((c) => ({ ...c, title: titles[c.key] }))} />
                  <DataTable rows={strategies} rowKey={(c) => c.key} caption="Strategies" columns={[
                    { key: "title", label: "Strategy", value: (c) => titles[c.key] },
                    { key: "feasibility", label: "Feasibility", value: (c) => words(c.feasibility) },
                    { key: "diff", label: "Against current practice", value: (c) => c.differences.filter((d) => ["completed", "mean_wait", "max_wait"].includes(d.measure)).map((d) => `${d.label} ${signed(d.change)} (${d.effect})`).join("; ") || "–" },
                    { key: "description", label: "How it chooses" },
                  ]} />
                </>
              )}
              {(tab === "sequence" || tab === "limits") && one && (
                <Field label="Strategy">
                  <select value={one.policy} onChange={(e) => setPolicy(e.target.value)}>{examples.map((r) => <option key={r.policy} value={r.policy}>{policyName(r.policy)}</option>)}</select>
                </Field>
              )}
              {tab === "sequence" && one && (
                <>
                  <p className="muted" style={{ margin: 0 }}>One simulated run, seed {one.seed}: the order in which work started.</p>
                  <DataTable rows={waits(one).map((w, i) => ({ ...w, position: i + 1 }))} rowKey={(w) => w.position} caption="Order sequence" empty="No order started in this run." columns={[
                    { key: "position", label: "#", align: "right" }, { key: "order", label: "Order" },
                    { key: "arrived", label: "Arrived (min)", align: "right", render: (w) => num(w.arrived, 1) },
                    { key: "started", label: "Started (min)", align: "right", render: (w) => num(w.started, 1) },
                    { key: "waited", label: "Waited (min)", align: "right", render: (w) => num(w.waited, 1) },
                  ]} />
                </>
              )}
              {tab === "fairness" && (
                <>
                  <Bars label="Longest single wait in one run, by strategy (minutes)" format={(n) => num(n, 1)}
                    rows={examples.map((r) => ({ label: policyName(r.policy), value: longest(waits(r)) ?? 0 }))} />
                  <DataTable rows={examples} rowKey={(r) => r.policy} caption="Waits per strategy, one run each" columns={[
                    { key: "policy", label: "Strategy", value: (r) => policyName(r.policy) },
                    { key: "started", label: "Orders started", align: "right", value: (r) => waits(r).length },
                    { key: "mean", label: "Mean wait (min)", align: "right", value: (r) => mean(waits(r)), render: (r) => num(mean(waits(r)), 1) },
                    { key: "max", label: "Longest wait (min)", align: "right", value: (r) => longest(waits(r)), render: (r) => num(longest(waits(r)), 1) },
                    { key: "unserved", label: "Not started", align: "right", value: (r) => r.unserved.length },
                  ]} />
                  <p className="muted" style={{ margin: 0 }}>
                    Short orders going first lowers the mean wait but can make a long order wait longer. No strategy can promise a maximum wait: stock, staff
                    and free slots decide when an order can start.
                  </p>
                </>
              )}
              {tab === "limits" && one && (
                <>
                  <Bars label="Station slot time used (%)" format={(n) => `${num(n, 0)}%`} rows={one.stations.map((s) => ({ label: s.station, value: s.utilization_percent ?? 0 }))} />
                  <DataTable rows={one.unserved} rowKey={(u) => u.order} caption="Orders not started at the end" empty="Every order started."
                    columns={[{ key: "order", label: "Order" }, { key: "waiting_for", label: "Waiting for", value: (u) => (u.waiting_for as string[]).join(", ") }]} />
                  <Assumptions items={result.assumptions} notes={result.limitations} />
                </>
              )}
              {tab === "submit" && <SubmitReview result={result} titles={titles} options={strategies.slice(1).filter((c) => c.feasibility !== "infeasible").map((c) => c.key)} />}
            </div>
          </Card>
        </>
      )}
      <Replay />
    </Page>
  );
}

function Replay() {
  const days = useResource("replaydays", () => api<S["app__observed__Day"][]>("/data/replay/days"));
  const [day, setDay] = useState("");
  const [answer, setAnswer] = useState<S["Replay"] | null>(null);
  const go = useAction(async (d: string) => setAnswer(await api<S["Replay"]>("/data/replay", { query: { day: d }, timeoutMs: 90_000 })));
  return (
    <Card title="Review Past Operations: replay a recorded day">
      <p className="muted" style={{ marginTop: 0 }}>Repeats a day that was really recorded and simulates other ways of ordering its work. Needs recorded start and finish times for its orders.</p>
      <Async res={days}>
        {(list) => {
          const ready = list.filter((d) => d.eligible);
          if (!ready.length)
            return <Notice tone="info" title="Not enough recorded timings">{list.length ? `Latest day, ${list[0].day}: ${list[0].reason}` : "No orders are recorded yet."}</Notice>;
          const pick = day || ready[0].day;
          return (
            <div className="stack">
              <div className="form">
                <Field label="Day"><select value={pick} onChange={(e) => setDay(e.target.value)}>{ready.map((d) => <option key={d.day} value={d.day}>{d.day}: {d.timed} timed orders</option>)}</select></Field>
                <Button busy={go.busy} onClick={() => void go.go(pick)}>Replay this day</Button>
              </div>
              {go.error && <Notice tone="bad">{go.error}</Notice>}
              {answer && answer.day.day === pick && (
                <>
                  <DataTable rows={answer.outcomes} rowKey={(o) => o.strategy} caption={`Replay of ${answer.day.day}`} columns={[
                    { key: "strategy", label: "Strategy", value: (o) => words(o.strategy) },
                    { key: "basis", label: "Basis", render: (o) => <Kind kind={o.basis === "observed" ? "observed" : "simulated"} /> },
                    { key: "orders", label: "Orders", align: "right" },
                    { key: "mean_wait", label: "Mean wait (min)", align: "right", render: (o) => num(o.mean_wait, 1) },
                    { key: "p90_wait", label: "90th percentile (min)", align: "right", render: (o) => num(o.p90_wait, 1) },
                    { key: "max_wait", label: "Longest (min)", align: "right", render: (o) => num(o.max_wait, 1) },
                    { key: "last_finish", label: "Last finish (min)", align: "right", render: (o) => num(o.last_finish, 1) },
                  ]} />
                  <List items={[answer.source + ".", ...answer.notes]} />
                </>
              )}
            </div>
          );
        }}
      </Async>
    </Card>
  );
}

/* Restaurant Simulator (technical name: digital twin): every policy on a copy of the recorded state, and the inside of one run. */

const TWIN_POLICIES: Policy[] = ["fifo", "feasible_first", "collaborative", "collaborative_protect_stock", "replanning"];

function Twin() {
  const snapshot = useSnapshot();
  const [form, setForm] = useKept("twin.form", { preset: "current" as Preset, minutes: 120, seeds: 5, rate: 0, ingredient: "", amount: 5, after: 30 });
  const [result, setResult] = useKept<S["SimulationAnswer"] | null>("twin.result", null);
  const [tab, setTab] = useKept<"compare" | "run" | "assumptions">("twin.tab", "compare");
  const [policy, setPolicy] = useState("");
  const run = useAction(async () => {
    const scenario: Record<string, unknown> = { minutes: form.minutes, arrivals_per_hour: form.rate };
    if (form.ingredient) scenario.deliveries = [{ ingredient: form.ingredient, quantity: String(form.amount), minute: form.after }];
    setResult(null);
    setResult(await api<S["SimulationAnswer"]>("/simulation/run", { method: "POST", body: { preset: form.preset, scenario, seeds: seeds(form.seeds), policies: TWIN_POLICIES }, timeoutMs: 120_000 }));
    setTab("compare");
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  const one = result?.examples.find((r) => r.policy === policy) ?? result?.examples[0];
  const scenario = result && `${words(result.preset)}, ${result.scenario.minutes} minutes${result.scenario.arrivals_per_hour ? `, ${num(result.scenario.arrivals_per_hour)} orders an hour` : ""}, ${result.seeds.length} random seeds${result.scenario.deliveries.length ? ", with an assumed delivery" : ""}`;
  return (
    <Page title="Restaurant Simulator" intro="A simulation on a copy of the current records. Nothing here starts an order, uses stock or changes a roster.">
      <Async res={snapshot} label="Reading the current records">
        {(snap) => (
          <>
            <details className="card">
              <summary>Starting point: the recorded restaurant state, read {dateTime(snap.read_at)}</summary>
              <p className="muted">{snap.source}. {Object.keys(snap.pending).length} waiting and {Object.keys(snap.preparing).length} preparing orders.</p>
              <Grid min={300}>
                <SnapTable title="Stations" rows={snap.stations} />
                <SnapTable title="Stock" rows={snap.stock} />
                <SnapTable title="Dishes" rows={snap.dishes} />
                <SnapTable title="Staff" rows={snap.staffing} />
              </Grid>
              <List items={snap.unsupported} />
            </details>
            <Card title="Scenario">
              <form className="form" onSubmit={(e) => { e.preventDefault(); void run.go(); }}>
                <PresetField snapshot={snap} value={form.preset} onChange={(preset) => set({ preset })} />
                <NumberField label="Minutes to simulate" min={10} max={720} step={10} value={form.minutes} onChange={(v) => set({ minutes: Number(v) })} />
                <NumberField label="Random seeds" min={1} max={10} value={form.seeds} onChange={(v) => set({ seeds: Number(v) })} />
                <NumberField label="New orders an hour" hint="0 uses the scenario's own rate." min={0} max={120} value={form.rate} onChange={(v) => set({ rate: Number(v) })} />
                <Field label="Assumed delivery">
                  <select value={form.ingredient} onChange={(e) => set({ ingredient: e.target.value })}>
                    <option value="">None</option>{snap.stock.map((s) => String(s.ingredient)).map((i) => <option key={i} value={i}>{i}</option>)}
                  </select>
                </Field>
                {form.ingredient && (
                  <>
                    <NumberField label="Delivery amount" min={0.1} max={10000} step="any" value={form.amount} onChange={(v) => set({ amount: Number(v) })} />
                    <NumberField label="Delivered after (min)" min={0} max={720} value={form.after} onChange={(v) => set({ after: Number(v) })} />
                  </>
                )}
                <Button variant="primary" type="submit" busy={run.busy}>Simulate</Button>
              </form>
              {run.error && <Notice tone="bad">{run.error}</Notice>}
            </Card>
          </>
        )}
      </Async>
      {result && scenario && (
        <>
          <ResultBanner scenario={scenario} synthetic={result.synthetic} fingerprint={result.snapshot_fingerprint} snapshot={snapshot.data} />
          <Card>
            <Tabs label="Simulation detail" value={tab} onChange={setTab} tabs={[{ id: "compare", label: "Policy comparison" }, { id: "run", label: "Inside one run" }, { id: "assumptions", label: "Assumptions" }]} />
            <div className="stack" style={{ marginTop: 12 }}>
              {tab === "compare" && (
                <>
                  <p className="muted" style={{ margin: 0 }}>
                    {result.seeds.length > 1 ? `Mean ± standard deviation over ${result.seeds.length} random seeds. Every policy faced the same orders.` : "One seed."}{" "}
                    An order that never started counts its wait up to the end of the run.
                  </p>
                  <Compare candidates={result.results.map((r) => ({ key: r.policy, title: policyName(r.policy), summary: r.summary as Record<string, Spread> }))} />
                  <List items={result.results.map((r) => <><strong>{policyName(r.policy)}</strong>: {r.description}</>)} />
                </>
              )}
              {tab === "run" && one && (
                <>
                  <Field label="Policy">
                    <select value={one.policy} onChange={(e) => setPolicy(e.target.value)}>{result.examples.map((r) => <option key={r.policy} value={r.policy}>{policyName(r.policy)}</option>)}</select>
                  </Field>
                  <p className="muted" style={{ margin: 0 }}>Seed {one.seed}. {one.violations.length ? `Limits broken: ${one.violations.join("; ")}` : "No hard limit broken."}</p>
                  <Lines label="Orders waiting and in preparation, by minute" yLabel="Orders" series={[
                    { name: "Waiting", tone: "a", points: one.queue.map((q) => ({ x: String(q.minute), y: q.waiting })) },
                    { name: "Preparing", tone: "b", points: one.queue.map((q) => ({ x: String(q.minute), y: q.preparing })) },
                  ]} />
                  <Bars label="Station slot time used (%)" format={(n) => `${num(n, 0)}%`} rows={one.stations.map((s) => ({ label: s.station, value: s.utilization_percent ?? 0 }))} />
                  <DataTable rows={one.stock} rowKey={(s) => s.ingredient} caption="Stock during the run" columns={[
                    { key: "ingredient", label: "Ingredient" }, { key: "start", label: "Start", align: "right" }, { key: "used", label: "Used", align: "right" },
                    { key: "delivered", label: "Delivered", align: "right" }, { key: "end", label: "End", align: "right" }, { key: "unit", label: "Unit" },
                    { key: "below_reorder_level", label: "Below reorder", render: (s) => (s.below_reorder_level ? <Badge tone="warn">Yes</Badge> : "No") },
                  ]} />
                  <DataTable rows={one.unserved} rowKey={(u) => u.order} caption="Orders not started" empty="Every order started." columns={[
                    { key: "order", label: "Order" }, { key: "waiting_for", label: "Waiting for", value: (u) => (u.waiting_for as string[]).join(", ") },
                    { key: "blocked", label: "Blocked", value: (u) => (u.blocked ? "Yes" : "No") },
                  ]} />
                  <details>
                    <summary>Timeline ({one.timeline.length} events)</summary>
                    <DataTable rows={one.timeline} rowKey={(_, i) => i} caption="Timeline" pageSize={20} columns={[
                      { key: "minute", label: "Minute", align: "right", render: (e) => num(e.minute, 1) }, { key: "kind", label: "Event", value: (e) => words(e.kind) },
                      { key: "subject", label: "Subject" }, { key: "detail", label: "Detail" },
                    ]} />
                  </details>
                </>
              )}
              {tab === "assumptions" && <Assumptions items={result.assumptions} notes={result.unsupported} />}
            </div>
          </Card>
        </>
      )}
    </Page>
  );
}

function SnapTable({ title, rows }: { title: string; rows: Record<string, unknown>[] }) {
  const keys = Object.keys(rows[0] ?? {});
  return (
    <div>
      <h3>{title}</h3>
      {rows.length === 0 ? <Empty>Nothing recorded.</Empty> : (
        <DataTable rows={rows} rowKey={(_, i) => i} caption={title} pageSize={8}
          columns={keys.map((k) => ({ key: k, label: words(k), value: (r: Record<string, unknown>) => (typeof r[k] === "object" && r[k] !== null ? JSON.stringify(r[k]) : (r[k] as string | number | null)) }))} />
      )}
    </div>
  );
}
