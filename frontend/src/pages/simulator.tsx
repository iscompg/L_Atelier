import { useState, type ReactNode } from "react";
import { api, type S } from "../api/client";
import { Bars, Lines, type Point } from "../components/charts";
import { DataTable } from "../components/table";
import { Advanced, Async, Badge, Button, Card, Field, Grid, Kind, List, Notice, Page, Related, Stat } from "../components/ui";
import { dateTime, num, plural, qty, words } from "../lib/format";
import { showResult, useAction } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { Assumptions, Compare, mean, NumberField, ORDINARY, PeriodField, period, POLICIES, policyName, PracticeField, readable, ResultHead, RunsField, seeds, shortRoles, SideBySide, useSnapshot, type Policy, type Snapshot, type Summary } from "./analysis";

type Run = S["SimulationAnswer"];
interface Saved { id: number; title: string; summary: Summary; fingerprint: string }
interface Form { minutes: number; demand: string; rate: number; stock: string; team: "now" | "minimum"; station: string; slots: number; ingredient: string; amount: number; after: number; runs: number; policy: Policy }
const FORM: Form = { minutes: 120, demand: "normal", rate: 12, stock: "all", team: "now", station: "", slots: 1, ingredient: "", amount: 5, after: 30, runs: 5, policy: "fifo" };
/** What each choice sends. `null` leaves the rate to the scenario; 0 would mean no new orders, and is only ever sent when someone asks for it. */
const DEMAND: Record<string, { label: string; rate: number | null; preset: "current" | "normal" }> = {
  open: { label: "Only the orders open now", rate: null, preset: "current" }, quiet: { label: "Quiet: 5 new orders an hour", rate: 5, preset: "normal" },
  normal: { label: `Ordinary: ${ORDINARY} new orders an hour`, rate: ORDINARY, preset: "normal" }, busy: { label: "Busy: 20 new orders an hour", rate: 20, preset: "normal" },
  rush: { label: "A rush: 30 new orders an hour", rate: 30, preset: "normal" }, own: { label: "My own number", rate: null, preset: "normal" },
};

function requests(f: Form, snap: Snapshot) {
  const demand = DEMAND[f.demand], rate = f.demand === "own" ? f.rate : demand.rate, preset = f.demand === "own" && f.rate === 0 ? "current" : demand.preset;
  const plain: Record<string, unknown> = { minutes: f.minutes, arrivals_per_hour: rate };
  const changed: Record<string, unknown> = { ...plain }, changes: string[] = [];
  if (f.stock !== "all") { changed.stock_factor = f.stock; changes.push(`${Number(f.stock) * 100}% of today's stock`); }
  if (f.team === "minimum" && shortRoles(snap).length) { changed.staff = shortRoles(snap).map((r) => ({ role: r.role, available: r.minimum })); changes.push("your minimum team present"); }
  if (f.station) { const now = Number(snap.stations.find((s) => s.station === f.station)?.capacity ?? 0); changed.capacity = { [f.station]: now + f.slots }; changes.push(`${f.slots} more at ${f.station}`); }
  if (f.ingredient) { changed.deliveries = [{ ingredient: f.ingredient, quantity: String(f.amount), minute: f.after }]; changes.push(`a delivery of ${qty(f.amount, String(snap.stock.find((s) => s.ingredient === f.ingredient)?.unit ?? ""))} ${f.ingredient} after ${f.after} minutes`); }
  const body = (scenario: Record<string, unknown>, policies: Policy[]) => ({ preset, scenario, seeds: seeds(f.runs), policies });
  const all = [f.policy, ...(Object.keys(POLICIES) as Policy[]).filter((p) => p !== f.policy)];
  return { main: body(changed, all), base: changes.length ? body(plain, [f.policy]) : null, changes, demand: f.demand === "own" ? `${num(f.rate)} new orders an hour` : demand.label.replace(/^[^:]*: /, "").toLowerCase() };
}

function Step({ no, title, children }: { no: number; title: string; children: ReactNode }) {
  return <section className="card guide-step" aria-label={`Step ${no}: ${title}`}><span className="step-no" aria-hidden="true">{no}</span><div style={{ minWidth: 0 }}><h2>{title}</h2>{children}</div></section>;
}

/* Restaurant Simulator (technical name: digital twin): one service period on a copy of the recorded state. */

export default function Simulator() {
  const snapshot = useSnapshot();
  const [form, setForm] = useKept<Form>("simulator.form", FORM);
  const [result, setResult] = useKept<{ main: Run; base: Run | null; changes: string[]; demand: string } | null>("simulator.result", null);
  const run = useAction(async (snap: Snapshot) => {
    setResult(null);
    const r = requests(form, snap), send = (body: unknown) => api<Run>("/simulation/run", { method: "POST", body, timeoutMs: 120_000 });
    const [main, base] = await Promise.all([send(r.main), r.base ? send(r.base) : null]);
    setResult({ main, base, changes: r.changes, demand: r.demand });
    showResult();
  });
  const [saved, setSaved] = useKept<Saved[]>("simulator.saved", []);
  const set = (patch: Partial<Form>) => setForm({ ...form, ...patch });
  return (
    <Page title="Restaurant Simulator" intro="Can my restaurant handle the expected orders with its current kitchen, inventory and staffing? Run a service on a copy of your records and see.">
      <Async res={snapshot} label="Reading your current records">
        {(snap) => {
          const short = shortRoles(snap), low = snap.stock.filter((s) => Number(s.quantity) < Number(s.reorder_level));
          if (!snap.dishes.length || !snap.stations.length) return <Notice tone="info" title="Something is missing.">The simulator needs a menu and kitchen stations. <a href="#/setup">Add them under Restaurant Data</a>, then come back.</Notice>;
          return (
            <>
            <CapacityCard minutes={form.minutes} policy={form.policy} short={short.length > 0} use={(rate, full) => { set({ demand: "own", rate, team: full ? "minimum" : "now" }); document.getElementById("simulate")?.scrollIntoView?.({ block: "start" }); }} />
            <form id="simulate" className="stack anchored" style={{ gap: "var(--gap)" }} onSubmit={(e) => { e.preventDefault(); void run.go(snap); }}>
              <Step no={1} title="Choose the period"><div className="form"><PeriodField value={form.minutes} onChange={(minutes) => set({ minutes })} /></div></Step>
              <Step no={2} title="How many orders do you expect?">
                <div className="form">
                  <Field label="Expected orders" hint={`${plural(Object.keys(snap.pending).length, "order")} waiting now and ${Object.keys(snap.preparing).length} in preparation are always included.`}><select value={form.demand} onChange={(e) => set({ demand: e.target.value })}>{Object.entries(DEMAND).map(([k, d]) => <option key={k} value={k}>{d.label}</option>)}</select></Field>
                  {form.demand === "own" && <NumberField label="New orders an hour" hint="0 means no new orders." min={0} max={120} value={form.rate} onChange={(v) => set({ rate: Number(v) })} />}
                </div>
                <p className="muted" style={{ marginBottom: 0 }}>These rates are assumptions. Your sales history is not linked to this menu, so <a href="#/forecasting">Expected Sales</a> is not used here.</p>
              </Step>
              <Step no={3} title="Check the kitchen, stock and team">
                <ul className="list" style={{ marginTop: 0 }}>
                  <li><strong>Orders each station can cook at once:</strong> {snap.stations.map((s) => `${String(s.station)} ${String(s.capacity)}`).join(", ")}.</li>
                  <li><strong>Stock:</strong> {low.length ? `${low.map((s) => String(s.ingredient)).join(", ")} below the reorder level.` : "nothing below the reorder level."}</li>
                  <li><strong>Team available:</strong> {snap.staffing.map((s) => `${plural(Number(s.available), String(s.role))}${s.minimum == null ? "" : ` (your minimum is ${String(s.minimum)})`}`).join(", ") || "not recorded"}.</li>
                </ul>
                {short.length > 0 && form.team === "now" && <Notice tone="warn" title="Your team is below the minimum you set">({short.map(readable).join("; ")}), so no order can start in the simulation.<div className="notice-step"><Button onClick={() => set({ team: "minimum" })}>Assume the minimum team</Button></div></Notice>}
                <Advanced title="Change something and compare" open={form.team !== "now" || !!form.station || !!form.ingredient || form.stock !== "all" || undefined}>
                  <div className="form">
                    <Field label="Team"><select value={form.team} onChange={(e) => set({ team: e.target.value as Form["team"] })}><option value="now">As available now</option>{short.length > 0 && <option value="minimum">Your minimum team present</option>}</select></Field>
                    <Field label="Stock"><select value={form.stock} onChange={(e) => set({ stock: e.target.value })}><option value="all">As recorded</option><option value="0.5">Half of it</option><option value="0.25">A quarter of it</option></select></Field>
                    <Field label="More room at a station"><select value={form.station} onChange={(e) => set({ station: e.target.value })}><option value="">No change</option>{snap.stations.map((s) => <option key={String(s.station)}>{String(s.station)}</option>)}</select></Field>
                    {form.station && <Field label="How many more orders at once"><select value={form.slots} onChange={(e) => set({ slots: Number(e.target.value) })}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</select></Field>}
                    <Field label="A delivery arrives"><select value={form.ingredient} onChange={(e) => set({ ingredient: e.target.value })}><option value="">None</option>{snap.stock.map((s) => <option key={String(s.ingredient)}>{String(s.ingredient)}</option>)}</select></Field>
                    {form.ingredient && <><NumberField label={`Amount (${String(snap.stock.find((s) => s.ingredient === form.ingredient)?.unit ?? "")})`} min={0.1} max={10000} step="any" value={form.amount} onChange={(v) => set({ amount: Number(v) })} />
                      <NumberField label="After how many minutes" min={0} max={720} value={form.after} onChange={(v) => set({ after: Number(v) })} /></>}
                  </div>
                </Advanced>
                <Advanced><div className="form"><PracticeField value={form.policy} onChange={(policy) => set({ policy })} /><RunsField value={form.runs} onChange={(runs) => set({ runs })} /></div></Advanced>
              </Step>
              <Step no={4} title="Run the service">
                <div className="row"><Button variant="primary" type="submit" busy={run.busy}>Run the simulation</Button><span className="muted">Records read {dateTime(snap.read_at)}. Nothing in the restaurant changes.</span></div>
                {run.error && <Notice tone="bad" title="The simulation could not be run.">{run.error}</Notice>}
              </Step>
            </form>
            </>
          );
        }}
      </Async>
      {result && <Outcome {...result} snap={snapshot.data} kept={saved.length} keep={(one) => setSaved([...saved, { ...one, id: (saved.at(-1)?.id ?? 0) + 1 }].slice(-4))} />}
      {saved.length > 0 && (
        <Card title={`Runs you kept (${saved.length})`} actions={<Button variant="ghost" onClick={() => setSaved([])}>Clear</Button>}>
          <Compare candidates={saved.map((s) => ({ key: String(s.id), title: s.title, summary: s.summary }))} />
          {saved.length === 1 && <p className="muted">Change something above, run again and keep that one too to compare them.</p>}
          {new Set(saved.map((s) => s.fingerprint)).size > 1 && <Notice tone="warn">Your records changed between these runs, so part of the difference may come from that.</Notice>}
          <p className="muted" style={{ marginBottom: 0 }}>Kept until you sign out. Up to four runs; the oldest makes room. Compare runs over the same length of time.</p>
        </Card>
      )}
      <Related links={[{ to: "scheduling", label: "Kitchen Order Planning", why: "Which order to start next, and why" }, { to: "what-if", label: "Try a Scenario", why: "One change at a time, explained in words" }, { to: "agents?goal=weekend", label: "Prepare for a busy weekend", why: "A list of things to do" }]} />
    </Page>
  );
}

/** The question owners ask first: how many orders an hour before the kitchen falls behind? One answer, and a picture of where it turns. */
function CapacityCard({ minutes, policy, short, use }: { minutes: number; policy: Policy; short: boolean; use: (rate: number, full: boolean) => void }) {
  const [full, setFull] = useState(short);
  const [result, setResult] = useKept<S["Capacity"] | null>("simulator.capacity", null);
  const find = useAction(async () => { setResult(null); setResult(await api<S["Capacity"]>("/simulation/capacity", { method: "POST", body: { minutes, policy, full_team: full }, timeoutMs: 60_000 })); });
  const holds = result?.held_by.map((h) => h.replace("stock of", "more")) ?? [];
  return (
    <Card title="How many orders can we handle?" actions={result && <Kind kind="simulated" />}>
      <p className="muted" style={{ marginTop: 0 }}>Tries a service of {period(minutes)} at six order rates, with the stock, stations and team in your records.</p>
      {short && <label className="check" style={{ marginBottom: 10 }}><input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} />Assume your minimum team is present (it is not complete now)</label>}
      <div className="row"><Button variant={result ? "secondary" : "primary"} busy={find.busy} onClick={() => void find.go()}>{result ? "Check again" : "Find our limit"}</Button></div>
      {find.error && <Notice tone="bad" title="The limit could not be worked out.">{find.error}</Notice>}
      {result && (
        <div className="stack" aria-live="polite" style={{ marginTop: 14 }}>
          <p className="verdict">{result.keeps_up_to === null ? `In this simulation the kitchen falls behind even at ${result.loads[0].rate} orders an hour.` : result.falls_behind_at === null ? `In this simulation the kitchen keeps up at every rate tried, up to ${result.keeps_up_to} orders an hour.` : `In this simulation the kitchen keeps up at ${result.keeps_up_to} orders an hour and falls behind at ${result.falls_behind_at}.`}</p>
          {holds.length > 0 && <p style={{ margin: 0 }}>What holds orders back first: {holds.join(", ")}. {result.held_by[0].startsWith("stock of") ? <a href="#/agents?goal=low_stock">Plan what to reorder</a> : <a href="#/scheduling">Compare other orders of work</a>}</p>}
          <ul className="loads" aria-label="Result at each order rate">{result.loads.map((l) => { const share = l.orders ? Math.round((100 * l.completed) / l.orders) : 0; return (
            <li key={l.rate} className={l.copes ? "ok" : "over"}>
              <strong>{l.rate} an hour</strong><Badge tone={l.copes ? "good" : "warn"}>{l.copes ? "Keeps up" : "Falls behind"}</Badge>
              <span className="meter" aria-hidden="true"><span style={{ width: `${share}%` }} /></span>
              <span className="muted">{num(l.completed, 0)} of {num(l.orders, 0)} finished{l.mean_wait === null ? "" : `, ${num(l.mean_wait, 0)} min wait`}</span>
              <Button variant="ghost" onClick={() => use(l.rate, result.assumed_team.length > 0)} aria-label={`Look closer at ${l.rate} orders an hour`}>Look closer</Button>
            </li>); })}</ul>
          <p className="muted" style={{ margin: 0 }}>Over {period(result.minutes)}, averages of {result.runs} runs{result.assumed_team.length ? `, assuming your minimum team (${result.assumed_team.join(", ")})` : ""}. “Keeps up” means three quarters of the orders finished and an average wait under 15 minutes. It is a simulation, not a promise, and has not been checked against timed service.</p>
        </div>
      )}
    </Card>
  );
}

/** What held orders back, counted from the orders that never started in the example run. */
function reasons(one: S["Run"]) {
  const out = new Map<string, number>();
  for (const u of one.unserved) for (const w of u.waiting_for as string[]) out.set(w, (out.get(w) ?? 0) + 1);
  return [...out].sort((a, b) => b[1] - a[1]);
}
function cumulative(run: S["Run"], kind: string, from: number): Point[] {
  const at = new Map<string, number>(); let n = from;
  at.set("0", from);
  for (const e of run.timeline) if (e.kind === kind) at.set(String(Math.round(e.minute)), ++n);
  return [...at].map(([x, y]) => ({ x, y }));
}
/** Two step curves on the same minutes, so both can be read at any point. */
function together(a: Point[], b: Point[], end: number): [Point[], Point[]] {
  const xs = [...new Set([...a, ...b].map((p) => p.x).concat(String(end)))].sort((x, y) => Number(x) - Number(y));
  const fill = (s: Point[]) => { const known = new Map(s.map((p) => [p.x, p.y])); let last: number | null = 0; return xs.map((x) => ({ x, y: (last = known.get(x) ?? last) })); };
  return [fill(a), fill(b)];
}

function Outcome({ main, base, changes, demand, snap, keep, kept }: { main: Run; base: Run | null; changes: string[]; demand: string; snap?: Snapshot; kept: number; keep: (s: Omit<Saved, "id">) => void }) {
  const [done1, setDone1] = useState<Run | null>(null);
  const [tab, setTab] = useState("");
  const s = main.results[0].summary as Summary, one = main.examples[0], old = base?.results[0].summary as Summary | undefined;
  const total = mean(s, "orders") ?? 0, done = mean(s, "completed") ?? 0, wait = mean(s, "mean_wait") ?? 0, left = mean(s, "waiting_at_end") ?? 0;
  const open = snap ? Object.keys(snap.pending).length : 0, held = reasons(one);
  const team = held.some(([r]) => r.includes("staffing minimum")) && !(mean(s, "started") ?? 0);
  // The same plain reading of the averages as in Try a Scenario: three quarters finished and a short wait. It is not a target the restaurant set.
  const copes = total > 0 && done >= 0.75 * total && wait < 15;
  const full = one.stations.filter((x) => (x.utilization_percent ?? 0) >= 85).sort((a, b) => (b.utilization_percent ?? 0) - (a.utilization_percent ?? 0));
  const ran = held.filter(([r]) => r.startsWith("stock of ")).map(([r]) => r.replace("stock of ", ""));
  const verdict = team ? "No order could start, because your team is below the minimum you set."
    : !total ? "There would be nothing to cook: no order is open and none arrives."
      : copes ? "Yes. In this simulation your restaurant keeps up." : "Not comfortably. In this simulation the kitchen falls behind.";
  const todo = [
    ...(team ? [<>Find cover, or change the minimum under <a href="#/operations">Alerts & Approvals</a>.</>] : []),
    ...(ran.length && !team ? [<>Order {ran.join(" and ")}: orders waited because {ran.length > 1 ? "they" : "it"} ran short. <a href="#/agents?goal=low_stock">Plan what to reorder</a></>] : []),
    ...(!copes && !team && full.length ? [<>{full[0].station} is the tightest point, in use {num(full[0].utilization_percent, 0)}% of the time. Try more room there in step 3, or <a href="#/scheduling">another order of work</a>.</>] : []),
  ];
  const [arrived, finished] = together(cumulative(one, "arrival", open), cumulative(one, "complete", 0), main.scenario.minutes);
  const minute = (v: string) => `${v} min`, extra = main.examples.find((r) => r.policy === tab) ?? one;
  return (
    <section id="result" className="stack" style={{ gap: "var(--gap)" }} aria-label="Step 5: Understand the result" aria-live="polite">
      <Card title="5. What the simulation shows">
        <div className="stack">
          <ResultHead scenario={`Over ${period(main.scenario.minutes)}, ${demand}${changes.length ? `, with ${changes.join(", ")}` : ""}. ${main.seeds.length > 1 ? `Averages of ${main.seeds.length} runs.` : "One run."}`} fingerprint={main.snapshot_fingerprint} snapshot={snap} />
          <p className="verdict">{verdict}</p>
          {todo.length > 0 && <List items={todo} />}
          <div className="row"><Button disabled={done1 === main} onClick={() => { keep({ title: `${period(main.scenario.minutes)}, ${demand}${changes.length ? `, ${changes.join(", ")}` : ""}`, summary: s, fingerprint: main.snapshot_fingerprint }); setDone1(main); }}>{done1 === main ? "Kept below" : kept ? "Keep this run too" : "Keep this run to compare"}</Button></div>
          <div className="kpis">
            <Stat label="Orders to cook" value={num(total, 0)} hint="open now and arriving" />
            <Stat label="Finished" value={num(done, 0)} hint={total ? `${num((100 * done) / total, 0)}% of them` : undefined} tone={copes ? "good" : "warn"} />
            <Stat label="Still waiting at the end" value={num(left, 0)} tone={left >= 1 ? "warn" : "good"} />
            <Stat label="Average wait to start" value={mean(s, "mean_wait") === null ? "n/a" : `${num(wait, 0)} min`} hint={mean(s, "max_wait") === null ? undefined : `longest ${num(mean(s, "max_wait"), 0)} min`} />
          </div>
        </div>
      </Card>
      {old && <Card title="Your change, compared with today's restaurant"><SideBySide a={old} b={s} names={["As it is today", "With your change"]} /><p className="muted" style={{ marginBottom: 0 }}>Both met the same orders. Your change: {changes.join(", ")}.</p></Card>}
      {total > 0 && <Grid min={340}>
        <Card title="Orders arriving and finished"><Lines label="Orders placed and orders finished so far, by minute, in one run" yLabel="Orders so far, one run" xLabel={minute} series={[{ name: "Arrived", tone: "a", points: arrived }, { name: "Finished", tone: "b", points: finished }]} /></Card>
        <Card title="The queue over time"><Lines label="Orders waiting and in preparation by minute, in one run" yLabel="Orders at that moment, one run" xLabel={(v) => `${num(Number(v), 0)} min`} series={[
          { name: "Waiting", tone: "b", points: one.queue.map((q) => ({ x: String(q.minute), y: q.waiting })) }, { name: "Being prepared", tone: "a", points: one.queue.map((q) => ({ x: String(q.minute), y: q.preparing })) }]} /></Card>
        <Card title="How busy each station is"><Bars max={100} label="Share of the time each station is in use, in one run" format={(n) => `${num(n, 0)}%`} rows={one.stations.map((x) => ({ label: `${x.station} (${x.capacity})`, value: x.utilization_percent ?? 0 }))} /></Card>
        <Card title="What held orders back">{held.length === 0 ? <Notice tone="good">Every order started before the end.</Notice>
          : <ul className="feed">{held.slice(0, 6).map(([r, n]) => <li key={r}><Badge tone="warn">{plural(n, "order")}</Badge><span>waiting for {r.replace("stock of", "more")}</span><span className="when" /></li>)}</ul>}</Card>
      </Grid>}
      <div className="card">
        <Advanced title="Ingredients used"><DataTable rows={one.stock} rowKey={(x) => x.ingredient} caption="Ingredients used in one run" pageSize={10} columns={[
          { key: "ingredient", label: "Ingredient" }, { key: "start", label: "At the start", align: "right", render: (x) => qty(x.start, x.unit) }, { key: "used", label: "Used", align: "right", render: (x) => qty(x.used, x.unit) },
          { key: "delivered", label: "Delivered", align: "right", render: (x) => qty(x.delivered, x.unit) }, { key: "end", label: "Left", align: "right", render: (x) => qty(x.end, x.unit) },
          { key: "below_reorder_level", label: "Level", render: (x) => (x.below_reorder_level ? <Badge tone="bad">Reorder</Badge> : <Badge tone="good">Enough</Badge>) }]} /></Advanced>
        <Advanced title="What is recorded, assumed and not covered">
          <p className="muted" style={{ margin: 0 }}><Kind kind="observed" /> your open orders, stock, stations, recipes and team. <Kind kind="simulated" /> everything on this result. It is not a promise about a real evening, and it has not been checked against timed service in your kitchen.</p>
          <Assumptions items={main.assumptions} notes={main.unsupported} />
        </Advanced>
        <Advanced title="Other ways of choosing the next order (advanced)">
          <Compare candidates={main.results.map((r) => ({ key: r.policy, title: policyName(r.policy), summary: r.summary as Summary }))} />
          <p className="muted" style={{ margin: 0 }}>Average ± spread over {plural(main.seeds.length, "run")}. An order that never started counts its wait up to the end. <a href="#/scheduling">Compare them in Kitchen Order Planning</a>.</p>
        </Advanced>
        <Advanced title="Minute by minute (advanced)">
          <Field label="Way of working"><select value={extra.policy} onChange={(e) => setTab(e.target.value)}>{main.examples.map((r) => <option key={r.policy} value={r.policy}>{policyName(r.policy)}</option>)}</select></Field>
          <p className="muted" style={{ margin: 0 }}>{extra.violations.length ? `Limits broken: ${extra.violations.join("; ")}` : "No limit was broken."}</p>
          <DataTable rows={extra.timeline} rowKey={(_, i) => i} caption="Events" pageSize={15} columns={[
            { key: "minute", label: "Minute", align: "right", render: (e) => num(e.minute, 1) }, { key: "kind", label: "Event", value: (e) => words(e.kind) }, { key: "subject", label: "What" }, { key: "detail", label: "Detail" }]} />
        </Advanced>
      </div>
    </section>
  );
}
