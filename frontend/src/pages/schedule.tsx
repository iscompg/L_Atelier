import { useState } from "react";
import { api, type S } from "../api/client";
import { Bars } from "../components/charts";
import { DataTable } from "../components/table";
import { Advanced, Async, Button, Card, Field, Grid, Kind, List, Notice, Page, Related, Tabs } from "../components/ui";
import { day as date, num, plural, words } from "../lib/format";
import { showResult, useAction, useResource } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { Advice, Assumptions, Compare, Differences, HOW, mean, ORDINARY, PeriodField, period, POLICIES, policyName, PracticeField, readable, ResultHead, RunsField, seeds, shortRoles, SideBySide, SubmitReview, useSnapshot, type Analysis, type Policy, type Preset, type Question } from "./analysis";

type Run = S["Run"];
interface Wait { order: string; arrived: number; started: number; waited: number }

/** Minutes each order waited in one simulated run, from its timeline. */
function waits(run: Run): Wait[] {
  const arrived = new Map<string, number>(), out: Wait[] = [];
  for (const e of run.timeline) {
    if (e.kind === "arrival") arrived.set(e.subject, e.minute);
    else if (e.kind === "start") out.push({ order: e.subject, arrived: arrived.get(e.subject) ?? 0, started: e.minute, waited: e.minute - (arrived.get(e.subject) ?? 0) });
  }
  return out;
}
const longest = (w: Wait[]) => (w.length ? Math.max(...w.map((x) => x.waited)) : 0);
const WHEN: Record<string, { label: string; preset: Preset }> = {
  open: { label: "Only the orders open now", preset: "current" }, quiet: { label: "A quiet service (5 orders an hour)", preset: "low_demand" },
  normal: { label: `An ordinary service (${ORDINARY} orders an hour)`, preset: "normal" }, busy: { label: "A busy service (30 orders an hour)", preset: "peak_demand" },
};

/* Kitchen Order Planning (technical name: scheduling policies): ways of choosing the next order, compared on the same simulated orders. */

export default function Schedule() {
  const snapshot = useSnapshot();
  const [form, setForm] = useKept("schedule.form", { when: "normal", minutes: 120, runs: 10, current: "fifo" as Policy, priority: "waiting" as Question["priority"] });
  const [saved, setSaved] = useKept<{ analysis: Analysis; runs: S["SimulationAnswer"] } | null>("schedule.result", null);
  const run = useAction(async () => {
    const preset = WHEN[form.when].preset, scenario = { minutes: form.minutes }, draws = seeds(form.runs);
    const short = shortRoles(snapshot.data), staff = short.map((r) => ({ role: r.role, available: r.minimum }));
    setSaved(null);
    // The order sequences come from the simulator with the same orders as the comparison.
    const [first, runs] = await Promise.all([
      api<S["WhatIfAnswer"]>("/what-if/analyse", { method: "POST", body: { question: { preset, scenario, current_policy: form.current, priority: form.priority, seeds: draws, minimum_staff: true } }, timeoutMs: 120_000 }),
      api<S["SimulationAnswer"]>("/simulation/run", { method: "POST", body: { preset, scenario: { ...scenario, staff }, seeds: draws.slice(0, 1) }, timeoutMs: 120_000 }),
    ]);
    if (!first.analysis) throw new Error("No comparison was returned.");
    setSaved({ analysis: first.analysis, runs });
    showResult();
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  return (
    <Page title="Kitchen Order Planning" intro="Which order should the kitchen start next? Compare your way of working with others on the same orders, before changing anything.">
      <Async res={snapshot} label="Reading your current records">
        {(snap) => (
          <Card title="What to plan for">
            <form className="form wide" onSubmit={(e) => { e.preventDefault(); void run.go(); }}>
              <Field label="Orders" hint={`${plural(Object.keys(snap.pending).length, "order")} waiting now.`}><select value={form.when} onChange={(e) => set({ when: e.target.value })}>{Object.entries(WHEN).map(([k, w]) => <option key={k} value={k}>{w.label}</option>)}</select></Field>
              <PracticeField value={form.current} onChange={(current) => set({ current })} />
              <Field label="What matters most"><select value={form.priority} onChange={(e) => set({ priority: e.target.value as Question["priority"] })}><option value="waiting">Shorter waiting</option><option value="completed">Finishing more orders</option></select></Field>
              <Button variant="primary" type="submit" busy={run.busy}>Compare ways of working</Button>
            </form>
            <Advanced><div className="form"><PeriodField value={form.minutes} onChange={(minutes) => set({ minutes })} /><RunsField min={5} value={form.runs} onChange={(runs) => set({ runs })} /></div></Advanced>
            {run.busy && <p className="muted" role="status">Trying every way of working…</p>}
            {run.error && <Notice tone="bad" title="The comparison could not be run.">{run.error}</Notice>}
          </Card>
        )}
      </Async>
      {saved && <span id="result" className="anchor" />}
      {saved && <Result {...saved} fingerprint={snapshot.data} />}
      {!saved && !run.busy && <div className="card"><Advanced title="What each way of working means"><ul className="list">{(Object.keys(POLICIES) as Policy[]).map((k) => <li key={k}><strong>{POLICIES[k]}.</strong> {HOW[k]}</li>)}</ul></Advanced></div>}
      <Replay />
      <Related links={[{ to: "kitchen", label: "Kitchen", why: "Start the next order" }, { to: "twin", label: "Restaurant Simulator", why: "Check a whole service" }]} />
    </Page>
  );
}

function Result({ analysis: result, runs, fingerprint }: { analysis: Analysis; runs: S["SimulationAnswer"]; fingerprint?: S["SnapshotView"] }) {
  const ways = result.candidates.filter((c) => c.key === "no_change" || c.key in POLICIES), now = result.question.current_policy;
  const titles: Record<string, string> = Object.fromEntries(ways.map((c) => [c.key, c.key === "no_change" ? `${POLICIES[now]} (as now)` : policyName(c.key)]));
  const suggested = result.recommendation.candidate && result.recommendation.candidate in titles ? result.recommendation.candidate : ways[1].key;
  const [other, setOther] = useState(suggested);
  const [tab, setTab] = useState<"now" | "other">("now");
  const base = ways[0], alt = ways.find((c) => c.key === other) ?? ways[1];
  const list = (policy: string) => runs.examples.find((r) => r.policy === policy);
  const shown = list(tab === "now" ? now : alt.key), rate = result.assumptions.find((a) => a.name === "New orders")?.value.match(/^[\d.]+/)?.[0];
  return (
    <>
      <Card title="What the comparison shows">
        <div className="stack" aria-live="polite">
          <ResultHead scenario={`Over ${period(result.question.scenario.minutes)}, with ${rate ? `${num(rate)} new orders an hour, average of ${result.question.seeds.length} runs` : "the open orders only"}`} fingerprint={result.snapshot_fingerprint} snapshot={fingerprint} />
          {result.assumed_team.length > 0 && <Notice tone="warn">This assumes your minimum team is present: {result.assumed_team.join("; ")}.{fingerprint && <> Right now: {shortRoles(fingerprint).map(readable).join("; ")}.</>}</Notice>}
          <Advice result={result} titles={titles} />
        </div>
      </Card>
      <Card title="Now, and another way" actions={<label className="row"><span className="muted">Compare with</span><select style={{ width: "auto" }} value={alt.key} onChange={(e) => setOther(e.target.value)}>{ways.slice(1).map((c) => <option key={c.key} value={c.key}>{titles[c.key]}</option>)}</select></label>}>
        <SideBySide a={base.summary} b={alt.summary} names={["As now", titles[alt.key]]} />
        <p className="muted" style={{ marginBottom: 0 }}>{HOW[alt.key as Policy]}</p>
      </Card>
      <Grid min={340}>
        <Card title="The order of work">
          <Tabs label="Way of working" value={tab} onChange={setTab} tabs={[{ id: "now", label: "As now" }, { id: "other", label: titles[alt.key] }]} />
          {shown && <DataTable rows={waits(shown).map((w, i) => ({ ...w, position: i + 1 }))} rowKey={(w) => w.position} caption="Order of work in one run" pageSize={8} empty="No order started in this run." columns={[
            { key: "position", label: "Place", align: "right" }, { key: "order", label: "Order" }, { key: "started", label: "Starts after", align: "right", render: (w) => `${num(w.started, 0)} min` }, { key: "waited", label: "Waited", align: "right", render: (w) => `${num(w.waited, 0)} min` }]} />}
          <p className="muted" style={{ marginBottom: 0 }}>One simulated run. "New order" is an assumed order, not one of yours.</p>
        </Card>
        <Card title="The longest anyone waits">
          <Bars label="Longest wait by way of working, average over the runs, in minutes" format={(n) => `${num(n, 0)} min`} rows={ways.map((c) => ({ label: titles[c.key], value: mean(c.summary, "max_wait") ?? 0 }))} />
          <p className="muted">Starting short orders first lowers the average wait but can make a long order wait longer. No way of working can promise a maximum: stock, team and free stations decide when an order can start.</p>
        </Card>
      </Grid>
      <div className="card">
        <Advanced title="Send a suggestion for approval"><SubmitReview key={result.fingerprint} result={result} titles={titles} options={ways.slice(1).filter((c) => c.feasibility !== "infeasible").map((c) => c.key)} /></Advanced>
        <Advanced title="What this does not cover"><List items={result.limitations} /></Advanced>
        <Advanced title="All figures (advanced)">
          <Compare candidates={ways.map((c) => ({ key: c.key, title: titles[c.key], summary: c.summary }))} />
          <h3>{titles[alt.key]}, against now</h3><Differences rows={alt.differences} />
          <DataTable rows={runs.examples} rowKey={(r) => r.policy} caption="One run each" columns={[
            { key: "policy", label: "Way of working", value: (r) => policyName(r.policy) }, { key: "started", label: "Orders started", align: "right", value: (r) => waits(r).length },
            { key: "max", label: "Longest wait of a started order (min)", align: "right", value: (r) => longest(waits(r)), render: (r) => num(longest(waits(r)), 1) }, { key: "unserved", label: "Not started", align: "right", value: (r) => r.unserved.length }]} />
          <p className="muted" style={{ margin: 0 }}>{result.recommendation.reason}</p>
        </Advanced>
        <Advanced title="Assumptions (advanced)"><Assumptions items={result.assumptions} notes={[]} /></Advanced>
      </div>
    </>
  );
}

function Replay() {
  const days = useResource("replaydays", () => api<S["app__observed__Day"][]>("/data/replay/days"));
  const [day, setDay] = useState("");
  const [answer, setAnswer] = useState<S["Replay"] | null>(null);
  const go = useAction(async (d: string) => setAnswer(await api<S["Replay"]>("/data/replay", { query: { day: d }, timeoutMs: 90_000 })));
  const name = (s: string) => (s in POLICIES ? policyName(s) : words(s));
  return (
    <div className="card"><Advanced title="Review Past Operations: look back at a recorded day">
      <p className="muted" style={{ margin: 0 }}>Takes a day that really happened and shows how other ways of ordering its work would have gone. It needs the recorded start and finish times of its orders.</p>
      <Async res={days}>
        {(list) => {
          const ready = list.filter((d) => d.eligible);
          if (!ready.length) return <Notice tone="info" title="No day can be reviewed yet.">{list.length ? `Latest day, ${date(list[0].day)}: ${list[0].reason}` : "No orders are recorded yet."}</Notice>;
          const pick = day || ready[0].day;
          return (
            <div className="stack">
              <div className="form">
                <Field label="Day"><select value={pick} onChange={(e) => setDay(e.target.value)}>{ready.map((d) => <option key={d.day} value={d.day}>{date(d.day)}: {plural(d.timed, "timed order")}</option>)}</select></Field>
                <Button busy={go.busy} onClick={() => void go.go(pick)}>Review this day</Button>
              </div>
              {go.error && <Notice tone="bad">{go.error}</Notice>}
              {answer && answer.day.day === pick && (
                <>
                  <DataTable rows={answer.outcomes} rowKey={(o) => o.strategy} caption={`Review of ${date(answer.day.day)}`} columns={[
                    { key: "strategy", label: "Way of working", value: (o) => name(o.strategy) }, { key: "basis", label: "Basis", render: (o) => <Kind kind={o.basis === "observed" ? "observed" : "simulated"} /> },
                    { key: "orders", label: "Orders", align: "right" }, { key: "mean_wait", label: "Average wait (min)", align: "right", render: (o) => num(o.mean_wait, 1) },
                    { key: "p90_wait", label: "9 of 10 wait less than (min)", align: "right", render: (o) => num(o.p90_wait, 1) }, { key: "max_wait", label: "Longest (min)", align: "right", render: (o) => num(o.max_wait, 1) },
                    { key: "last_finish", label: "Last finished (min)", align: "right", render: (o) => num(o.last_finish, 1) },
                  ]} />
                  <List items={[answer.source + ".", ...answer.notes]} />
                </>
              )}
            </div>
          );
        }}
      </Async>
    </Advanced></div>
  );
}
