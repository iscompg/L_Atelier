import { useState, type FormEvent, type ReactNode } from "react";
import { api, type S } from "../api/client";
import type { Alert, ImportResult, Member, Monitor, MonitorConfig, Proposal, Readiness, SetupConfig, StaffInvitation, StaffMember } from "../api/types";
import { InvitationLink } from "./platform";
import { DataTable } from "../components/table";
import { Advanced, Async, Badge, ConfirmButton, Button, Card, Field, Grid, List, Notice, Page, Pairs, Stat, Tabs, type Tone } from "../components/ui";
import { columnName, DATASETS, exampleRows, explain, guess, inRupees, prepare, templateHeaders } from "../lib/datasets";
import { dateTime, day, paise, plural, words, tidy } from "../lib/format";
import { readBase64, useAction, useResource } from "../lib/hooks";
import { download, toCsv } from "../lib/share";
import { isManager, useSession } from "../session";

export default function Admin({ route }: { route: string }) {
  if (route === "setup") return <Setup />;
  if (route === "account") return <Account />;
  if (route === "new-restaurant") return <NewRestaurant />;
  return <OperationsCenter />;
}

const SEVERITY: Record<string, Tone> = { critical: "bad", high: "bad", warning: "warn", medium: "warn", low: "info", info: "info" };
const PROPOSAL: Record<string, Tone> = { pending: "info", approved: "good", rejected: "neutral", expired: "neutral" };
const json = (v: unknown) => <pre>{JSON.stringify(v, null, 2)}</pre>;

/* Alerts & Approvals (technical name: operations center, proactive monitoring and human-in-the-loop review): monitoring settings, scans, alerts, proposals awaiting a person, the audit log and system status. */

function OperationsCenter() {
  const monitor = useResource("monitor", () => api<Monitor>("/monitor"));
  const [tab, setTab] = useState<"proposals" | "alerts" | "audit" | "status">("proposals");
  const [scan, setScan] = useState<string | null>(null);
  // Kept here because saving reloads the settings form with the stored values.
  const [stored, setStored] = useState(false);
  const run = useAction(async () => {
    const s = await api<{ signals: number; proposals: number; failed: number }>("/monitor/run", { method: "POST", timeoutMs: 60_000 });
    setScan(`Checked. ${plural(s.signals, "thing")} ${s.signals === 1 ? "needs" : "need"} attention, ${plural(s.proposals, "new suggestion")}.${s.failed ? ` ${plural(s.failed, "check")} could not be finished.` : ""}`);
    monitor.reload();
  });
  return (
    <Page title="Alerts & Approvals" intro="L'Atelier watches your stock, kitchen and team and suggests what to do. You decide: approving records your decision and changes nothing by itself."
      actions={<Button variant="primary" busy={run.busy} disabled={!monitor.data?.config} onClick={() => { setScan(null); void run.go(); }}>Check now</Button>}>
      {scan && <Notice tone="good">{scan}</Notice>}
      {run.error && <Notice tone="bad">{run.error}</Notice>}
      <Async res={monitor} label="Loading alerts and suggestions">
        {(m) => {
          const pending = m.proposals.filter((p) => p.effective_status === "pending");
          const open = m.alerts.filter((a) => !a.resolved_at);
          return (
            <>
              <Grid min={180}>
                <Stat label="Waiting for your decision" value={pending.length} tone={pending.length ? "info" : "neutral"} />
                <Stat label="Open alerts" value={open.length} tone={open.length ? "warn" : "good"} />
                <Stat label="Automatic checks" value={m.config?.enabled ? "On" : "Off"} hint={m.config ? (m.config.enabled ? `every ${gap(m.config.interval_seconds)}` : "use Check now") : "set them up below"} />
              </Grid>
              <Card>
                <Tabs label="Section" value={tab} onChange={setTab} tabs={[
                  { id: "proposals", label: `Suggestions (${pending.length})` }, { id: "alerts", label: `Alerts (${open.length})` },
                  { id: "audit", label: "History" }, { id: "status", label: "System status" },
                ]} />
                <div className="stack" style={{ marginTop: 12 }}>
                  {tab === "proposals" && (m.proposals.length === 0 ? <p className="empty">No suggestions yet. Choose Check now to look for something that needs attention.</p> :
                    <>
                      {pending.length === 0 && <p className="empty">No suggestion is waiting for a decision.</p>}
                      {pending.map((p) => <ProposalCard key={p.id} p={p} alert={m.alerts.find((a) => a.id === p.alert_id)} reviewed={(d) => { setScan(d === "approved" ? "Approved. Your decision is recorded; nothing in the restaurant was changed." : "Rejected. Your decision is recorded."); monitor.reload(); }} />)}
                      {m.proposals.length > pending.length && <Advanced title={`Decided or expired (${m.proposals.length - pending.length})`}>{m.proposals.filter((p) => p.effective_status !== "pending").slice(0, 20).map((p) => <ProposalCard key={p.id} p={p} alert={m.alerts.find((a) => a.id === p.alert_id)} reviewed={(d) => { setScan(d === "approved" ? "Approved. Your decision is recorded; nothing in the restaurant was changed." : "Rejected. Your decision is recorded."); monitor.reload(); }} />)}</Advanced>}
                    </>)}
                  {tab === "alerts" && (
                    <DataTable rows={m.alerts} rowKey={(a) => a.id} caption="Alerts" empty="No alerts recorded." search={(a) => `${a.kind} ${a.resource}`} columns={[
                      { key: "kind", label: "What", value: (a) => alertText(a) },
                      { key: "severity", label: "State", value: (a) => (a.resolved_at ? "resolved" : a.severity), render: (a) => (a.resolved_at ? <Badge tone="good">Resolved</Badge> : <Badge tone={SEVERITY[a.severity] ?? "warn"}>{words(a.severity)}</Badge>) },
                      { key: "first_seen", label: "First seen", render: (a) => dateTime(a.first_seen) }, { key: "last_seen", label: "Last seen", render: (a) => dateTime(a.last_seen) },
                      { key: "evidence", label: "Record", value: () => "", render: (a) => <details><summary>Show</summary>{json(a.evidence)}</details> },
                    ]} />
                  )}
                  {tab === "audit" && (
                    <DataTable rows={m.audit} rowKey={(a) => a.id} caption="Audit log" empty="Nothing recorded yet." search={(a) => a.event} columns={[
                      { key: "recorded_at", label: "When", render: (a) => dateTime(a.recorded_at) }, { key: "event", label: "Event", value: (a) => words(a.event) },
                      { key: "actor", label: "By user", render: (a) => a.actor ?? "System" }, { key: "proposal_id", label: "Suggestion", render: (a) => a.proposal_id ?? "–" },
                      { key: "detail", label: "Detail", value: () => "", render: (a) => <details><summary>Show</summary>{json(a.detail)}</details> },
                    ]} />
                  )}
                  {tab === "status" && <SystemStatus />}
                </div>
              </Card>
            </>
          );
        }}
      </Async>
      {monitor.data && <MonitorSettings key={JSON.stringify(monitor.data.config)} config={monitor.data.config} edited={() => setStored(false)} saved={() => { setStored(true); monitor.reload(); }} />}
      {stored && <Notice tone="good">Settings saved.</Notice>}
    </Page>
  );
}

const ABOUT: Record<string, string> = { inventory: "Stock is running low", kitchen: "The kitchen is full", blocked_order: "An order cannot start", staffing: "Too few people available" };
/** The monitor's fixed phrase, in everyday words. Its figures are left as recorded. */
const everyday = (text: string) => tidy(text).replace("Review replenishment for the reported shortfall.", "Decide what to order.").replace(" on hand,", " in stock,");

function ProposalCard({ p, alert, reviewed }: { p: Proposal; alert?: Alert; reviewed: (decision: "approved" | "rejected") => void }) {
  const [feedback, setFeedback] = useState("");
  const review = useAction(async (decision: "approved" | "rejected") => {
    await api(`/monitor/proposals/${p.id}/review`, { method: "POST", body: { decision, feedback } });
    reviewed(decision);
  });
  return (
    <Card title={(alert && ABOUT[alert.kind]) ?? `Suggestion ${p.id}`} actions={<Badge tone={PROPOSAL[p.effective_status] ?? "neutral"}>{p.effective_status === "pending" ? "Waiting for you" : words(p.effective_status)}</Badge>}>
      <p className="lead" style={{ marginTop: 0 }}>{everyday(p.action)}</p>
      <p className="muted" style={{ margin: 0 }}>Suggested {dateTime(p.created_at)}. {p.reviewed_at ? `Decided ${dateTime(p.reviewed_at)} by user ${p.reviewer}.` : `Valid until ${dateTime(p.expires_at)}.`}</p>
      {p.feedback && <p><strong>Note:</strong> {p.feedback}</p>}
      {p.effective_status === "pending" && (
        <div className="form" style={{ marginTop: 10 }}>
          <Field label="Note (optional)" wide><input value={feedback} maxLength={500} onChange={(e) => setFeedback(e.target.value)} /></Field>
          <div className="row">
            <Button variant="primary" busy={review.busy} onClick={() => void review.go("approved")}>Approve</Button>
            <Button variant="danger" busy={review.busy} onClick={() => void review.go("rejected")}>Reject</Button>
          </div>
        </div>
      )}
      {review.error && <Notice tone="bad">{review.error}</Notice>}
      <details><summary>How we found this (advanced)</summary><p className="muted">The recorded figures:</p>{json(p.evidence)}<p className="muted">The recorded steps:</p>{json(p.trace)}</details>
    </Card>
  );
}

const gap = (seconds: number) => (seconds % 3600 === 0 ? plural(seconds / 3600, "hour") : seconds % 60 === 0 ? plural(seconds / 60, "minute") : plural(seconds, "second"));
/** An alert as a sentence, from the figures recorded with it. */
function alertText(a: Alert) {
  const e = a.evidence as Record<string, string | number>;
  if (a.kind === "inventory") return `${e.ingredient}: ${e.balance} ${e.unit} left, reorder level ${e.threshold} ${e.unit}`;
  if (a.kind === "kitchen") return `${e.station}: ${e.occupied} of ${e.capacity} places in use`;
  if (a.kind === "staffing") return `${words(String(e.role))}: ${e.available} available, minimum ${e.minimum}`;
  if (a.kind === "blocked_order") return `Order ${e.order_id} cannot start`;
  return `${words(a.kind)} ${a.resource}`;
}
/** A select over seconds that keeps a value someone chose elsewhere, even when it is not on the list. */
function Every({ name, value, choices }: { name: string; value: number; choices: number[] }) {
  return <select name={name} defaultValue={value}>{[...new Set([...choices, value])].sort((a, b) => a - b).map((s) => <option key={s} value={s}>{gap(s)}</option>)}</select>;
}

function MonitorSettings({ config: c, edited, saved }: { config: MonitorConfig | null; edited: () => void; saved: () => void }) {
  const team = useResource("staff", () => api<StaffMember[]>("/staff"));
  const roles = [...new Set([...(team.data ?? []).map((s) => s.role), ...Object.keys(c?.staffing ?? {})])];
  const save = useAction(async (form: FormData) => {
    const n = (k: string) => Number(form.get(k));
    // An empty or zero minimum means no minimum for that role; the API takes only the roles that have one.
    const staffing = Object.fromEntries(roles.map((r) => [r, n("min:" + r)]).filter(([, m]) => Number(m) > 0));
    await api("/monitor/config", { method: "PUT", body: {
      enabled: form.get("enabled") === "on", interval_seconds: n("interval"), cooldown_seconds: n("cooldown"), expiry_minutes: n("expiry") / 60,
      kitchen_percent: n("kitchen"), staffing, include_context: form.get("context") === "on",
    } });
    saved();
  });
  return (
    <Card title="Your minimum team and automatic checks">
      <form onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); edited(); void save.go(new FormData(e.currentTarget)); }}>
        <fieldset><legend>How many people do you need at least?</legend>
          <p className="muted" style={{ marginTop: 0 }}>Used by alerts, Smart Planning and the simulator. Leave a role empty if it has no minimum.</p>
          {team.error ? <Notice tone="bad">The team could not be read. {team.error}</Notice> : roles.length === 0 ? <p className="muted">No team is recorded yet. <a href="#/setup">Add your team</a> first.</p> : (
            <div className="form">{roles.map((r) => <Field key={r} label={words(r)}><input name={"min:" + r} type="number" min={0} max={1000} inputMode="numeric" defaultValue={c?.staffing[r] ?? ""} /></Field>)}</div>
          )}
        </fieldset>
        <fieldset><legend>Automatic checks</legend>
          <label className="check"><input type="checkbox" name="enabled" defaultChecked={c?.enabled ?? false} />Check my records automatically</label>
          <div className="form">
            <Field label="How often"><Every name="interval" value={c?.interval_seconds ?? 300} choices={[60, 300, 900, 1800, 3600]} /></Field>
            <Field label="Warn when a station is this full (%)"><input name="kitchen" type="number" min={1} max={100} defaultValue={c?.kitchen_percent ?? 100} /></Field>
          </div>
          <Advanced>
            <div className="form">
              <Field label="Suggest the same thing again after"><Every name="cooldown" value={c?.cooldown_seconds ?? 900} choices={[300, 900, 3600, 14400]} /></Field>
              <Field label="A suggestion stays valid for"><Every name="expiry" value={(c?.expiry_minutes ?? 60) * 60} choices={[1800, 3600, 14400, 43200, 86400]} /></Field>
            </div>
            <label className="check"><input type="checkbox" name="context" defaultChecked={c?.include_context ?? false} />Also look in team documents and approved management preferences</label>
          </Advanced>
        </fieldset>
        <Button variant="primary" type="submit" busy={save.busy} disabled={!team.data}>Save settings</Button>
      </form>
      {save.error && <Notice tone="bad">{save.error}</Notice>}
    </Card>
  );
}

function SystemStatus() {
  const diag = useResource("diag", () => api<S["Diagnostics"]>("/diagnostics", { timeoutMs: 20_000 }));
  const tone = (s: string): Tone => (s === "ok" ? "good" : s === "off" ? "neutral" : s === "degraded" ? "warn" : "bad");
  return (
    <Async res={diag} label="Checking each service">
      {(d) => (
        <>
          <DataTable rows={d.components} rowKey={(c) => c.name} caption="System status" columns={[
            { key: "name", label: "Component" }, { key: "status", label: "Status", render: (c) => <Badge tone={tone(c.status)}>{words(c.status)}</Badge> },
            { key: "detail", label: "Detail" }, { key: "milliseconds", label: "Time", align: "right", render: (c) => (c.milliseconds == null ? "–" : `${c.milliseconds} ms`) },
          ]} />
          <p className="muted">API version {d.version}. <Button variant="ghost" onClick={diag.reload}>Check again</Button></p>
        </>
      )}
    </Async>
  );
}

/* Setup and data: guided import with validation and preview before anything is saved, import history and data quality. */

function Setup() {
  const [tab, setTab] = useState<"start" | "import" | "quality" | "history">("start");
  const [dataset, setDataset] = useState("");
  return (
    <Page title="Restaurant Data" intro="Bring in your menu, stock, recipes, team and past sales, one file at a time. Every file is checked and shown to you before anything is saved.">
      <Tabs label="Section" value={tab} onChange={setTab} tabs={[{ id: "start", label: "Getting started" }, { id: "import", label: "Add data" }, { id: "quality", label: "Check my data" }, { id: "history", label: "Past imports" }]} />
      {tab === "start" && <GettingStarted add={(d) => { setDataset(d); setTab("import"); }} />}
      {tab === "import" && <Importer key={dataset} start={dataset} next={(d) => setDataset(d)} />}
      {tab === "quality" && <Quality />}
      {tab === "history" && <History />}
    </Page>
  );
}

/** What the restaurant still needs before it can run on L'Atelier, in plain words, and the owner's restaurant details. */
function GettingStarted({ add }: { add: (dataset: string) => void }) {
  const ready = useResource("readiness", () => api<Readiness>("/setup/readiness"));
  const { role } = useSession();
  return (
    <>
      <Async res={ready} label="Checking what is in place">
        {(r) => {
          const needed = r.items.filter((i) => i.required), done = needed.filter((i) => i.ready).length;
          const row = (i: Readiness["items"][number]) => (
            <li key={i.key} className={i.ready ? "done" : ""}>
              <Badge tone={i.ready ? "good" : i.required ? "warn" : "neutral"}>{i.ready ? "Done" : i.required ? "Needed" : "Optional"}</Badge>
              <span className="check-text"><strong>{i.label}</strong>{i.ready && i.key !== "profile" && <span className="muted"> · {plural(i.count, "record")}</span>}<br />
                <span className="muted">{i.ready ? DATASETS[i.key]?.enables ?? "Your restaurant's name, place and opening hours." : i.required ? i.hint : DATASETS[i.key]?.enables ?? i.hint}</span></span>
              {i.key in DATASETS && <Button variant={i.ready || !i.required ? "ghost" : "secondary"} onClick={() => add(i.key)} aria-label={`${i.ready ? "Add more to" : "Add"} ${i.label}`}>{i.ready ? "Add more" : "Add"}</Button>}
            </li>
          );
          return (
            <Card title={r.ready ? "Everything needed is in place" : "Getting your restaurant ready"} actions={<span className="muted">{done} of {needed.length} needed parts done</span>}>
              <div className="progress" role="img" aria-label={`${done} of ${needed.length} needed parts done`}><span style={{ width: `${(100 * done) / needed.length}%` }} /></div>
              {!r.ready && <p>Next: <strong>{needed.find((i) => !i.ready)!.label}</strong>. Work from the top down, because later parts refer to earlier ones.</p>}
              <ul className="checklist">{r.items.map(row)}</ul>
              <Button variant="ghost" onClick={ready.reload}>Check again</Button>
            </Card>
          );
        }}
      </Async>
      {role === "owner" && <ProfileForm saved={ready.reload} />}
    </>
  );
}

function ProfileForm({ saved }: { saved: () => void }) {
  const config = useResource("setupcfg", () => api<SetupConfig>("/setup/configuration"));
  const { refresh } = useSession();
  const [done, setDone] = useState(false);
  const save = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    await api("/setup/profile", { method: "PUT", body: Object.fromEntries(["name", "location", "cuisine", "operating_hours"].map((k) => [k, String(f.get(k) ?? "").trim()])) });
    setDone(true);
    saved();
    config.reload();
    await refresh();
  });
  return (
    <Card title="Restaurant details">
      <Async res={config}>{(c) => (
        <form className="form" onSubmit={(e) => { e.preventDefault(); setDone(false); void save.go(e.currentTarget); }}>
          <Field label="Name"><input name="name" required maxLength={200} defaultValue={c.restaurant.name} /></Field>
          <Field label="Location"><input name="location" required maxLength={200} defaultValue={c.restaurant.location ?? ""} /></Field>
          <Field label="Cuisine"><input name="cuisine" required maxLength={200} defaultValue={c.restaurant.cuisine ?? ""} /></Field>
          <Field label="Opening hours" hint="For example: 11:00–23:00"><input name="operating_hours" required maxLength={200} defaultValue={c.restaurant.operating_hours ?? ""} /></Field>
          <Button variant="primary" type="submit" busy={save.busy}>Save details</Button>
        </form>
      )}</Async>
      {save.error && <Notice tone="bad">{save.error}</Notice>}
      {done && <Notice tone="good">Details saved.</Notice>}
    </Card>
  );
}

const MAX_UPLOAD = 512 * 1024;

function Importer({ start, next }: { start: string; next: (dataset: string) => void }) {
  const config = useResource("setupcfg", () => api<SetupConfig>("/setup/configuration"));
  const [dataset, setDataset] = useState(start);
  const [source, setSource] = useState<{ headers: string[]; rows: string[][]; name: string } | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [saved, setSaved] = useState<ImportResult | null>(null);
  const fields = (dataset && config.data?.datasets[dataset]) || [], info = DATASETS[dataset];
  const reset = () => { setPreview(null); setSaved(null); };
  const read = useAction(async (file: File) => {
    reset();
    setSource(null);
    if (file.size > MAX_UPLOAD) throw new Error("This file is larger than 512 KB. Split it into smaller files and add them one after another.");
    if (!/\.(csv|xlsx)$/i.test(file.name)) throw new Error("Choose a CSV file or an Excel file ending in .xlsx.");
    const format = file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv";
    const parsed = await api<{ headers: string[]; rows: string[][] }>("/setup/file", { method: "POST", body: { format, content: await readBase64(file), dataset }, timeoutMs: 60_000 });
    setSource({ ...parsed, name: file.name });
    setMapping(Object.fromEntries(fields.map((f) => [f, guess(dataset, f, parsed.headers)])));
  });
  const [unit, setUnit] = useState<"rupees" | "paise" | null>(null);
  const [over, setOver] = useState(false);
  const rupees = (unit ?? (inRupees(mapping.price_paise ?? "") ? "rupees" : "paise")) === "rupees";
  const ready = source ? prepare(dataset, mapping, source, rupees) : { rows: [], notes: [] };
  const sample = !!source && exampleRows(dataset).some((e) => source.rows.some((r) => e.every((v) => r.includes(v))));
  const body = () => ({ restaurant_id: config.data!.restaurant.id, headers: source!.headers, mapping, rows: ready.rows });
  const check = useAction(async () => { reset(); setPreview(await api<ImportResult>(`/setup/imports/${dataset}/preview`, { method: "POST", body: body(), timeoutMs: 120_000 })); });
  const commit = useAction(async () => { setSaved(await api<ImportResult>(`/setup/imports/${dataset}/commit`, { method: "POST", body: body(), timeoutMs: 120_000 })); setPreview(null); });
  const template = (filled: boolean) => download(`${filled ? "example-" : ""}${dataset.replace(/_/g, "-")}.csv`, toCsv([templateHeaders(dataset, fields), ...(filled ? exampleRows(dataset) : [])]));
  const open = fields.filter((f) => !mapping[f]);
  return (
    <Async res={config} label="Loading">
      {(c) => (
        <>
          <Step no={1} title="What do you want to add?">
            <Field label={`Data for ${c.restaurant.name}`}>
              <select value={dataset} onChange={(e) => { setDataset(e.target.value); setSource(null); reset(); }}>
                <option value="">Choose</option>{Object.keys(c.datasets).map((d) => <option key={d} value={d}>{DATASETS[d]?.title ?? words(d)}</option>)}
              </select>
            </Field>
            {info && <p style={{ marginBottom: 0 }}>{info.enables}{info.first && <> <span className="muted">Add {info.first} first.</span></>}</p>}
          </Step>
          {dataset && <Step no={2} title="Choose your file">
            <p className="muted" style={{ marginTop: 0 }}>A CSV or Excel (.xlsx) file up to 512 KB, with one line of column names on top and at most {["sales_history", "order_log"].includes(dataset) ? "5,000" : "500"} rows. It needs these columns:</p>
            <DataTable rows={fields} rowKey={(f) => f} caption="Columns the file needs" columns={[{ key: "name", label: "Column", value: (f) => columnName(dataset, f) }, { key: "example", label: "Example", value: (f) => info?.columns[f]?.[1] || "–" }]} />
            <div className="row" style={{ marginTop: 12 }}><Button onClick={() => template(false)}>Download an empty template</Button><Button variant="ghost" onClick={() => template(true)}>Download a filled example</Button></div>
            <p className="muted" style={{ margin: "8px 0 0" }}>Both open in Excel and Google Sheets. Write dates as 30/11/2026 and prices in rupees.</p>
            <label className={"drop" + (over ? " over" : "")} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) void read.go(e.dataTransfer.files[0]); }}>
              <span><strong>Choose your filled file</strong><span className="muted"> or drop it here</span></span>
              <input type="file" aria-label="Your file" accept=".csv,.xlsx" onClick={(e) => { e.currentTarget.value = ""; }} onChange={(e) => e.target.files?.[0] && void read.go(e.target.files[0])} />
            </label>
            {read.busy && <p className="muted" role="status">Reading the file…</p>}
            {read.error && <Notice tone="bad" title="The file could not be read.">{read.error}</Notice>}
            {source?.rows.length === 0 && <Notice tone="info">The file has column names but no rows below them.</Notice>}
          </Step>}
          {source && source.rows.length > 0 && <Step no={3} title="Match the columns">
            <p className="muted" style={{ marginTop: 0 }}>{source.name} has {plural(source.rows.length, "row")}. {open.length ? `Choose the column for: ${open.map((f) => columnName(dataset, f)).join(", ")}.` : "Every column was found. Change one if it is wrong."}</p>
            <div className="form">
              {fields.map((f) => (
                <Field key={f} label={columnName(dataset, f)}><select value={mapping[f] ?? ""} onChange={(e) => { setMapping({ ...mapping, [f]: e.target.value }); reset(); }}><option value="" disabled>Choose a column</option>{source.headers.map((h) => <option key={h} value={h}>{h}</option>)}</select></Field>
              ))}
            </div>
            {dataset === "menu" && mapping.price_paise && <div className="form" style={{ marginTop: 12 }}><Field label="The prices in this file are in"><select value={rupees ? "rupees" : "paise"} onChange={(e) => { setUnit(e.target.value as "rupees" | "paise"); reset(); }}><option value="rupees">Rupees (240 is ₹240)</option><option value="paise">Paise (24000 is ₹240)</option></select></Field></div>}
            <div className="stack file-notes">{sample && <Notice tone="warn" title="These look like our example rows.">Replace them with your own before you save.</Notice>}
            {ready.notes.length > 0 && <Notice tone="info" title="Please check how your file is read:"><List items={ready.notes} /></Notice>}</div>
            <div className="row" style={{ marginTop: 14 }}><Button variant="primary" busy={check.busy} disabled={open.length > 0} onClick={() => void check.go()}>Check the file</Button><span className="muted">Nothing is saved yet.</span></div>
            {check.error && <Notice tone="bad" title="The file could not be checked.">{check.error}</Notice>}
          </Step>}
          {preview && <Step no={4} title={preview.errors.length ? "Correct the file" : "Look it over and save"}><ImportOutcome dataset={dataset} result={preview} source={source} mapping={mapping} commit={() => void commit.go()} busy={commit.busy} /></Step>}
          {commit.error && <Notice tone="bad" title="Nothing was saved.">{commit.error}</Notice>}
          {saved && (saved.errors.length ? <ImportOutcome dataset={dataset} result={saved} source={source} mapping={mapping} /> : <Notice tone="good" title="Saved.">{saved.status === "already_applied" ? "This file had already been added, so nothing changed." : `${plural(saved.added, "row")} added to ${info?.title ?? words(dataset)}.`} <Next after={dataset} add={(d) => { if (d === dataset) { setSource(null); reset(); } else next(d); }} /></Notice>)}
        </>
      )}
    </Async>
  );
}

function Step({ no, title, children }: { no: number; title: string; children: ReactNode }) {
  return <section className="card guide-step" aria-label={`Step ${no}: ${title}`}><span className="step-no" aria-hidden="true">{no}</span><div style={{ minWidth: 0 }}><h2>{title}</h2>{children}</div></section>;
}

/** What to add after a saved file: the next needed part that is still missing, in the order the parts build on each other. */
function Next({ after, add }: { after: string; add: (dataset: string) => void }) {
  const ready = useResource("next-step", () => api<Readiness>("/setup/readiness"));
  const open = ready.data?.items.find((i) => i.required && !i.ready && i.key in DATASETS && i.key !== after);
  if (!ready.data) return null;
  return open ? <Button onClick={() => add(open.key)}>Next: {open.label}</Button>
    : <>{ready.data.ready && "Everything needed is in place. "}<a href="#/overview">Open Overview</a> <Button variant="ghost" onClick={() => add("")}>Add something else</Button></>;
}

function ImportOutcome({ dataset, result, source, mapping, commit, busy }: { dataset: string; result: ImportResult; source: { headers: string[]; rows: string[][] } | null; mapping: Record<string, string>; commit?: () => void; busy?: boolean }) {
  const rows = source?.rows.length ?? 0;
  // Row 1 of the file holds the column names, so the first record is row 2.
  const line = (row: number) => source?.rows[row - 2] ?? [], shown = Object.keys(mapping).slice(0, 3);
  const save = () => download(`correct-${dataset.replace(/_/g, "-")}.csv`, toCsv([[...source!.headers, "Problem"], ...result.errors.map((e) => [...line(e.row), explain(dataset, e.message)])]));
  if (result.errors.length)
    return (
      <>
        <Notice tone="bad" title={`${plural(result.error_count, "row")} ${result.error_count === 1 ? "needs" : "need"} correcting.`}>Nothing was saved. Correct {result.error_count === 1 ? "it" : "them"} in your file, then choose the file again.</Notice>
        <DataTable rows={result.errors} rowKey={(e, i) => `${e.row}-${i}`} pageSize={10} caption="Rows with errors" columns={[{ key: "row", label: "Row in your file", value: (e) => e.row, render: (e) => `Row ${e.row}` }, { key: "message", label: "What to correct", value: (e) => explain(dataset, e.message) },
          ...shown.map((f) => ({ key: f, label: columnName(dataset, f).replace(/\s*\(.*\)$/, ""), value: (e: ImportResult["errors"][number]) => line(e.row)[source?.headers.indexOf(mapping[f]) ?? -1] || "empty" }))]} />
        {source && <div className="row" style={{ marginTop: 12 }}><Button onClick={save}>Download these rows with the problem</Button>{result.error_count > result.errors.length && <span className="muted">The first {result.errors.length} are listed.</span>}</div>}
      </>
    );
  if (result.status === "already_applied") return <Notice tone="info">This file has already been added. Nothing would change.</Notice>;
  const preview = result.preview ?? [];
  const keys = Object.keys(preview[0] ?? {});
  return (
    <>
      <p style={{ marginTop: 0 }}>All {plural(rows, "row")} are fine: {result.added} new, {result.unchanged} already stored. Nothing is saved yet. These are the first ones:</p>
      {result.warnings.map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
      <DataTable rows={preview} rowKey={(_, i) => i} caption="Preview" pageSize={8} columns={keys.map((k) => ({ key: k, label: columnName(dataset, k), value: (r: Record<string, unknown>) => (r[k] == null ? "" : k === "price_paise" ? paise(Number(r[k])) : k === "available" ? (Number(r[k]) ? "yes" : "no") : tidy(String(r[k]))) }))} />
      {commit && <div className="row" style={{ marginTop: 14 }}><Button variant="primary" busy={busy} onClick={commit}>Save {plural(result.added, "new row")}</Button></div>}
    </>
  );
}

function History() {
  const imports = useResource("imports", () => api<{ id: number; user_id: number; dataset: string; row_count: number; status: string; created_at: string }[]>("/setup/imports"));
  return (
    <Card title="Past imports">
      <Async res={imports}>{(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Import history" empty="No imports yet." columns={[
        { key: "created_at", label: "When", render: (r) => dateTime(r.created_at) }, { key: "dataset", label: "What", value: (r) => DATASETS[r.dataset]?.title ?? words(r.dataset) },
        { key: "row_count", label: "Rows", align: "right" }, { key: "status", label: "Status", value: (r) => words(r.status) }, { key: "user_id", label: "By user", align: "right" },
      ]} />}</Async>
    </Card>
  );
}

function Quality() {
  const report = useResource("quality", () => api<S["Report"]>("/data/quality", { timeoutMs: 60_000 }));
  return (
    <Async res={report} label="Checking the records">
      {(r) => (
        <>
          {r.synthetic && <Notice tone="warn">This is the demonstration restaurant. Its orders, stock and staff are invented, so they show how this page works but prove nothing about a real kitchen.</Notice>}
          <Card title="Can sales be forecast?">
            <DataTable rows={r.forecasting.flatMap((s) => ([["the next day", s.next_day_ready, s.next_day], ["seven days", s.seven_day_ready, s.seven_day]] as const).map(([name, ready, checks]) => ({ s, name, ready, checks })))}
              rowKey={(x) => x.s.source + x.name} caption="Forecasting readiness" columns={[
                { key: "use", label: "Use", value: (x) => `Forecast ${x.name} from ${x.s.label.toLowerCase()}` },
                { key: "ready", label: "Ready", value: (x) => (x.ready ? 1 : 0), render: (x) => <Badge tone={x.ready ? "good" : "warn"}>{x.ready ? "Yes" : "Not yet"}</Badge> },
                { key: "found", label: "Found", value: (x) => x.s.dates ? `${plural(x.s.dates, "day")}, ${day(x.s.first_date)} to ${day(x.s.last_date)}` : "No days" },
                { key: "missing", label: "Missing", value: (x) => x.checks.filter((c) => !c.met).map((c) => `${c.criterion.toLowerCase()}: ${c.actual}, ${c.required} needed`).join("; ") || "–" },
              ]} />
          </Card>
          <Card title="Problems found in your records">
            {r.issues.length === 0 ? <Notice tone="good">None of the {r.checks_run} checks found a problem.</Notice> : (
              <>
                <p style={{ marginTop: 0 }}>{r.issues.length} of {r.checks_run} checks found something. Records are never corrected automatically.</p>
                <DataTable rows={r.issues} rowKey={(i) => i.check} caption="Problems" columns={[
                  { key: "check", label: "Problem" }, { key: "severity", label: "Level", render: (i) => <Badge tone={SEVERITY[i.severity] ?? "warn"}>{words(i.severity)}</Badge> },
                  { key: "count", label: "Records", align: "right" }, { key: "examples", label: "Examples", value: (i) => i.examples.join(", ") }, { key: "fix", label: "What to do" },
                ]} />
              </>
            )}
          </Card>
          <div className="card"><Advanced title="How close is the simulator to your real kitchen?">
            <p style={{ marginTop: 0 }}><Badge tone={r.calibration.ready ? "good" : "info"}>{r.calibration.ready ? "Can be compared" : "Not known yet"}</Badge> {r.calibration.summary}</p>
            <DataTable rows={r.calibration.needs} rowKey={(n) => n.name} caption="Needed for calibration" columns={[
              { key: "name", label: "Needed" }, { key: "status", label: "Status", value: (n) => words(n.status) }, { key: "found", label: "Found" }, { key: "needed", label: "Needed amount" }, { key: "how", label: "How to get it" },
            ]} />
            {r.calibration.durations.some((d) => d.usable) && (
              <DataTable rows={r.calibration.durations.filter((d) => d.usable)} rowKey={(d) => d.dish} caption="Measured preparation minutes, next to the menu's" columns={[
                { key: "dish", label: "Dish" }, { key: "recorded_minutes", label: "Menu", align: "right" }, { key: "median_minutes", label: "Median", align: "right" },
                { key: "p10_minutes", label: "Fastest 10%", align: "right" }, { key: "p90_minutes", label: "Slowest 10%", align: "right" }, { key: "timed_orders", label: "Timed orders", align: "right" },
              ]} />
            )}
          </Advanced>
          <Advanced title="Everything that is recorded, field by field">
            <DataTable rows={r.fields} rowKey={(f) => f.field} caption="Recorded fields" columns={[
              { key: "field", label: "Field" }, { key: "status", label: "Status", value: (f) => words(f.status) }, { key: "records", label: "Records", align: "right" },
              { key: "expected", label: "Expected", align: "right" }, { key: "needed_for", label: "Needed for", value: (f) => f.needed_for.join(", ") }, { key: "note", label: "Meaning and limits" },
            ]} />
          </Advanced></div>
        </>
      )}
    </Async>
  );
}

/* Account and access: password, and for owners who may use this restaurant. */

function Account() {
  const { me, role, current } = useSession();
  const [done, setDone] = useState<string | null>(null);
  const change = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    if (f.get("new") !== f.get("again")) throw new Error("The new passwords differ.");
    await api("/auth/password", { method: "POST", body: { current: f.get("current"), new: f.get("new") } });
    form.reset();
    setDone("Password changed. Your other sessions were signed out.");
  });
  return (
    <Page title="Account & Access" intro="Your account, and for owners, who may use this restaurant.">
      <Card title="Your account">
        <Pairs rows={[["Username", me.username], ["User number", me.id], ["Restaurant", current?.name ?? "None selected"], ["Role", role ? words(role) : me.platform_admin ? "Platform administrator" : "–"]]} />
        <p className="muted">Give your user number to a restaurant owner who wants to add you.</p>
      </Card>
      <div className="card"><Advanced title="Change your password" open={change.error || done ? true : undefined}>
        <form className="form" onSubmit={(e) => { e.preventDefault(); setDone(null); void change.go(e.currentTarget); }}>
          <Field label="Current password"><input name="current" type="password" autoComplete="current-password" required maxLength={256} /></Field>
          <Field label="New password" hint="At least 12 characters."><input name="new" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
          <Field label="Repeat new password"><input name="again" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
          <Button variant="primary" type="submit" busy={change.busy}>Change password</Button>
        </form>
        {change.error && <Notice tone="bad">{change.error}</Notice>}
        {done && <Notice tone="good">{done}</Notice>}
      </Advanced></div>
      {role === "owner" && <Access />}
      {isManager(role) && role !== "owner" && <Notice tone="info">Only the owner can give or remove access to this restaurant.</Notice>}
    </Page>
  );
}

function Access() {
  const people = useResource("members", () => api<Member[]>("/auth/memberships"));
  const grant = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    await api("/auth/memberships", { method: "POST", body: { user_id: Number(f.get("user")), role: f.get("role") } });
    form.reset();
    people.reload();
  });
  const revoke = useAction(async (id: number) => {
    await api(`/auth/memberships/${id}`, { method: "DELETE" });
    people.reload();
  });
  return (
    <Card title="Who can use this restaurant">
      <Async res={people}>{(rows) => <DataTable rows={rows} rowKey={(p) => p.user_id} caption="People with access" columns={[
        { key: "username", label: "Username" }, { key: "role", label: "Role", value: (p) => words(p.role) }, { key: "user_id", label: "User number", align: "right" },
        { key: "actions", label: "Actions", value: () => "", render: (p) => p.role === "owner" ? null : (
          <ConfirmButton label="Remove access…" title={`Remove ${p.username}'s access?`} body={`${p.username} will no longer be able to open this restaurant. You can give access again later.`} confirm="Remove access" busy={revoke.busy} onConfirm={() => void revoke.go(p.user_id)} />
        ) },
      ]} />}</Async>
      {revoke.error && <Notice tone="bad">{revoke.error}</Notice>}
      <Invitations />
      <Advanced title="Give access to someone who already has an account">
      <p className="muted">If the person already has an account, enter the user number shown under their Account & Access.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void grant.go(e.currentTarget); }}>
        <Field label="User number"><input name="user" type="number" min={1} required /></Field>
        <Field label="Role"><select name="role" defaultValue="service_staff"><option value="service_staff">Waiter: orders</option><option value="kitchen_staff">Kitchen staff: orders, kitchen and stock</option><option value="manager">Manager: all restaurant pages, but not who has access</option></select></Field>
        <Button variant="primary" type="submit" busy={grant.busy}>Give access</Button>
      </form>
      {grant.error && <Notice tone="bad">{grant.error}</Notice>}
      </Advanced>
    </Card>
  );
}

function Invitations() {
  const list = useResource("invitations", () => api<StaffInvitation[]>("/auth/invitations"));
  const [made, setMade] = useState<Parameters<typeof InvitationLink>[0]["invitation"] | null>(null);
  const send = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    setMade(await api("/auth/invitations", { method: "POST", body: { username: String(f.get("username") ?? "").trim(), role: f.get("role") } }));
    form.reset();
    list.reload();
  });
  const revoke = useAction(async (id: number) => { await api(`/auth/invitations/${id}`, { method: "DELETE" }); list.reload(); });
  const state = (i: StaffInvitation) => (i.accepted_at ? "accepted" : i.revoked_at ? "withdrawn" : new Date(i.expires_at) < new Date() ? "expired" : "open");
  return (
    <>
      <h3 style={{ marginTop: 16 }}>Invite someone new</h3>
      <p className="muted">They receive a link, choose their own password and join with the role you pick. The link works once, for 7 days.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); setMade(null); void send.go(e.currentTarget); }}>
        <Field label="Username for them"><input name="username" required maxLength={100} pattern="[a-zA-Z0-9_.@\-]+" /></Field>
        <Field label="Role"><select name="role" defaultValue="service_staff"><option value="service_staff">Waiter: orders</option><option value="kitchen_staff">Kitchen staff: orders, kitchen and stock</option><option value="manager">Manager: all restaurant pages, but not who has access</option></select></Field>
        <Button variant="primary" type="submit" busy={send.busy}>Create invitation</Button>
      </form>
      {send.error && <Notice tone="bad">{send.error}</Notice>}
      {made && <InvitationLink invitation={made} />}
      <Async res={list}>{(rows) => rows.length === 0 ? null : (
        <DataTable rows={rows} rowKey={(i) => i.id} caption="Invitations" columns={[
          { key: "username", label: "Username" }, { key: "role", label: "Role", value: (i) => words(i.role) },
          { key: "state", label: "State", value: state, render: (i) => <Badge tone={state(i) === "open" ? "info" : state(i) === "accepted" ? "good" : "neutral"}>{words(state(i))}</Badge> },
          { key: "expires_at", label: "Valid until", render: (i) => dateTime(i.expires_at) },
          { key: "actions", label: "Actions", value: () => "", render: (i) => state(i) !== "open" || i.role === "owner" ? null : <Button variant="ghost" busy={revoke.busy} onClick={() => void revoke.go(i.id)}>Withdraw</Button> },
        ]} />
      )}</Async>
      {revoke.error && <Notice tone="bad">{revoke.error}</Notice>}
    </>
  );
}

interface MyRequest { id: number; name: string; status: "pending" | "approved" | "rejected"; created_at: string; decided_at: string | null; note: string | null; restaurant_id: number | null }

/** Ask the platform administrator for a restaurant. Nothing is created until they approve it. */
function NewRestaurant() {
  const { refresh, me } = useSession();
  const mine = useResource("my-requests", () => api<MyRequest[]>("/restaurants/requests"));
  const [sent, setSent] = useState(false);
  const make = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    const body = Object.fromEntries(["name", "location", "cuisine", "operating_hours"].map((k) => [k, String(f.get(k) ?? "").trim()]));
    await api("/restaurants", { method: "POST", body });
    form.reset();
    setSent(true);
    mine.reload();
  });
  const waiting = mine.data?.some((r) => r.status === "pending");
  const approved = mine.data?.some((r) => r.status === "approved" && !me.memberships.some((m) => m.id === r.restaurant_id));
  return (
    <Page title="Request a Restaurant" intro={me.memberships.length ? "Ask for another restaurant. A platform administrator checks each request; once approved, you are its owner and its records are kept apart from your other restaurants." : "You have no restaurant yet. If you were invited, open the link you received. Otherwise ask for a restaurant here; a platform administrator checks each request."}>
      {!me.memberships.length && <Notice tone="info">Your user number is {me.id}. An owner can use it to give you access.</Notice>}
      {sent && <Notice tone="good">Request sent. It is waiting for a platform administrator's approval.</Notice>}
      {approved && <Notice tone="good">A request was approved. <Button variant="ghost" onClick={() => void refresh()}>Open it</Button></Notice>}
      <Async res={mine}>{(rows) => rows.length === 0 ? null : (
        <Card title="Your requests">
          <DataTable rows={rows} rowKey={(r) => r.id} caption="Your requests" columns={[
            { key: "created_at", label: "Sent", render: (r) => dateTime(r.created_at) }, { key: "name", label: "Restaurant" },
            { key: "status", label: "Status", render: (r) => <Badge tone={r.status === "approved" ? "good" : r.status === "pending" ? "info" : "neutral"}>{r.status === "pending" ? "Waiting for approval" : words(r.status)}</Badge> },
            { key: "note", label: "Note", value: (r) => r.note || "–" },
          ]} />
        </Card>
      )}</Async>
      {!waiting && <Card title="New request">
        <form className="form" onSubmit={(e) => { e.preventDefault(); void make.go(e.currentTarget); }}>
          <Field label="Name"><input name="name" required maxLength={200} /></Field>
          <Field label="Location"><input name="location" required maxLength={200} /></Field>
          <Field label="Cuisine"><input name="cuisine" required maxLength={200} /></Field>
          <Field label="Opening hours" hint="For example: 11:00–23:00"><input name="operating_hours" required maxLength={200} /></Field>
          <Button variant="primary" type="submit" busy={make.busy}>Send request</Button>
        </form>
        {make.error && <Notice tone="bad">{make.error}</Notice>}
        <List items={["After approval, add the menu, stations, stock, recipes and team under Restaurant Data. Templates and examples are there."]} />
      </Card>}
    </Page>
  );
}
