import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, ApiError, type S } from "../api/client";
import type { AgentCard } from "../api/types";
import { AnswerLayout, plainLayout } from "../components/answer";
import { Icon } from "../components/icons";
import { DataTable } from "../components/table";
import { Advanced, Badge, Button, Card, Field, Kind, List, Notice, Page, AnswerText, type Tone } from "../components/ui";
import { num, tidy, words } from "../lib/format";
import { routeParam, useAction, useResource } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { calm } from "../lib/motion";
import { copyText } from "../lib/share";

type Answer = S["AssistantAnswer"];
type Length = Answer["detail"];
const LENGTHS: [Length, string][] = [["brief", "Brief"], ["standard", "Standard"], ["detailed", "Detailed"]];
// Kept in memory while the app is open, like the theme: the frontend stores nothing in the browser.
let chosenLength: Length = "standard";
type Advice = S["Advice"];
interface Turn { question: string; answer?: Answer; advice?: Advice; error?: string; retry?: boolean }

const COMPLETION: Record<string, [string, Tone]> = {
  complete: ["Complete", "good"], partial: ["Some information is missing", "info"], missing: ["Not recorded yet", "warn"], failed: ["Something went wrong", "bad"],
  unauthorized: ["Not allowed for your role", "bad"], clarify: ["Please tell me a bit more", "info"],
};
const AGENT_STATE: Record<string, string> = { not_required: "Not needed", complete: "Done", partial: "Partly done", failed: "Failed", missing: "No records", unauthorized: "Not allowed", timeout: "Timed out" };
const START = ["What needs attention right now?", "Which ingredients should we reorder?", "Who is available today?", "What will demand look like next week?"];
/** The areas L'Atelier knows about, as questions for the one conversation. It picks the right reports itself. The first chip shows questions drawn from this restaurant's records. */
const AREAS: [string, string, string[]][] = [
  ["Kitchen", "kitchen", ["Are any orders blocked?", "Which station is busiest?", "Which order should we start next?"]],
  ["Stock", "inventory", ["Which ingredients should we reorder?", "How much paneer do we have?", "How can we reduce waste?"]],
  ["Team", "staff", ["Who is available today?", "Do we have enough people for tonight?", "Who is working tomorrow?"]],
  ["Sales", "sales", ["What were our best-selling dishes last month?", "What will demand look like next week?", "How are sales compared with last month?"]],
  ["हिन्दी / Hinglish", "assistant", ["आज किस चीज़ पर ध्यान देना है?", "Kaunsa saamaan khatam ho raha hai?", "Aaj kaun available hai?"]],
];
const AGENT_TONE: Record<string, Tone> = { complete: "good", executed: "good", partial: "warn", failed: "bad", missing: "warn", unauthorized: "bad", timeout: "bad" };

/** Whether a fact is recorded, forecast or simulated. Anything else the assistant states is read from the records. */
function factKind(kind: string): "forecast" | "simulated" | "observed" {
  return /^forecast(?!_limit)/.test(kind) ? "forecast" : /simulat/.test(kind) ? "simulated" : "observed";
}

/** Pages where the subject of an answer continues. Only pages an owner or manager can open. */
const CONTINUE: Record<string, { to: string; label: string }> = {
  shortages: { to: "agents?goal=low_stock", label: "Plan what to reorder" }, reorder: { to: "agents?goal=low_stock", label: "Plan what to reorder" }, stock_level: { to: "inventory", label: "Open Inventory" },
  blocked_orders: { to: "kitchen", label: "Open Kitchen" }, order_queue: { to: "kitchen", label: "Open Kitchen" }, station_load: { to: "kitchen", label: "Open Kitchen" }, delay: { to: "agents?goal=delays", label: "Plan to reduce delays" },
  order_plan: { to: "scheduling", label: "Compare ways of working" }, staffing: { to: "staff", label: "Open Team" }, what_if: { to: "what-if", label: "Try a Scenario" },
  waste: { to: "agents?goal=waste", label: "Plan to reduce waste" }, sales_today: { to: "sales", label: "Open Sales" }, sales_history: { to: "sales", label: "Open Sales" },
  sales_trend: { to: "sales", label: "Open Sales" }, top_items: { to: "sales", label: "Open Sales" }, sales_forecast: { to: "forecasting", label: "Open Expected Sales" }, knowledge: { to: "knowledge", label: "Open Restaurant Documents" },
};

/** The plan that fits the day asked about: "tonight" is never answered with a plan for tomorrow. A day without its own plan gets none. */
function planFor(when: string | null | undefined) {
  if (!when || when === "today") return { to: "agents?goal=tonight", label: "Plan tonight's service" };
  if (when === "tomorrow") return { to: "agents?goal=tomorrow", label: "Plan tomorrow's preparation" };
  return /weekend/.test(when) ? { to: "agents?goal=weekend", label: "Plan the weekend" } : undefined;
}
const nextFor = (p: Answer["parts"][number]) => (p.topic === "prepare" || p.topic === "readiness" ? planFor(p.when) : CONTINUE[p.topic]);

/** Whether the answer already says what a suggestion says: the same item and the same amount. */
function said(action: string, text: string) {
  const [, amount, item] = action.match(/^Order (\S+ \S+) of (.+?)(?: to .*)?\.?$/) ?? [];
  return amount ? text.includes(amount) && text.includes(item) : text.includes(action);
}

export default function Manager() {
  const [turns, setTurns] = useKept<Turn[]>("assistant.turns", []);
  const [text, setText] = useState(() => routeParam("ask"));
  const [memory, setMemory] = useState(false);
  const [length, setLength] = useState<Length>(chosenLength);
  const chooseLength = (v: Length) => { chosenLength = v; setLength(v); };
  const [area, setArea] = useState(0);
  const stopper = useRef<AbortController | null>(null);
  const suggested = useResource("assistant-suggestions", () => api<S["Suggestions"]>("/agents/assistant/suggestions", { timeoutMs: 10_000 }));
  const areas: [string, string, string[]][] = [["Suggested", "spark", suggested.data?.questions.length ? suggested.data.questions.slice(0, 4) : START], ...AREAS];
  const ask = useAction(async (question: string) => {
    const context = [...turns].reverse().find((t) => t.answer)?.answer?.context ?? null;
    setTurns((all) => [...all, { question }]);
    const control = new AbortController();
    stopper.current = control;
    try {
      const answer = await api<Answer>("/agents/assistant", { method: "POST", body: { message: question, context, use_memory: memory, detail: length }, timeoutMs: 90_000, signal: control.signal });
      setTurns((all) => all.map((t, i) => (i === all.length - 1 ? { ...t, answer } : t)));
      if (answer.advice_key) {
        // The reply is already on screen; the model's general advice follows when it is ready, and its absence is said.
        const advice = await api<Advice>("/agents/assistant/advice", { method: "POST", body: { key: answer.advice_key }, timeoutMs: 45_000, signal: control.signal })
          .catch((): Advice => ({ status: "unavailable", text: null, reason: null }));
        setTurns((all) => all.map((t, i) => (i === all.length - 1 ? { ...t, advice } : t)));
      }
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
  const end = useRef<HTMLDivElement>(null);
  const seen = useRef(turns.length);
  useEffect(() => {
    // Follow a new question down the page, never a conversation that was only reopened.
    if (turns.length > seen.current) end.current?.scrollIntoView?.({ block: "start", behavior: calm() ? "auto" : "smooth" });
    seen.current = turns.length;
  }, [turns.length]);
  return (
    <Page title="Ask L'Atelier" intro="Your restaurant's assistant. Ask about orders, stock, the kitchen, your team or sales in your own words. It only reads your records and never changes anything."
      actions={turns.length > 0 && <Button variant="ghost" onClick={() => setTurns([])} disabled={ask.busy}>New conversation</Button>}>
      <AiStatus />
      <div className="chat" aria-live="polite">
        {turns.length === 0 && (
          <Card className="welcome">
            <div className="welcome-head"><span className="orb" aria-hidden="true" /><h2>What would you like to know?</h2>
              <p className="muted" style={{ margin: "4px 0 0" }}>Write the way you talk. Follow up with "why?" or "explain that simply". Hindi and Hinglish are on trial: each answer shows how your question was understood.</p></div>
            <div className="stack areas" style={{ gap: 12 }}>
              <div className="chips" role="group" aria-label="Questions by area">{areas.map(([name, icon], i) => <button type="button" key={name} className="chip" aria-pressed={area === i} onClick={() => setArea(i)}><Icon name={icon} />{name}</button>)}</div>
              <div className="prompts" lang={area === areas.length - 1 ? "hi" : undefined}>{areas[area][2].map((q) => <button key={q} className="prompt lit" onClick={() => send(q)}><span>{q}</span><Icon name="arrow" /></button>)}</div>
            </div>
          </Card>
        )}
        {turns.map((t, i) => (
          <div key={i} className="stack exchange" ref={i === turns.length - 1 ? end : undefined}>
            <div className="turn user"><span className="sr-only">You asked: </span>{t.question}</div>
            {t.answer ? <Reply answer={t.answer} advice={t.advice} waiting={ask.busy && i === turns.length - 1} /> : t.error ? (
              <div className="turn assistant"><Notice tone={t.error === "You stopped this answer." ? "info" : "bad"} title="No answer.">{t.error} Nothing was changed.</Notice>
                {t.retry && i === turns.length - 1 && <div><Button onClick={() => retry(i)} disabled={ask.busy}>Try again</Button></div>}</div>
            ) : (
              <div className="turn assistant" aria-busy="true">
                <div className="speaker"><span className="avatar" aria-hidden="true">L</span>L'Atelier</div>
                <div className="thinking" role="status"><span className="dots" aria-hidden="true"><i /><i /><i /></span>Looking through your records…</div>
                <div><Button variant="ghost" onClick={() => stopper.current?.abort()}>Stop</Button></div>
              </div>
            )}
          </div>
        ))}
        {last && last.suggestions.length > 0 && !ask.busy && <div className="chips" aria-label="Follow-up questions">{last.suggestions.map((q) => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}</div>}
      </div>
      <form className="composer" onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
        <label className="sr-only" htmlFor="question">Question</label>
        <textarea id="question" rows={2} maxLength={2000} value={text} placeholder="For example: Are we ready for tonight?" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }} />
        <Button variant="primary" type="submit" className="ask-btn" busy={ask.busy} disabled={!text.trim()}>{!ask.busy && <Icon name="send" />}Ask</Button>
        <div className="message-options">
          <label className="check"><input type="checkbox" checked={memory} onChange={(e) => setMemory(e.target.checked)} />Use saved preferences</label>
          <label>Answer length
            <select value={length} onChange={(e) => chooseLength(e.target.value as Length)} aria-label="Answer length">
              {LENGTHS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
            </select>
          </label>
        </div>
      </form>
      <div className="card"><Advanced title="Ask one specialist only"><Specialists /></Advanced></div>
    </Page>
  );
}

function AiStatus() {
  const health = useResource("ai", () => api<{ status: string; model: string }>("/ai/health", { timeoutMs: 10_000 }));
  if (health.loading && !health.data) return null;
  if (health.error || health.data?.status !== "ok")
    return <Notice tone="warn" title="The language model on this computer is not running.">You can keep asking: answers still come from your records. Unusual wording may not be understood.</Notice>;
  return null;
}

/**
 * One answer, summary first: what is happening, what you could do, how sure it is, then the supporting evidence.
 * Agents, tools, model details and the recorded execution steps are kept in a collapsed advanced section.
 */
function Reply({ answer, advice, waiting }: { answer: Answer; advice?: Advice; waiting: boolean }) {
  const [label, tone] = COMPLETION[answer.completion] ?? [words(answer.completion), "neutral" as Tone];
  const kinds = new Set(answer.facts.map((f) => factKind(f.kind)));
  const ran = answer.participants.filter((p) => p.status !== "not_required");
  const next = [...new Map(answer.parts.map(nextFor).filter((n) => !!n).map((n) => [n.to, n])).values()].slice(0, 2);
  const layout = answer.layout, native = answer.language && answer.language !== "en";
  const lang = native ? (answer.language === "hi" ? "hi" : "hi-Latn") : undefined;
  // A Hindi answer stands on its own; the English text is one click away unless it says something the Hindi does not.
  const folded = !!layout || (native && !!answer.spoken && ["complete", "partial", "unauthorized"].includes(answer.completion));
  const written = [answer.spoken, answer.reply].filter(Boolean).join(" ");
  const ideas = layout || native ? [] : answer.recommendations.filter((r) => !said(r.action, written));
  const id = useId();
  const [more, setMore] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);
  const copy = async () => setCopied((await copyText((layout ? plainLayout(layout) : folded ? answer.spoken! : [answer.spoken, answer.reply].filter(Boolean).join("\n\n")).replace(/\*\*/g, ""))) ? "Copied" : "Copying is not allowed here");
  const sure = answer.notes ?? [];
  return (
    <div className="turn assistant">
      <div className="turn-head">
        <div className="speaker"><span className="avatar" aria-hidden="true">L</span>L'Atelier</div>
        {answer.completion !== "complete" && <Badge tone={tone}>{label}</Badge>}{[...kinds].filter((k) => k !== "observed").map((k) => <Kind key={k} kind={k} />)}
      </div>
      {answer.read_as && <p className="muted read-as">Understood as: {answer.read_as}</p>}
      {layout ? <div lang={lang}><AnswerLayout layout={layout} /></div> : <>
        {answer.spoken && <div lang={lang}><AnswerText className="reply md spoken" text={answer.spoken} /></div>}
        {!folded && <AnswerText className={"reply md" + (answer.spoken ? " facts" : "")} text={more && answer.details ? answer.details : answer.reply} />}
      </>}
      {answer.advice_key && (
        <section className="advice" aria-label="General advice" aria-busy={!advice && waiting}>
          <Badge tone="info">General advice, written by AI</Badge>
          {advice?.text ? <AnswerText text={advice.text} /> : !advice && waiting ? <div className="thinking" role="status"><span className="dots" aria-hidden="true"><i /><i /><i /></span>Thinking of a few ideas…</div>
            : <p className="muted" style={{ margin: 0 }}>{advice?.status === "refused" ? "The AI's advice did not pass our checks, so it is not shown. Try asking in another way." : "The AI model is not available right now. Your records can still be asked about."}</p>}
        </section>
      )}
      <div className="row reply-tools">
        {answer.details && !folded && <Button variant="ghost" onClick={() => setMore((m) => !m)} aria-expanded={more}>{more ? "Show less" : "View details"}</Button>}
        <Button variant="ghost" onClick={() => void copy()}>{copied ?? "Copy answer"}</Button>
      </div>
      {ideas.length > 0 && (
        <section className="recs" aria-labelledby={id + "todo"}>
          <h3 id={id + "todo"} className="answer-head">What you could do</h3>
          <List items={ideas.map((r) => tidy(r.action))} />
          <p className="muted" style={{ margin: "6px 0 0", fontSize: ".86rem" }}>Suggestions only. You decide, and nothing is carried out for you.</p>
        </section>
      )}
      {sure.length > 0 && (
        <section aria-label="Please note" className="muted" lang={lang} style={{ fontSize: ".86rem" }}>
          <List items={sure.map((s) => tidy(s))} />
        </section>
      )}
      {answer.approved_context.length > 0 && <Notice tone="info" title="Saved preferences used"><List items={answer.approved_context.map((m) => `${words(String(m.kind))}: ${String(m.text)}`)} /></Notice>}
      {next.length > 0 && <div className="row">{next.map((n) => <a key={n.to} className="btn" href={"#/" + n.to}>{n.label}</a>)}</div>}
      {folded && <details open={answer.detail === "detailed" && !native}><summary>{native ? "Full answer in English" : "Full written answer"}</summary><AnswerText text={answer.details ?? answer.reply} /></details>}
      <Evidence items={answer.evidence} />
      {answer.facts.length > 0 && (
        <details><summary>Figures behind the answer ({answer.facts.length})</summary>
          <DataTable rows={answer.facts} rowKey={(_, i) => i} caption="Facts" pageSize={10} columns={[
            { key: "kind", label: "Type", render: (f) => <span className="row"><Kind kind={factKind(f.kind)} />{words(f.kind)}</span> },
            { key: "subject", label: "About" },
            { key: "values", label: "Values", value: () => "", render: (f) => Object.entries(f.values).map(([k, v]) => `${words(k)}: ${typeof v === "number" ? num(v) : tidy(String(v))}`).join("; ") },
            { key: "evidence", label: "Evidence", align: "right", render: (f) => f.evidence + 1 },
          ]} />
        </details>
      )}
      <details className="advanced"><summary>How we found your answer (advanced)</summary>
        <div className="stack">
          {answer.limitations.length > 0 && <List items={answer.limitations.map((l) => tidy(l))} />}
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
          <p className="muted" style={{ margin: 0 }}>Answered in {num(answer.elapsed_ms / 1000, 1)} s. Question understood by {answer.understood_by === "model" ? "the local model" : answer.understood_by === "rules" ? "fixed rules" : "neither rules nor model"}. Model calls: {answer.model_calls}. The steps below are the recorded execution steps (agent execution trace), not model reasoning.</p>
          <Trace events={answer.agent_trace} />
        </div>
      </details>
    </div>
  );
}

function Evidence({ items }: { items: S["Evidence"][] }) {
  if (!items.length) return null;
  return (
    <details><summary>Where this comes from ({items.length})</summary>
      <ol className="list">
        {items.map((e, i) => (
          <li key={i}><span className="muted">{e.source}</span>: {tidy(e.detail)}
            {e.citation && <> <Badge tone="info">{e.citation.name}, section {e.citation.section + 1}</Badge></>}</li>
        ))}
      </ol>
    </details>
  );
}

export function Trace({ events }: { events: { node: string; outcome: string; tool: string; elapsed_ms?: number | null }[] }) {
  if (!events.length) return null;
  return <DataTable rows={events} rowKey={(_, i) => i} caption="Recorded execution steps" pageSize={15} columns={[
    { key: "node", label: "Step", render: (e) => words(e.node) }, { key: "tool", label: "Agent or report", render: (e) => e.tool || "–" },
    { key: "outcome", label: "Outcome", render: (e) => words(e.outcome) }, { key: "elapsed_ms", label: "Time", align: "right", render: (e) => (e.elapsed_ms == null ? "–" : `${num(e.elapsed_ms, 0)} ms`) },
  ]} />;
}

/** The four specialists by the names an owner would use. Asking one directly is optional: normally L'Atelier picks them itself. */
const SPECIALISTS: Record<string, { title: string; hint: string }> = {
  inventory: { title: "Stock and Purchasing", hint: "Which ingredients are running low?" }, kitchen: { title: "Kitchen Operations", hint: "Which station is busiest?" },
  staff: { title: "Staff and Shifts", hint: "Who is available now?" }, demand: { title: "Sales and Business Performance", hint: "What sold best last month?" },
};
type Direct = S["SpecialistAnswer"];

function Specialists() {
  const agents = useResource("agents", () => api<AgentCard[]>("/agents"));
  const known = (agents.data ?? []).filter((a) => a.name in SPECIALISTS);
  const [who, setWho] = useState("inventory");
  const [result, setResult] = useState<{ who: string; question: string; answer: Direct } | null>(null);
  const ask = useAction(async (question: string) => {
    setResult(null);
    setResult({ who, question, answer: await api<Direct>(`/agents/${encodeURIComponent(who)}`, { method: "POST", body: { message: question, history: [] }, timeoutMs: 180_000 }) });
  });
  if (!known.length) return agents.error ? <Notice tone="bad">{agents.error}</Notice> : <p className="muted">Loading…</p>;
  const card = known.find((a) => a.name === who);
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>You normally don't need this: L'Atelier asks the right specialists by itself. Use it to hear from one of them only.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); const q = String(new FormData(e.currentTarget).get("q") ?? "").trim(); if (q) void ask.go(q); }}>
        <Field label="Specialist"><select value={who} onChange={(e) => { setWho(e.target.value); setResult(null); }}>{known.map((a) => <option key={a.name} value={a.name}>{SPECIALISTS[a.name].title}</option>)}</select></Field>
        <Field label="Question"><input name="q" maxLength={2000} required placeholder={SPECIALISTS[who]?.hint} /></Field>
        <Button type="submit" busy={ask.busy}>Ask this specialist</Button>
      </form>
      {ask.busy && <p className="muted" role="status">Reading the reports. This can take a few minutes with the model on this computer.</p>}
      {ask.error && <Notice tone="bad">{ask.error}</Notice>}
      {result && (
        <div className="turn assistant">
          <div className="speaker">{SPECIALISTS[result.who].title}</div>
          <AnswerText text={result.answer.reply} />
          {result.answer.recommendations.length > 0 && <List items={result.answer.recommendations.map((r) => tidy(r.action))} />}
          {result.answer.limitations.length > 0 && <div className="muted"><List items={result.answer.limitations.map((l) => tidy(l))} /></div>}
          <Evidence items={result.answer.evidence} />
          <details><summary>Recorded steps (advanced)</summary><Trace events={result.answer.agent_trace} /></details>
        </div>
      )}
      {card && <details><summary>What this specialist can read</summary><p>{card.goal}</p><List items={[`Reports: ${card.tools.map(words).join(", ") || "none"}`, ...card.constraints, ...card.limitations]} /></details>}
    </>
  );
}
