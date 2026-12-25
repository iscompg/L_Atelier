import { useState } from "react";
import { api, type S } from "../api/client";
import { DataTable } from "../components/table";
import { Advanced, AnswerText, Async, Badge, Button, Card, Choice, Field, Grid, List, Notice, Page, Related } from "../components/ui";
import { num, qty } from "../lib/format";
import { routeParam, showResult, useAction } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { Advice, Assumptions, Compare, Differences, ORDINARY, PeriodField, period, policyName, PracticeField, readable, ResultHead, RunsField, seeds, shortRoles, SideBySide, SubmitReview, useSnapshot, type Policy, type Question, type Snapshot } from "./analysis";

type Key = "fewer" | "busy" | "staff" | "ingredient" | "supplier" | "capacity";
const CARDS: { key: Key; icon: string; title: string; text: string }[] = [
  { key: "fewer", icon: "sales", title: "Fewer customers than usual", text: "How quiet would the kitchen be, and how much less would it use?" },
  { key: "busy", icon: "forecasting", title: "A busy evening", text: "Can the kitchen keep up, and how long would orders wait?" },
  { key: "staff", icon: "staff", title: "One fewer staff member", text: "What does a gap in the team cost?" },
  { key: "ingredient", icon: "inventory", title: "An ingredient runs out", text: "Which orders would be stuck?" },
  { key: "supplier", icon: "clock", title: "The supplier is late", text: "Does today's stock last without the delivery?" },
  { key: "capacity", icon: "kitchen", title: "Add kitchen capacity", text: "Would one more place at a station help?" },
];
interface Form { fewer: string; busy: string; around: string; ingredient: string; station: string; slots: number; minutes: number; runs: number; current: Policy; priority: Question["priority"]; fullTeam: boolean }
const FORM: Form = { fewer: "5", busy: "30", around: "normal", ingredient: "", station: "", slots: 1, minutes: 120, runs: 10, current: "fifo", priority: "completed", fullTeam: true };
const AROUND: Record<string, number | null> = { quiet: 5, normal: null, busy: 30 };

/** The request for a guided scenario. The order rate is always said outright, so "no new orders" (0) can never turn into a scenario's own rate. */
function request(key: Key, f: Form, snap: Snapshot) {
  const around = AROUND[f.around] ?? null;
  const scenario: Record<string, unknown> = { minutes: f.minutes, arrivals_per_hour: key === "fewer" ? Number(f.fewer) : key === "busy" ? Number(f.busy) : around };
  const question: Record<string, unknown> = { scenario, current_policy: f.current, priority: f.priority, seeds: seeds(f.runs), minimum_staff: key !== "staff" && f.fullTeam };
  if (key === "fewer") question.preset = "low_demand";
  if (key === "busy") question.preset = "peak_demand";
  if (key === "staff") question.preset = "staffing_shortage";
  if (key === "supplier") question.preset = "supplier_delay";
  if (key === "ingredient") { question.preset = "ingredient_out"; scenario.stock = { [f.ingredient || String(snap.stock[0]?.ingredient)]: "0" }; }
  if (key === "capacity") { question.preset = "normal"; question.extra_slots = { [f.station || String(snap.stations[0]?.station)]: f.slots }; }
  return { question };
}

/* Try a Scenario (technical name: what-if analysis): one change to the restaurant, on a copy of the records, compared with no change. */

export default function Scenario() {
  const snapshot = useSnapshot();
  const start = routeParam("try") as Key;
  const [key, setKey] = useKept<Key | null>("scenario.key", CARDS.some((c) => c.key === start) ? start : null);
  const [form, setForm] = useKept<Form>("scenario.form", FORM);
  const [answer, setAnswer] = useKept<S["WhatIfAnswer"] | null>("scenario.answer", null);
  const [text, setText] = useState("");
  const [opened] = useState(() => { if (start && CARDS.some((c) => c.key === start) && key !== start) { setKey(start); setAnswer(null); } return true; });
  const run = useAction(async (body: Record<string, unknown>) => {
    setAnswer(null);
    setAnswer(await api<S["WhatIfAnswer"]>("/what-if/analyse", { method: "POST", body, timeoutMs: 120_000 }));
    showResult();
  });
  const ask = (message: string) => { setKey(null); void run.go({ message, assist: true }); };
  const set = (patch: Partial<Form>) => setForm({ ...form, ...patch });
  const pick = (k: Key) => { setKey(k); setAnswer(null); run.setError(null); };
  return (
    <Page title="Try a Scenario" intro="See what a change would mean for your kitchen, stock and waiting times before it happens. It runs on a copy of your records, so nothing in the restaurant changes.">
      {opened && <form className="row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) ask(text.trim()); }}>
        <input aria-label="Describe what would change" value={text} maxLength={1500} placeholder="For example: What if we get 30% fewer customers tonight?" onChange={(e) => setText(e.target.value)} style={{ flex: "1 1 280px", width: "auto" }} />
        <Button variant="primary" type="submit" busy={run.busy && !key} disabled={!text.trim() || run.busy}>See what happens</Button>
      </form>}
      <h2>Or choose a situation</h2>
      <div className="choices" role="group" aria-label="Situations">{CARDS.map((c) => <Choice key={c.key} icon={c.icon} title={c.title} text={c.text} selected={key === c.key} onClick={() => pick(c.key)} />)}</div>
      {key && <Async res={snapshot} label="Reading your current records">{(snap) => <Setup id={key} snap={snap} form={form} set={set} busy={run.busy} go={() => void run.go(request(key, form, snap))} />}</Async>}
      {run.busy && <p className="muted" role="status">Running the kitchen on a copy of your records…</p>}
      {run.error && <Notice tone="bad" title="The scenario could not be run.">{run.error}</Notice>}
      {answer && <span id="result" className="anchor" />}
      {answer && !answer.analysis && (
        <Card title={answer.status === "clarify" ? "One question first" : "That is not possible here"}>
          <p style={{ marginTop: 0 }}>{answer.reply}</p>
          {answer.choices.length > 0 && <div className="chips">{answer.choices.map((c) => <button type="button" key={c} className="chip" onClick={() => ask("What if: " + c)}>{c}</button>)}</div>}
        </Card>
      )}
      {answer?.analysis && <Result answer={answer} result={answer.analysis} snap={snapshot.data} />}
      <Related links={[
        { to: "twin", label: "Restaurant Simulator", why: "Check a whole service step by step, with your own mix of changes" }, { to: "scheduling", label: "Kitchen Order Planning", why: "Compare ways of choosing the next order" },
        { to: "agents", label: "Smart Planning", why: "Turn this into a list of things to do" },
      ]} />
    </Page>
  );
}

function Setup({ id, snap, form, set, busy, go }: { id: Key; snap: Snapshot; form: Form; set: (p: Partial<Form>) => void; busy: boolean; go: () => void }) {
  const minimums = snap.staffing.filter((s) => s.minimum != null), short = shortRoles(snap);
  const card = CARDS.find((c) => c.key === id)!;
  const missing = id === "staff" && !minimums.length ? <>To try this, L'Atelier needs to know how many people each role needs. <a href="#/operations">Set your minimum team</a> under Alerts & Approvals, then come back.</>
    : id === "ingredient" && !snap.stock.length ? <>No ingredients are recorded yet. <a href="#/setup">Add your stock</a> under Restaurant Data, then come back.</>
      : id === "capacity" && !snap.stations.length ? <>No kitchen stations are recorded yet. <a href="#/setup">Add your stations</a> under Restaurant Data, then come back.</>
        : !snap.dishes.length ? <>There is no menu yet, so no orders can be simulated. <a href="#/setup">Add your menu</a> under Restaurant Data.</> : null;
  if (missing) return <Card title={card.title}><Notice tone="info" title="Something is missing.">{missing}</Notice></Card>;
  const around = <Field label="How busy would it be?"><select value={form.around} onChange={(e) => set({ around: e.target.value })}><option value="quiet">Quiet: 5 orders an hour</option><option value="normal">Ordinary: {ORDINARY} orders an hour</option><option value="busy">Busy: 30 orders an hour</option></select></Field>;
  return (
    <Card title={card.title}>
      <form className="form" onSubmit={(e) => { e.preventDefault(); go(); }}>
        {id === "fewer" && <Field label="How many fewer?" hint={`Compared with an ordinary ${ORDINARY} orders an hour.`}><select value={form.fewer} onChange={(e) => set({ fewer: e.target.value })}>
          <option value="7">A little quieter: 30% fewer (7 an hour)</option><option value="5">Half as many (5 an hour)</option><option value="2">Very quiet: 80% fewer (2 an hour)</option><option value="0">No new orders at all</option></select></Field>}
        {id === "busy" && <Field label="How busy?" hint={`Compared with an ordinary ${ORDINARY} orders an hour.`}><select value={form.busy} onChange={(e) => set({ busy: e.target.value })}>
          <option value="15">Busier: 15 orders an hour</option><option value="20">Twice as busy: 20 orders an hour</option><option value="30">A rush: 30 orders an hour</option><option value="45">Extreme: 45 orders an hour</option></select></Field>}
        {id === "ingredient" && <Field label="Which ingredient runs out?"><select value={form.ingredient || String(snap.stock[0].ingredient)} onChange={(e) => set({ ingredient: e.target.value })}>{snap.stock.map((s) => <option key={String(s.ingredient)}>{String(s.ingredient)}</option>)}</select></Field>}
        {id === "capacity" && <>
          <Field label="Which station gets more room?"><select value={form.station || String(snap.stations[0].station)} onChange={(e) => set({ station: e.target.value })}>{snap.stations.map((s) => <option key={String(s.station)} value={String(s.station)}>{String(s.station)} (now {String(s.capacity)})</option>)}</select></Field>
          <Field label="How many more orders at once?"><select value={form.slots} onChange={(e) => set({ slots: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n} more</option>)}</select></Field></>}
        {id !== "fewer" && id !== "busy" && around}
        <PeriodField value={form.minutes} onChange={(minutes) => set({ minutes })} />
        <Button variant="primary" type="submit" busy={busy}>See what happens</Button>
      </form>
      {id === "staff" && <p className="muted">Each role with a minimum ({minimums.map((m) => `${m.role} ${m.minimum}`).join(", ")}) starts one person short. The gap is filled after 45 minutes.</p>}
      <Advanced>
        <div className="form">
          <PracticeField value={form.current} onChange={(current) => set({ current })} />
          <Field label="What matters most"><select value={form.priority} onChange={(e) => set({ priority: e.target.value as Form["priority"] })}><option value="completed">Finishing more orders</option><option value="waiting">Shorter waiting</option><option value="stock">Keeping stock</option></select></Field>
          <RunsField value={form.runs} onChange={(runs) => set({ runs })} />
        </div>
        {id !== "staff" && short.length > 0 && <label className="check"><input type="checkbox" checked={form.fullTeam} onChange={(e) => set({ fullTeam: e.target.checked })} />Assume your minimum team is present (right now {short.map(readable).join("; ")})</label>}
        <p className="muted" style={{ margin: 0 }}>The ordinary {ORDINARY} orders an hour is an assumption. Your sales history is not linked to this menu, so it is not used here.</p>
      </Advanced>
    </Card>
  );
}

/** The first sentence answers the question; the rest support it, one point each. */
const points = (reply: string) => { const [first, ...rest] = reply.split(/(?<=[.!?]) (?=[A-Z])/); return [first, ...rest.map((r, i) => (i ? "" : "\n") + "- " + r)].join("\n"); };

function Result({ answer, result, snap }: { answer: S["WhatIfAnswer"]; result: S["Analysis"]; snap?: Snapshot }) {
  const titles: Record<string, string> = Object.fromEntries(result.candidates.map((c) => [c.key, c.key === "no_change" ? "Keep working as now" : c.key in { feasible_first: 1, collaborative: 1, collaborative_protect_stock: 1, replanning: 1, fifo: 1 } ? policyName(c.key) : c.title]));
  const [picked, setPicked] = useState("");
  const base = result.candidates[0], slots = result.candidates.find((c) => c.key === "extra_slots");
  const chosen = result.candidates.find((c) => c.key === picked) ?? result.candidates[1];
  const rate = result.assumptions.find((a) => a.name === "New orders")?.value.match(/^[\d.]+/)?.[0];
  const used = result.stock.filter((s) => s.used || s.used_reference || s.below_reorder_level);
  return (
    <>
      <Card title="What would happen">
        <div className="stack" aria-live="polite">
          <ResultHead scenario={`Over ${period(result.question.scenario.minutes)}, with ${rate ? `${num(rate)} new orders an hour` : "no new orders"}${result.question.seeds.length > 1 && rate ? `, average of ${result.question.seeds.length} runs` : ""}`} fingerprint={result.snapshot_fingerprint} snapshot={snap} />
          <div className="lead"><AnswerText text={points(answer.reply)} /></div>
          {slots ? <><h3>Now, and with {slots.needs_resources.join(", ")}</h3><SideBySide a={base.summary} b={slots.summary} names={["Kitchen as it is", "With more room"]} /></>
            : result.reference ? <><h3>{result.reference.title}, and this scenario</h3><SideBySide a={result.reference.summary} b={base.summary} names={[result.reference.title, "This scenario"]} /></> : null}
        </div>
      </Card>
      <Grid min={340}>
        {used.length > 0 && <Card title="Ingredients">
          <DataTable rows={used} rowKey={(s) => s.ingredient} caption="Ingredient use" pageSize={8} columns={[
            { key: "ingredient", label: "Ingredient" }, { key: "used", label: "Would use", align: "right", render: (s) => qty(s.used, s.unit) },
            ...(result.reference ? [{ key: "used_reference", label: "Otherwise", align: "right" as const, render: (s: S["StockLine"]) => qty(s.used_reference, s.unit) }] : []),
            { key: "end", label: "Left at the end", align: "right", render: (s) => <span className="row" style={{ justifyContent: "flex-end" }}>{s.below_reorder_level && <Badge tone="bad">Reorder</Badge>}{qty(s.end, s.unit)}</span> },
          ]} />
        </Card>}
        <Card title="Would another order of work help?"><Advice result={result} titles={titles} /></Card>
      </Grid>
      <div className="card">
        <Advanced title="Send a suggestion for approval"><SubmitReview key={result.fingerprint} result={result} titles={titles} options={result.candidates.slice(1).filter((c) => c.feasibility !== "infeasible").map((c) => c.key)} /></Advanced>
        <Advanced title="What this does not cover"><List items={result.limitations} /></Advanced>
        <Advanced title="Compare every alternative (advanced)">
          {answer.interpretation.length > 0 && <List items={answer.interpretation} />}
          <Compare candidates={result.candidates.map((c) => ({ key: c.key, title: titles[c.key], summary: c.summary }))} />
          {chosen && <><Field label="Differences from working as now"><select value={chosen.key} onChange={(e) => setPicked(e.target.value)}>{result.candidates.slice(1).map((c) => <option key={c.key} value={c.key}>{titles[c.key]}</option>)}</select></Field>
            <Differences rows={chosen.differences} /></>}
          <p className="muted" style={{ margin: 0 }}>{result.recommendation.reason}</p>
        </Advanced>
        <Advanced title="Assumptions (advanced)"><Assumptions items={result.assumptions} notes={result.skipped.map((s) => `Not tried: ${s.title}. ${s.reason}`)} /></Advanced>
      </div>
    </>
  );
}
