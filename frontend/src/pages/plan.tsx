import { useEffect, useRef, useState } from "react";
import { api, type S } from "../api/client";
import { DataTable } from "../components/table";
import { Advanced, AnswerText, Badge, Button, Card, Choice, Grid, Kind, List, Notice, Page, Related } from "../components/ui";
import { num, tidy, words } from "../lib/format";
import { routeParam, showResult, useAction, useResource } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { copyText } from "../lib/share";
import { NAV } from "../nav";
import { Trace } from "./assistant";

type Plan = S["GoalPlan"];
type Work = S["CollaborationAnswer"];
type Key = S["GoalCard"]["key"];
const ICON: Record<Key, string> = { tonight: "moon", tomorrow: "sun", delays: "clock", low_stock: "inventory", weekend: "forecasting", staff: "staff", business: "sales", waste: "alert" };
const pageName = (id: string) => NAV.find((n) => n.id === id)?.label ?? words(id);

/* Smart Planning (technical name: agent workspace, multi-agent collaboration): one plan per business goal, from the departments' own reports. */

export default function Planning() {
  const goals = useResource("goals", () => api<S["GoalCard"][]>("/agents/goals"));
  const [plan, setPlan] = useKept<Plan | null>("plan.result", null);
  const [work, setWork] = useKept<Work | null>("plan.work", null);
  const [ticked, setTicked] = useKept<number[]>("plan.ticked", []);
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<Key | null>(null);
  const make = useAction(async (body: { goal?: Key; message?: string }) => {
    setPlan(null); setWork(null); setTicked([]); setAsked(body.goal ?? null);
    const made = await api<Plan>("/agents/goals", { method: "POST", body, timeoutMs: 90_000 });
    setPlan(made);
    showResult();
    // The order of work for the open orders comes from the departments' joint plan. The goal's own plan stands without it.
    if (made.orders) setWork(await api<Work>("/agents/collaborate", { method: "POST", body: { message: "Plan the open orders", assist: false }, timeoutMs: 120_000 }).catch(() => null));
  });
  const started = useRef(false);
  useEffect(() => {
    const goal = routeParam("goal") as Key;
    if (started.current || !(goal in ICON)) return;
    started.current = true;
    void make.go({ goal });
  }, [make]);
  const chosen = plan?.goal ?? asked;
  return (
    <Page title="Smart Planning" intro="Choose what you want to achieve. L'Atelier reads your kitchen, stock, team and sales records and gives you one plan. It never orders, starts or changes anything itself.">
      <div className="choices" role="group" aria-label="Goals">
        {(goals.data ?? []).map((g) => <Choice key={g.key} icon={ICON[g.key]} title={g.title} text={g.question} selected={chosen === g.key} disabled={make.busy} onClick={() => void make.go({ goal: g.key })} />)}
      </div>
      {goals.error && <Notice tone="bad">{goals.error} <Button variant="ghost" onClick={goals.reload}>Try again</Button></Notice>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (text.trim()) void make.go({ message: text.trim() }); }}>
        <input aria-label="Your own goal" value={text} maxLength={1500} placeholder="Or say it yourself: we have a party of 40 on Saturday" onChange={(e) => setText(e.target.value)} style={{ flex: "1 1 280px", width: "auto" }} />
        <Button type="submit" busy={make.busy && !asked} disabled={!text.trim() || make.busy}>Make a plan</Button>
      </form>
      {make.busy && !plan && <Card><p role="status" style={{ margin: 0 }}><span className="spinner" aria-hidden="true" /> Reading your kitchen, stock, team and sales records…</p></Card>}
      {make.error && <Notice tone="bad" title="The plan could not be made.">{make.error}</Notice>}
      {plan && <span id="result" className="anchor" />}
      {plan && plan.status !== "planned" && (
        <Card title={plan.status === "clarify" ? "One question first" : "Not possible"}>
          <p style={{ marginTop: 0 }}>{plan.reply}</p>
          {plan.choices.length > 0 && <div className="chips">{plan.choices.map((c) => <button type="button" key={c.key} className="chip" onClick={() => void make.go({ goal: c.key })}>{c.title}</button>)}</div>}
        </Card>
      )}
      {plan?.status === "planned" && <Result plan={plan} work={work} waiting={make.busy} ticked={ticked} setTicked={setTicked} />}
      <Related links={[
        { to: "what-if", label: "Try a Scenario", why: "What would a busy evening or a late supplier mean?" }, { to: "twin", label: "Restaurant Simulator", why: "Can the kitchen handle the expected orders?" },
        { to: "operations", label: "Alerts & Approvals", why: "Suggestions waiting for a decision" },
      ]} />
    </Page>
  );
}

const WHEN: [S["Step"]["priority"], string, string][] = [["now", "Do now", "Service depends on it"], ["today", "Today", "Before it becomes urgent"], ["later", "When there is time", "Worth doing, not pressing"]];

function Result({ plan, work, waiting, ticked, setTicked }: { plan: Plan; work: Work | null; waiting: boolean; ticked: number[]; setTicked: (v: number[]) => void }) {
  const urgent = plan.concerns.filter((c) => c.urgent);
  const [copied, setCopied] = useState<string | null>(null);
  const groups = WHEN.map(([key, title, why]) => ({ key, title, why, steps: plan.steps.map((s, i) => ({ s, i })).filter(({ s }) => s.priority === key) })).filter((g) => g.steps.length);
  const copy = async () => {
    const text = [plan.title, tidy(plan.reply).replace(/\*\*/g, ""), ...groups.map((g) => `${g.title}\n${g.steps.map(({ s, i }) => `${ticked.includes(i) ? "[x]" : "[ ]"} ${tidy(s.action)} (${s.who})`).join("\n")}`)].join("\n\n");
    setCopied((await copyText(text)) ? "Plan copied." : "Your browser does not allow copying here.");
  };
  return (
    <>
      <Card title={plan.title} actions={<Kind kind="recommendation" />}>
        <p className="verdict" aria-live="polite">{tidy(plan.reply)}</p>
        <div className="board" style={{ marginTop: 16 }}>
          <section aria-label="Right now"><h3>Right now</h3><List items={plan.situation.map((s) => tidy(s))} /></section>
          {plan.concerns.length > 0 && <section aria-label="Concerns"><h3>What to watch</h3>
            <ul className="feed">{[...urgent, ...plan.concerns.filter((c) => !c.urgent)].map((c) => <li key={c.text}><Badge tone={c.urgent ? "bad" : "warn"}>{c.urgent ? "Fix first" : "Watch"}</Badge><AnswerText text={c.text} style={{ margin: 0 }} /><span className="when" /></li>)}</ul></section>}
        </div>
      </Card>
      <Card className="todo" title={plan.steps.length ? "What to do" : "Nothing to do right now"} actions={plan.steps.length > 0 && <div className="row"><span className="muted" role="status">{copied ?? `${ticked.length} of ${plan.steps.length} done`}</span><Button onClick={() => void copy()}>Copy</Button><Button onClick={() => window.print()}>Print</Button></div>}>
        {plan.steps.length === 0 ? <p className="muted" style={{ margin: 0 }}>The records show nothing that needs a step for this goal.</p> : (
          <>{groups.map((g) => <section key={g.key} className={"when-group " + g.key} aria-label={g.title}><h3>{g.title} <span className="muted">{g.why}</span></h3><ol className="plan-steps ticks">{g.steps.map(({ s, i }) => (
            <li key={i} className={ticked.includes(i) ? "ticked" : undefined}><input type="checkbox" aria-label={`Done: ${tidy(s.action)}`} checked={ticked.includes(i)} onChange={(e) => setTicked(e.target.checked ? [...ticked, i] : ticked.filter((x) => x !== i))} /><div>
              <strong>{tidy(s.action)}</strong> <Badge>{s.who}</Badge>
              <p>{tidy(s.why)}{s.benefit && <> <span className="muted">{tidy(s.benefit)}</span></>}</p>
              <p className="muted" style={{ fontSize: ".87rem" }}>{s.approval}{s.page && <> <a href={"#/" + s.page}>Open {pageName(s.page)}</a></>}</p>
            </div></li>
          ))}</ol></section>)}<p className="muted" style={{ margin: "12px 0 0" }}>Ticks are your own reminder while you are signed in. They change no record.</p></>
        )}
      </Card>
      {plan.orders && (waiting && !work ? <p className="muted" role="status">Working out the order of work for the open orders…</p> : work && work.status === "planned" && work.plans.length > 0 && <OrderOfWork work={work} />)}
      <div className="card">
        {plan.unknown.length > 0 && <Advanced title={`What the records don't say (${plan.unknown.length})`} open><List items={plan.unknown.map((u) => tidy(u))} /></Advanced>}
        <Advanced title={`Where this comes from (${plan.evidence.length} ${plan.evidence.length === 1 ? "record" : "records"})`}>
          <List items={plan.evidence.map((e) => <><span className="muted">{e.source}</span>: {tidy(e.detail)}</>)} />
          {plan.limitations.length > 0 && <List items={plan.limitations.map((l) => tidy(l))} />}
        </Advanced>
        <Advanced title="How the plan was made (advanced)">
          <p className="muted" style={{ margin: 0 }}>Departments read: {plan.departments.map(words).join(", ") || "none"}. These are the recorded steps, not a model's reasoning.</p>
          <Trace events={plan.agent_trace} />
          {work && <Departments work={work} />}
        </Advanced>
      </div>
    </>
  );
}

const LABEL: Record<string, string> = { hold: "Wait for a decision", oldest_first: "Oldest order first", most_orders: "As many orders as possible", protect_stock: "Protect stock" };
/** The order of work for the open orders: the departments' first plan that keeps every hard limit, with the choice to send it for approval. */
function OrderOfWork({ work }: { work: Work }) {
  const best = work.plans.find((p) => p.feasibility !== "infeasible") ?? work.plans[0];
  const [pick, setPick] = useState(best.key);
  const [sent, setSent] = useState<Record<string, string>>({});
  const p = work.plans.find((x) => x.key === pick) ?? best;
  const submit = useAction(async () => {
    const made = await api<{ proposal: number }>("/monitor/plans", { method: "POST", body: { work: work.work, plan: p.key, fingerprint: p.fingerprint }, timeoutMs: 45_000 });
    setSent((s) => ({ ...s, [p.key]: `Suggestion ${made.proposal} is waiting for a decision.` }));
  });
  return (
    <Card title="The open orders: what to start first" actions={work.plans.length > 1 && <label className="row"><span className="muted">Way of working</span><select style={{ width: "auto" }} value={p.key} onChange={(e) => setPick(e.target.value)}>{work.plans.map((x) => <option key={x.key} value={x.key}>{LABEL[x.key] ?? words(x.key)}</option>)}</select></label>}>
      <p className="muted" style={{ marginTop: 0 }}>{p.key === "hold" ? "Something needs your decision before the kitchen starts these orders." : p.description}</p>
      <Grid min={260}>
        <section><h3>Start now</h3>{p.start.length ? <List items={p.start.map((x) => x.subject)} /> : <p className="muted">Nothing yet: settle the points under “Wait” first.</p>}</section>
        {p.deferred.length > 0 && <section><h3>Wait</h3><List items={p.deferred.map((x) => `${x.subject}: needs ${x.waiting_for.join(", ")}`)} /></section>}
      </Grid>
      {p.feasibility === "infeasible" ? <Notice tone="warn">This would break a recorded limit, so it cannot be sent for approval.</Notice>
        : sent[p.key] ? <Notice tone="good">{sent[p.key]} <a href="#/operations">Open Alerts & Approvals</a></Notice>
          : p.start.length > 0 && <div className="row" style={{ marginTop: 10 }}><Button busy={submit.busy} onClick={() => void submit.go()}>Send for approval</Button><span className="muted">Kitchen staff still start each order themselves.</span></div>}
      {submit.error && <Notice tone="bad">{submit.error}</Notice>}
    </Card>
  );
}

/** The departments' proposals, conflicts and messages behind the order of work. */
function Departments({ work }: { work: Work }) {
  return (
    <>
      <h3>How the departments agreed on the order of work ({work.rounds} {work.rounds === 1 ? "round" : "rounds"})</h3>
      <DataTable rows={work.conflicts} rowKey={(c) => c.id} caption="Conflicts" empty="No conflicts between the departments." columns={[
        { key: "kind", label: "Conflict", render: (c) => words(c.kind) }, { key: "resource", label: "About" }, { key: "required", label: "Needed" }, { key: "available", label: "Available" },
        { key: "status", label: "Status", render: (c) => <Badge tone={c.status === "unresolved" ? "bad" : c.status === "resolved" ? "good" : "warn"}>{words(c.status)}</Badge> }, { key: "resolution", label: "Resolution" },
      ]} />
      <DataTable rows={work.plans.flatMap((p) => p.checks.map((c) => ({ ...c, plan: LABEL[p.key] ?? words(p.key) })))} rowKey={(_, i) => i} pageSize={8} caption="Limits checked" columns={[
        { key: "plan", label: "Way of working" }, { key: "constraint", label: "Limit", render: (c) => words(c.constraint) }, { key: "resource", label: "About" }, { key: "required", label: "Needed" }, { key: "limit", label: "Limit value" }, { key: "status", label: "Result", render: (c) => words(c.status) },
      ]} />
      <DataTable rows={work.proposals} rowKey={(p) => p.id} pageSize={8} caption="Proposals" empty="No proposals." columns={[
        { key: "agent", label: "Department", render: (p) => words(p.agent) }, { key: "action", label: "Action", render: (p) => words(p.action) }, { key: "subject", label: "About" }, { key: "quantity", label: "Quantity" },
        { key: "needs", label: "Needs", value: (p) => p.needs.map((n) => `${n.amount} ${n.unit} ${n.resource}`).join(", ") }, { key: "status", label: "Status", render: (p) => words(p.status) },
      ]} />
      {work.revisions.length > 0 && <DataTable rows={work.revisions} rowKey={(_, i) => i} caption="Revisions" columns={[
        { key: "round", label: "Round" }, { key: "agent", label: "Department", render: (r) => words(r.agent) }, { key: "before", label: "Before" }, { key: "after", label: "After" }, { key: "because_of", label: "Because of", value: (r) => r.because_of.join(", ") },
      ]} />}
      <DataTable rows={work.messages} rowKey={(_, i) => i} pageSize={8} caption="Messages between departments" empty="No messages." columns={[
        { key: "round", label: "Round" }, { key: "sender", label: "From", render: (m) => words(m.sender) }, { key: "recipient", label: "To", render: (m) => words(m.recipient) }, { key: "text", label: "Message" },
      ]} />
      {work.unknowns.length > 0 && <List items={work.unknowns} />}
      <p className="muted" style={{ margin: 0 }}>{num(work.evidence.length, 0)} records read for the order of work.</p>
    </>
  );
}
