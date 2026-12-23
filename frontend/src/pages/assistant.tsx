import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError, type S } from "../api/client";
import type { AgentCard } from "../api/types";
import { DataTable } from "../components/table";
import { Async, Badge, Button, Card, Empty, Field, Grid, Kind, List, Notice, Page, Pairs, AnswerText, Tabs, type Tone } from "../components/ui";
import { num, words } from "../lib/format";
import { useAction, useResource } from "../lib/hooks";

export default function Assistant({ route }: { route: string }) {
  return route === "agents" ? <Workspace /> : <Manager />;
}

type Answer = S["AssistantAnswer"];
type Length = Answer["detail"];
const LENGTHS: [Length, string][] = [["brief", "Brief"], ["standard", "Standard"], ["detailed", "Detailed"]];
// Kept in memory while the app is open, like the theme: the frontend stores nothing in the browser.
let chosenLength: Length = "standard";
interface Turn { question: string; answer?: Answer; error?: string; retry?: boolean }

const COMPLETION: Record<string, [string, Tone]> = {
  complete: ["Complete", "good"], partial: ["Partly answered", "warn"], missing: ["Not in the records", "warn"], failed: ["Could not be answered", "bad"],
  unauthorized: ["Not allowed for your role", "bad"], clarify: ["Needs clarifying", "info"],
};
const AGENT_STATE: Record<string, string> = { not_required: "Not needed", complete: "Done", partial: "Partly done", failed: "Failed", missing: "No records", unauthorized: "Not allowed", timeout: "Timed out" };
const START: [string, string[]][] = [
  ["Service now", ["What needs attention right now?", "Are any orders blocked?", "How busy is the kitchen?"]],
  ["Stock and staff", ["Which ingredients should we reorder?", "Who is available today?"]],
  ["Sales and demand", ["What will demand look like next week?", "What were our best-selling dishes last month?"]],
];
const AGENT_TONE: Record<string, Tone> = { complete: "good", executed: "good", partial: "warn", failed: "bad", missing: "warn", unauthorized: "bad", timeout: "bad" };

/** Whether a fact is recorded, forecast or simulated. Anything else the assistant states is read from the records. */
function factKind(kind: string): "forecast" | "simulated" | "observed" {
  return /forecast/.test(kind) ? "forecast" : /simulat/.test(kind) ? "simulated" : "observed";
}

function Manager() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [memory, setMemory] = useState(false);
  const [length, setLength] = useState<Length>(chosenLength);
  const chooseLength = (v: Length) => { chosenLength = v; setLength(v); };
  const stopper = useRef<AbortController | null>(null);
  const suggested = useResource("assistant-suggestions", () => api<S["Suggestions"]>("/agents/assistant/suggestions", { timeoutMs: 10_000 }));
  const start: [string, string[]][] = suggested.data?.questions.length ? [["Suggested for your restaurant", suggested.data.questions]] : START;
  const ask = useAction(async (question: string) => {
    const context = [...turns].reverse().find((t) => t.answer)?.answer?.context ?? null;
    setTurns((all) => [...all, { question }]);
    const control = new AbortController();
    stopper.current = control;
    try {
      const answer = await api<Answer>("/agents/assistant", { method: "POST", body: { message: question, context, use_memory: memory, detail: length }, timeoutMs: 90_000, signal: control.signal });
      setTurns((all) => all.map((t, i) => (i === all.length - 1 ? { ...t, answer } : t)));
    } catch (e) {
      // Stopped, unreachable, timed out or a temporary server failure can be tried again; a refused or invalid request cannot.
      const status = e instanceof ApiError ? e.status : 0;
      const error = status === -1 ? "You stopped this answer." : (e as Error).message;
      setTurns((all) => all.map((t, i) => (i === all.length - 1 ? { ...t, error, retry: status <= 0 || status === 429 || status >= 500 } : t)));
    } finally {
      stopper.current = null;
    }
  });
  const send = (q: string) => { const question = q.trim(); if (!question || ask.busy) return; setText(""); void ask.go(question.slice(0, 2000)); };
  const retry = (i: number) => { if (ask.busy) return; const { question } = turns[i]; setTurns((all) => all.filter((_, j) => j !== i)); void ask.go(question); };
  const last = turns.at(-1)?.answer;
  return (
    <Page title="Ask L'Atelier" intro="Ask about orders, stock, the kitchen, staff and sales, in your own words. L'Atelier only reads your records and never changes anything."
      actions={turns.length > 0 && <Button variant="ghost" onClick={() => setTurns([])} disabled={ask.busy}>New conversation</Button>}>
      <AiStatus />
      <div className="chat" aria-live="polite">
        {turns.length === 0 && (
          <Card className="welcome">
            <div><span className="eyebrow">Start here</span><h2 style={{ marginTop: 4 }}>What would you like to know about service?</h2>
              <p className="muted" style={{ margin: "4px 0 0" }}>Try one of these, or ask your own question. Follow-ups such as "what about tomorrow?" or "why?" work too.</p></div>
            {start.map(([group, qs]) => (
              <div key={group} className="stack" style={{ gap: 6 }}><strong style={{ fontSize: ".84rem" }}>{group}</strong>
                <div className="chips">{qs.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div></div>
            ))}
          </Card>
        )}
        {turns.map((t, i) => (
          <div key={i} className="stack">
            <div className="turn user"><span className="sr-only">You asked: </span>{t.question}</div>
            {t.answer ? <Reply answer={t.answer} /> : t.error ? (
              <div className="turn assistant"><Notice tone={t.error === "You stopped this answer." ? "info" : "bad"} title="No answer.">{t.error} Nothing was changed.</Notice>
                {t.retry && i === turns.length - 1 && <div><Button onClick={() => retry(i)} disabled={ask.busy}>Try again</Button></div>}</div>
            ) : (
              <div className="turn assistant" aria-busy="true">
                <div className="speaker"><span className="avatar" aria-hidden="true">L</span>L'Atelier</div>
                <div className="thinking" role="status"><span className="dots" aria-hidden="true"><i /><i /><i /></span>Preparing your answer. This can take up to a minute when the local model is used.</div>
                <div><Button variant="ghost" onClick={() => stopper.current?.abort()}>Stop</Button></div>
              </div>
            )}
          </div>
        ))}
        {last && last.suggestions.length > 0 && !ask.busy && <div className="chips" aria-label="Follow-up questions">{last.suggestions.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div>}
      </div>
      <form className="composer" onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
        <label className="sr-only" htmlFor="question">Question</label>
        <textarea id="question" rows={2} maxLength={2000} value={text} placeholder="Ask L'Atelier" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
        <div className="stack" style={{ gap: 4 }}>
          <Button variant="primary" type="submit" busy={ask.busy} disabled={!text.trim()}>Ask</Button>
          <label className="check" style={{ fontSize: ".8rem" }}><input type="checkbox" checked={memory} onChange={(e) => setMemory(e.target.checked)} />Use saved preferences</label>
          <label style={{ fontSize: ".8rem" }}>Answer length{" "}
            <select value={length} onChange={(e) => chooseLength(e.target.value as Length)} aria-label="Answer length">
              {LENGTHS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
            </select>
          </label>
        </div>
      </form>
    </Page>
  );
}

function AiStatus() {
  const health = useResource("ai", () => api<{ status: string; model: string }>("/ai/health", { timeoutMs: 10_000 }));
  if (health.loading && !health.data) return null;
  if (health.error || health.data?.status !== "ok")
    return <Notice tone="warn" title="The local language model is not available">Answers still come from the records by fixed rules; wording and question understanding may be simpler.</Notice>;
  return null;
}

/**
 * One answer, summary first: what is happening, what you could do, how sure it is, then the supporting evidence.
 * Agents, tools, model details and the recorded execution steps are kept in a collapsed advanced section.
 */
function Reply({ answer }: { answer: Answer }) {
  const [label, tone] = COMPLETION[answer.completion] ?? [words(answer.completion), "neutral" as Tone];
  const kinds = new Set(answer.facts.map((f) => factKind(f.kind)));
  const ran = answer.participants.filter((p) => p.status !== "not_required");
  const missing = answer.parts.flatMap((p) => p.missing);
  const id = useId();
  const [more, setMore] = useState(false);
  const sure = [
    ...(answer.completion === "complete" ? [] : [`${label}.`]),
    ...(kinds.has("forecast") ? ["Some figures are expected sales: estimates with a range, not records."] : []),
    ...(kinds.has("simulated") ? ["Some figures come from the Restaurant Simulator, run on a copy of the records."] : []),
    ...missing.map((m) => `Not in the records: ${m}`),
    ...answer.limitations,
  ];
  return (
    <div className="turn assistant">
      <div className="turn-head">
        <div className="speaker"><span className="avatar" aria-hidden="true">L</span>L'Atelier</div>
        {answer.completion !== "complete" && <Badge tone={tone}>{label}</Badge>}{[...kinds].filter((k) => k !== "observed").map((k) => <Kind key={k} kind={k} />)}
      </div>
      <AnswerText text={more && answer.details ? answer.details : answer.reply} />
      {answer.details && <div><Button variant="ghost" onClick={() => setMore((m) => !m)} aria-expanded={more}>{more ? "Show less" : "View details"}</Button></div>}
      {answer.recommendations.length > 0 && (
        <section className="recs" aria-labelledby={id + "todo"}>
          <h3 id={id + "todo"} className="answer-head">What you could do</h3>
          <List items={answer.recommendations.map((r) => <>{r.action} <span className="muted">(source {r.evidence_index + 1})</span></>)} />
          <p className="muted" style={{ margin: "6px 0 0", fontSize: ".82rem" }}>Suggestions only. Nothing is carried out unless a person decides to; decisions are recorded under Alerts & Approvals → Review and Approve.</p>
        </section>
      )}
      {sure.length > 0 && (
        <section aria-label="How sure this is" className="muted" style={{ fontSize: ".86rem" }}>
          <List items={sure} />
        </section>
      )}
      {answer.approved_context.length > 0 && <Notice tone="info" title="Saved preferences used"><List items={answer.approved_context.map((m) => `${words(String(m.kind))}: ${String(m.text)}`)} /></Notice>}
      <Evidence items={answer.evidence} />
      {answer.facts.length > 0 && (
        <details><summary>Figures behind the answer ({answer.facts.length})</summary>
          <DataTable rows={answer.facts} rowKey={(_, i) => i} caption="Facts" pageSize={10} columns={[
            { key: "kind", label: "Type", render: (f) => <span className="row"><Kind kind={factKind(f.kind)} />{words(f.kind)}</span> },
            { key: "subject", label: "About" },
            { key: "values", label: "Values", value: () => "", render: (f) => Object.entries(f.values).map(([k, v]) => `${words(k)}: ${typeof v === "number" ? num(v) : String(v)}`).join("; ") },
            { key: "evidence", label: "Evidence", align: "right", render: (f) => f.evidence + 1 },
          ]} />
        </details>
      )}
      <details className="advanced"><summary>How we found your answer (advanced: {ran.length} {ran.length === 1 ? "agent" : "agents"}, {num(answer.elapsed_ms / 1000, 1)} s)</summary>
        <div className="stack">
          {ran.length > 0 && (
            <div className="agents" aria-label="Agents that took part">
              {ran.map((p) => <span key={p.agent} className={`agent-chip tone-${AGENT_TONE[p.status] ?? "neutral"}`} title={p.tasks.join("; ")}>{words(p.agent)} · {AGENT_STATE[p.status] ?? words(p.status)}</span>)}
            </div>
          )}
          {answer.parts.map((p, i) => <div key={i}><strong>{p.text}</strong> <span className="muted">read as {words(p.topic)}{p.when ? `, ${p.when}` : ""}: {words(p.status)}</span></div>)}
          {ran.length > 0 && <DataTable rows={ran} rowKey={(p) => p.agent} caption="Agents that took part" columns={[
            { key: "agent", label: "Agent", render: (p) => words(p.agent) }, { key: "status", label: "Status", render: (p) => AGENT_STATE[p.status] ?? words(p.status) },
            { key: "tasks", label: "Task", value: (p) => p.tasks.join("; ") }, { key: "tools", label: "Reports read", value: (p) => p.tools.join(", ") },
            { key: "evidence", label: "Evidence", align: "right", value: (p) => p.evidence.length }, { key: "elapsed_ms", label: "Time", align: "right", render: (p) => `${num(p.elapsed_ms, 0)} ms` },
          ]} />}
          {[["Conflicts between departments", answer.conflicts], ["Corrections", answer.revisions], ["Checks", answer.checks]].map(([title, items]) =>
            (items as string[]).length > 0 && <div key={title as string}><strong>{title as string}</strong><List items={items as string[]} /></div>)}
          <p className="muted" style={{ margin: 0 }}>Question understood by {answer.understood_by === "model" ? "the local model" : answer.understood_by === "rules" ? "fixed rules" : "neither rules nor model"}. Model calls: {answer.model_calls}. The steps below are the recorded execution steps (agent execution trace), not model reasoning.</p>
          <Trace events={answer.agent_trace} />
        </div>
      </details>
    </div>
  );
}

function Evidence({ items }: { items: S["Evidence"][] }) {
  if (!items.length) return null;
  return (
    <details><summary>Sources and evidence ({items.length})</summary>
      <ol className="list">
        {items.map((e, i) => (
          <li key={i}><span className="muted">{e.source}</span>: {e.detail}
            {e.citation && <> <Badge tone="info">{e.citation.name}, section {e.citation.section + 1}</Badge></>}</li>
        ))}
      </ol>
    </details>
  );
}

function Trace({ events }: { events: { node: string; outcome: string; tool: string; elapsed_ms?: number | null }[] }) {
  if (!events.length) return null;
  return <DataTable rows={events} rowKey={(_, i) => i} caption="Recorded execution steps" pageSize={15} columns={[
    { key: "node", label: "Step", render: (e) => words(e.node) }, { key: "tool", label: "Agent or report", render: (e) => e.tool || "–" },
    { key: "outcome", label: "Outcome", render: (e) => words(e.outcome) }, { key: "elapsed_ms", label: "Time", align: "right", render: (e) => (e.elapsed_ms == null ? "–" : `${num(e.elapsed_ms, 0)} ms`) },
  ]} />;
}

/* Smart Planning (technical name: agent workspace, multi-agent collaboration): what each agent may do, direct questions to one specialist or the manager, and collaborative planning. */

function Workspace() {
  const [tab, setTab] = useState<"agents" | "ask" | "collaborate">("agents");
  const agents = useResource("agents", () => api<AgentCard[]>("/agents"));
  return (
    <Page title="Smart Planning" intro="Specialists for the kitchen, stock, staff and expected sales work out a plan together. Each reads only its own reports and none changes a record; every plan waits for a person under Review and Approve.">
      <Tabs label="Section" value={tab} onChange={setTab} tabs={[{ id: "agents", label: "Agents" }, { id: "ask", label: "Ask an agent" }, { id: "collaborate", label: "Collaborative planning" }]} />
      {tab === "agents" && <Async res={agents}>{(list) => (
        <Grid min={300}>
          {list.map((a) => (
            <Card key={a.name} title={a.title}>
              <p style={{ marginTop: 0 }}>{a.goal}</p>
              <Pairs rows={[["Reports it reads", a.tools.map(words).join(", ") || "–"], ["Who may use it", a.roles.map(words).join(", ")]]} />
              {a.constraints.length > 0 && <details><summary>Rules it follows</summary><List items={a.constraints} /></details>}
              {a.limitations.length > 0 && <details><summary>Limitations</summary><List items={a.limitations} /></details>}
            </Card>
          ))}
        </Grid>
      )}</Async>}
      {tab === "ask" && <AskAgent agents={agents.data ?? []} />}
      {tab === "collaborate" && <Collaborate />}
    </Page>
  );
}

type Direct = S["SpecialistAnswer"] | S["ManagerAnswer"];

function AskAgent({ agents }: { agents: AgentCard[] }) {
  const [who, setWho] = useState("manager");
  const [result, setResult] = useState<{ who: string; question: string; answer: Direct } | null>(null);
  const ask = useAction(async (question: string) => {
    const path = who === "manager" ? "/agents/manager" : `/agents/${encodeURIComponent(who)}`;
    const answer = await api<Direct>(path, { method: "POST", body: { message: question, history: [] }, timeoutMs: 180_000 });
    setResult({ who, question, answer });
  });
  const specialists = agents.filter((a) => a.name !== "manager");
  return (
    <>
      <Card title="Ask one agent directly">
        <form className="form" onSubmit={(e) => { e.preventDefault(); const q = String(new FormData(e.currentTarget).get("q") ?? "").trim(); if (q) void ask.go(q); }}>
          <Field label="Agent"><select value={who} onChange={(e) => setWho(e.target.value)}><option value="manager">Manager (delegates to specialists)</option>{specialists.map((a) => <option key={a.name} value={a.name}>{a.title}</option>)}</select></Field>
          <Field label="Question" wide><textarea name="q" rows={2} maxLength={2000} required /></Field>
          <Button variant="primary" type="submit" busy={ask.busy}>Ask</Button>
        </form>
        {ask.busy && <p className="muted">The agent is reading its reports. The local model can take a few minutes.</p>}
        {ask.error && <Notice tone="bad">{ask.error}</Notice>}
      </Card>
      {result && (
        <Card title={`${words(result.who)} agent · “${result.question}”`} actions={<Badge tone={(COMPLETION[result.answer.completion] ?? ["", "neutral"])[1]}>{(COMPLETION[result.answer.completion] ?? [words(result.answer.completion)])[0]}</Badge>}>
          <AnswerText text={result.answer.reply} />
          {result.answer.recommendations.length > 0 && <div><strong>Recommendations</strong> <Kind kind="recommendation" /><List items={result.answer.recommendations.map((r) => r.action)} /></div>}
          {result.answer.limitations.length > 0 && <Notice tone="info" title="Limitations"><List items={result.answer.limitations} /></Notice>}
          {"delegations" in result.answer && result.answer.delegations.length > 0 && (
            <DataTable rows={result.answer.delegations} rowKey={(d) => d.department} caption="Delegated to" columns={[
              { key: "department", label: "Department", render: (d) => words(d.department) }, { key: "instruction", label: "Task" },
              { key: "completion", label: "Result", render: (d) => words(d.completion) }, { key: "tools", label: "Reports", value: (d) => d.tools.join(", ") },
              { key: "elapsed_ms", label: "Time", align: "right", render: (d) => `${num(d.elapsed_ms, 0)} ms` },
            ]} />
          )}
          <Evidence items={result.answer.evidence} />
          <details><summary>Recorded execution steps</summary><Trace events={result.answer.agent_trace} /></details>
        </Card>
      )}
    </>
  );
}

function Collaborate() {
  const [result, setResult] = useState<S["CollaborationAnswer"] | null>(null);
  const [tab, setTab] = useState<"plans" | "conflicts" | "proposals" | "revisions" | "messages" | "evidence">("plans");
  const [sent, setSent] = useState<Record<string, string>>({});
  const plan = useAction(async (message: string, assist: boolean) => {
    setSent({});
    setResult(await api<S["CollaborationAnswer"]>("/agents/collaborate", { method: "POST", body: { message, assist }, timeoutMs: 180_000 }));
  });
  const submit = useAction(async (p: S["CandidatePlan"]) => {
    if (!result) return;
    const made = await api<{ proposal: number }>("/monitor/plans", { method: "POST", body: { work: result.work, plan: p.key, fingerprint: p.fingerprint }, timeoutMs: 45_000 });
    setSent((s) => ({ ...s, [p.key]: `Proposal ${made.proposal} is waiting under Alerts & Approvals → Review and Approve.` }));
  });
  const cite = (ids: number[]) => ids.map((i) => i + 1).join(", ") || "–";
  return (
    <>
      <Card title="Plan the next service period">
        <form className="form" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); void plan.go(String(f.get("q") ?? "").trim() || "Plan the open orders", f.get("assist") === "on"); }}>
          <Field label="Goal" wide hint="For example: clear the open orders, or prepare for tonight's demand."><input name="q" maxLength={2000} placeholder="Plan the open orders" /></Field>
          <label className="check"><input type="checkbox" name="assist" />Let the local model read the goal</label>
          <Button variant="primary" type="submit" busy={plan.busy}>Plan</Button>
        </form>
        {plan.error && <Notice tone="bad">{plan.error}</Notice>}
      </Card>
      {result && result.status !== "planned" && <Notice tone="info">{result.reply}</Notice>}
      {result && result.status === "planned" && (
        <Card title="Candidate plans" actions={<Kind kind="recommendation" />}>
          <p className="muted" style={{ marginTop: 0 }}>Objective: {words(result.work.objective)} (from {result.objective_source}) · {result.rounds} revision rounds. Nothing starts until a person approves a plan under Alerts & Approvals.</p>
          {result.unknowns.length > 0 && <Notice tone="warn" title="Not recorded, so not checked"><List items={result.unknowns} /></Notice>}
          <Tabs label="Planning detail" value={tab} onChange={setTab} tabs={[
            { id: "plans", label: `Plans (${result.plans.length})` }, { id: "conflicts", label: `Conflicts (${result.conflicts.length})` }, { id: "proposals", label: "Proposals" },
            { id: "revisions", label: "Revisions" }, { id: "messages", label: "Messages" }, { id: "evidence", label: "Evidence" }]} />
          {tab === "plans" && <div className="stack" style={{ marginTop: 12 }}>{result.plans.map((p) => (
            <Card key={p.key} title={words(p.key)} actions={<Badge tone={p.feasibility === "feasible" ? "good" : p.feasibility === "infeasible" ? "bad" : "warn"}>{words(p.feasibility)}</Badge>}>
              <p style={{ marginTop: 0 }}>{p.description}</p>
              <Section title="Start" rows={p.start.map((x) => `${x.subject} × ${x.quantity}`)} />
              <Section title="Hold" rows={p.deferred.map((x) => `${x.subject} × ${x.quantity}, waiting for ${x.waiting_for.join(", ")}`)} />
              <Section title="Review replenishment" rows={p.replenish.map((x) => `${x.ingredient}: ${x.quantity} ${x.unit}${x.lead_days != null ? `, recorded lead time ${x.lead_days} days` : ""}`)} />
              <Section title="Review staffing" rows={p.review_cover} />
              {p.checks.length > 0 && <details><summary>Constraint checks ({p.checks.length})</summary><DataTable rows={p.checks} rowKey={(_, i) => i} caption="Constraint checks" columns={[
                { key: "constraint", label: "Constraint", render: (c) => words(c.constraint) }, { key: "resource", label: "Resource" }, { key: "required", label: "Needed" }, { key: "limit", label: "Limit" },
                { key: "hardness", label: "Type", render: (c) => words(c.hardness) }, { key: "status", label: "Result", render: (c) => words(c.status) },
              ]} /></details>}
              {sent[p.key] ? <Notice tone="good">{sent[p.key]}</Notice> : p.feasibility !== "infeasible" && <Button busy={submit.busy} onClick={() => void submit.go(p)}>Submit for human review</Button>}
            </Card>
          ))}{submit.error && <Notice tone="bad">{submit.error}</Notice>}</div>}
          {tab === "conflicts" && <DataTable rows={result.conflicts} rowKey={(c) => c.id} caption="Conflicts" empty="No conflicts between the proposals." columns={[
            { key: "kind", label: "Conflict", render: (c) => words(c.kind) }, { key: "resource", label: "Resource" }, { key: "required", label: "Needed" }, { key: "available", label: "Available" },
            { key: "hardness", label: "Limit", render: (c) => words(c.hardness) }, { key: "status", label: "Status", render: (c) => <Badge tone={c.status === "unresolved" ? "bad" : c.status === "resolved" ? "good" : "warn"}>{words(c.status)}</Badge> },
            { key: "resolution", label: "Resolution" }, { key: "evidence", label: "Evidence", value: (c) => cite(c.evidence) },
          ]} />}
          {tab === "proposals" && <DataTable rows={result.proposals} rowKey={(p) => p.id} caption="Proposals" empty="No proposals." columns={[
            { key: "agent", label: "Agent", render: (p) => words(p.agent) }, { key: "action", label: "Action", render: (p) => words(p.action) }, { key: "subject", label: "Subject" }, { key: "quantity", label: "Quantity" },
            { key: "needs", label: "Needs", value: (p) => p.needs.map((n) => `${n.amount} ${n.unit} ${n.resource}`).join(", ") }, { key: "status", label: "Status", render: (p) => words(p.status) },
          ]} />}
          {tab === "revisions" && <DataTable rows={result.revisions} rowKey={(_, i) => i} caption="Revisions" empty="No proposal needed revising." columns={[
            { key: "round", label: "Round" }, { key: "agent", label: "Agent", render: (r) => words(r.agent) }, { key: "before", label: "Before" }, { key: "after", label: "After" }, { key: "because_of", label: "Because of", value: (r) => r.because_of.join(", ") },
          ]} />}
          {tab === "messages" && <DataTable rows={result.messages} rowKey={(_, i) => i} caption="Messages between agents" empty="No messages." columns={[
            { key: "round", label: "Round" }, { key: "sender", label: "From", render: (m) => words(m.sender) }, { key: "recipient", label: "To", render: (m) => words(m.recipient) }, { key: "kind", label: "Type", render: (m) => words(m.kind) }, { key: "text", label: "Message" },
          ]} />}
          {tab === "evidence" && (result.evidence.length ? <ol className="list">{result.evidence.map((e, i) => <li key={i}><span className="muted">{words(e.agent)} · {e.source}</span>: {e.detail}</li>)}</ol> : <Empty>No evidence was read.</Empty>)}
        </Card>
      )}
    </>
  );
}

function Section({ title, rows }: { title: string; rows: ReactNode[] }) {
  return rows.length ? <div><strong>{title}</strong><List items={rows} /></div> : null;
}
