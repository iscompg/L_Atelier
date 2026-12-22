import { useState, type FormEvent } from "react";
import { api, type S } from "../api/client";
import type { ImportResult, Member, Monitor, MonitorConfig, Proposal, Readiness, SetupConfig, StaffInvitation } from "../api/types";
import { InvitationLink } from "./platform";
import { DataTable } from "../components/table";
import { Async, Badge, ConfirmButton, Button, Card, Field, Grid, List, Notice, Page, Pairs, Stat, Tabs, type Tone } from "../components/ui";
import { dateTime, words } from "../lib/format";
import { readBase64, useAction, useResource } from "../lib/hooks";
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
  const run = useAction(async () => {
    const s = await api<{ signals: number; proposals: number; failed: number }>("/monitor/run", { method: "POST", timeoutMs: 60_000 });
    setScan(`${s.signals} active conditions, ${s.proposals} new proposals, ${s.failed} failed investigations.`);
    monitor.reload();
  });
  return (
    <Page title="Alerts & Approvals" intro="Smart Alerts watch the records for conditions that need attention and prepare a suggestion for each. Review and Approve: a suggestion is never carried out on its own, and approving it records your decision without changing any record."
      actions={<Button variant="primary" busy={run.busy} disabled={!monitor.data?.config} onClick={() => { setScan(null); void run.go(); }}>Run scan now</Button>}>
      {scan && <Notice tone="good">{scan}</Notice>}
      {run.error && <Notice tone="bad">{run.error}</Notice>}
      <Async res={monitor} label="Loading alerts and proposals">
        {(m) => {
          const pending = m.proposals.filter((p) => p.effective_status === "pending");
          const open = m.alerts.filter((a) => !a.resolved_at);
          return (
            <>
              <Grid min={180}>
                <Stat label="Awaiting review" value={pending.length} tone={pending.length ? "info" : "neutral"} />
                <Stat label="Open alerts" value={open.length} tone={open.length ? "warn" : "good"} />
                <Stat label="Smart Alerts" value={m.config?.enabled ? "On" : "Off"} hint={m.config ? `Every ${m.config.interval_seconds} s` : "Not configured"} />
              </Grid>
              <MonitorSettings config={m.config} saved={monitor.reload} />
              <Card>
                <Tabs label="Section" value={tab} onChange={setTab} tabs={[
                  { id: "proposals", label: `Review and Approve (${pending.length})` }, { id: "alerts", label: `Smart Alerts (${open.length})` },
                  { id: "audit", label: "Audit log" }, { id: "status", label: "System status" },
                ]} />
                <div className="stack" style={{ marginTop: 12 }}>
                  {tab === "proposals" && (m.proposals.length === 0 ? <p className="empty">No proposals recorded.</p> :
                    [...pending, ...m.proposals.filter((p) => p.effective_status !== "pending")].map((p) => <ProposalCard key={p.id} p={p} reviewed={monitor.reload} />))}
                  {tab === "alerts" && (
                    <DataTable rows={m.alerts} rowKey={(a) => a.id} caption="Alerts" empty="No alerts recorded." search={(a) => `${a.kind} ${a.resource}`} columns={[
                      { key: "id", label: "Alert", render: (a) => `#${a.id}` }, { key: "kind", label: "Condition", value: (a) => words(a.kind) }, { key: "resource", label: "Resource" },
                      { key: "severity", label: "State", value: (a) => (a.resolved_at ? "resolved" : a.severity), render: (a) => (a.resolved_at ? <Badge tone="good">Resolved</Badge> : <Badge tone={SEVERITY[a.severity] ?? "warn"}>{words(a.severity)}</Badge>) },
                      { key: "first_seen", label: "First seen", render: (a) => dateTime(a.first_seen) }, { key: "last_seen", label: "Last seen", render: (a) => dateTime(a.last_seen) },
                      { key: "evidence", label: "Evidence", value: () => "", render: (a) => <details><summary>Show</summary>{json(a.evidence)}</details> },
                    ]} />
                  )}
                  {tab === "audit" && (
                    <DataTable rows={m.audit} rowKey={(a) => a.id} caption="Audit log" empty="Nothing recorded yet." search={(a) => a.event} columns={[
                      { key: "recorded_at", label: "When", render: (a) => dateTime(a.recorded_at) }, { key: "event", label: "Event", value: (a) => words(a.event) },
                      { key: "actor", label: "By user", render: (a) => a.actor ?? "System" }, { key: "proposal_id", label: "Proposal", render: (a) => a.proposal_id ?? "–" },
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
    </Page>
  );
}

function ProposalCard({ p, reviewed }: { p: Proposal; reviewed: () => void }) {
  const [feedback, setFeedback] = useState("");
  const review = useAction(async (decision: "approved" | "rejected") => {
    await api(`/monitor/proposals/${p.id}/review`, { method: "POST", body: { decision, feedback } });
    reviewed();
  });
  return (
    <Card title={`Proposal ${p.id}${p.alert_id ? ` · alert #${p.alert_id}` : ""}`} actions={<Badge tone={PROPOSAL[p.effective_status] ?? "neutral"}>{words(p.effective_status)}</Badge>}>
      <p style={{ marginTop: 0 }}>{p.action}</p>
      <Pairs rows={[["Created", dateTime(p.created_at)], ["Expires", dateTime(p.expires_at)], ...(p.reviewed_at ? [["Reviewed", `${dateTime(p.reviewed_at)} by user ${p.reviewer}`] as [string, string]] : [])]} />
      {p.feedback && <p><strong>Feedback:</strong> {p.feedback}</p>}
      <details><summary>Evidence</summary>{json(p.evidence)}</details>
      <details><summary>How we found this (advanced)</summary>{json(p.trace)}</details>
      {p.effective_status === "pending" && (
        <div className="form" style={{ marginTop: 10 }}>
          <Field label="Feedback (optional)" wide><input value={feedback} maxLength={500} onChange={(e) => setFeedback(e.target.value)} /></Field>
          <div className="row">
            <Button variant="primary" busy={review.busy} onClick={() => void review.go("approved")}>Approve</Button>
            <Button variant="danger" busy={review.busy} onClick={() => void review.go("rejected")}>Reject</Button>
          </div>
        </div>
      )}
      {review.error && <Notice tone="bad">{review.error}</Notice>}
    </Card>
  );
}

function MonitorSettings({ config, saved }: { config: MonitorConfig | null; saved: () => void }) {
  const [done, setDone] = useState(false);
  const save = useAction(async (form: FormData) => {
    let staffing: Record<string, number>;
    try {
      staffing = JSON.parse(String(form.get("staffing") || "{}"));
    } catch {
      throw new Error('Enter minimum staff as a JSON object, for example {"chef": 2}.');
    }
    const n = (k: string) => Number(form.get(k));
    await api("/monitor/config", { method: "PUT", body: {
      enabled: form.get("enabled") === "on", interval_seconds: n("interval"), cooldown_seconds: n("cooldown"), expiry_minutes: n("expiry"),
      kitchen_percent: n("kitchen"), staffing, include_context: form.get("context") === "on",
    } });
    setDone(true);
    saved();
  });
  const c = config;
  return (
    <>
    <details className="card" open={!c}>
      <summary>Smart Alert settings</summary>
      <form className="form" style={{ marginTop: 10 }} onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); setDone(false); void save.go(new FormData(e.currentTarget)); }}>
        <label className="check"><input type="checkbox" name="enabled" defaultChecked={c?.enabled ?? false} />Background scans on</label>
        <Field label="Scan every (seconds)"><input name="interval" type="number" min={15} max={86400} defaultValue={c?.interval_seconds ?? 300} /></Field>
        <Field label="Wait before re-investigating (seconds)"><input name="cooldown" type="number" min={1} max={86400} defaultValue={c?.cooldown_seconds ?? 900} /></Field>
        <Field label="Proposal valid for (minutes)"><input name="expiry" type="number" min={1} max={1440} defaultValue={c?.expiry_minutes ?? 60} /></Field>
        <Field label="Kitchen busy threshold (%)"><input name="kitchen" type="number" min={1} max={100} defaultValue={c?.kitchen_percent ?? 100} /></Field>
        <Field label="Minimum available staff by role" hint='JSON, for example {"chef": 2}'><input name="staffing" defaultValue={JSON.stringify(c?.staffing ?? {})} /></Field>
        <label className="check"><input type="checkbox" name="context" defaultChecked={c?.include_context ?? false} />Include team SOPs and shared management memory</label>
        <Button variant="primary" type="submit" busy={save.busy}>Save settings</Button>
      </form>
    </details>
    {/* Outside the panel: it closes once settings exist, and the outcome must stay visible. */}
    {save.error && <Notice tone="bad">{save.error}</Notice>}
    {done && <Notice tone="good">Settings saved.</Notice>}
    </>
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

/* Setup and data: the restaurant profile, imports with validation and preview before anything is saved, import history and data quality. */

function Setup() {
  const [tab, setTab] = useState<"start" | "import" | "quality" | "history">("start");
  return (
    <Page title="Restaurant Data" intro="Bring in the restaurant's menu, stock, recipes, staff and sales history, and see what is still missing. Every import is checked and previewed before anything is saved.">
      <Tabs label="Section" value={tab} onChange={setTab} tabs={[{ id: "start", label: "Getting started" }, { id: "import", label: "Import data" }, { id: "quality", label: "Data quality" }, { id: "history", label: "Import history" }]} />
      {tab === "start" && <GettingStarted importNow={() => setTab("import")} />}
      {tab === "import" && <Importer />}
      {tab === "quality" && <Quality />}
      {tab === "history" && <History />}
    </Page>
  );
}

/** What the restaurant still needs before it can run on L'Atelier, in plain words, and the owner's restaurant details. */
function GettingStarted({ importNow }: { importNow: () => void }) {
  const ready = useResource("readiness", () => api<Readiness>("/setup/readiness"));
  const { role } = useSession();
  return (
    <>
      <Async res={ready} label="Checking what is in place">
        {(r) => (
          <Card title={r.ready ? "Ready to run" : "Not ready yet"} actions={<Badge tone={r.ready ? "good" : "warn"}>{r.items.filter((i) => i.required && i.ready).length} of {r.items.filter((i) => i.required).length} required</Badge>}>
            {r.ready
              ? <Notice tone="good">Everything required is in place. Orders, the kitchen and stock can be run from L'Atelier.</Notice>
              : <Notice tone="warn" title="Still missing:">{r.missing.join(", ")}.</Notice>}
            <ul className="checklist">
              {r.items.map((i) => (
                <li key={i.key} className={i.ready ? "done" : ""}>
                  <Badge tone={i.ready ? "good" : i.required ? "warn" : "neutral"}>{i.ready ? "Done" : i.required ? "Needed" : "Optional"}</Badge>
                  <span><strong>{i.label}</strong>{i.count > 0 && <span className="muted"> · {i.count} recorded</span>}{!i.ready && <><br /><span className="muted">{i.hint}</span></>}</span>
                </li>
              ))}
            </ul>
            <div className="row"><Button variant="primary" onClick={importNow}>Import data</Button><Button variant="ghost" onClick={ready.reload}>Check again</Button></div>
          </Card>
        )}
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

function Importer() {
  const config = useResource("setupcfg", () => api<SetupConfig>("/setup/configuration"));
  const [dataset, setDataset] = useState("");
  const [source, setSource] = useState<{ headers: string[]; rows: string[][]; name: string } | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [saved, setSaved] = useState<ImportResult | null>(null);
  const fields = (dataset && config.data?.datasets[dataset]) || [];
  const reset = () => { setPreview(null); setSaved(null); };
  const read = useAction(async (file: File) => {
    reset();
    if (file.size > MAX_UPLOAD) throw new Error("Choose a file of 512 KiB or less.");
    const format = file.name.toLowerCase().endsWith(".xlsx") ? "xlsx" : "csv";
    const parsed = await api<{ headers: string[]; rows: string[][] }>("/setup/file", { method: "POST", body: { format, content: await readBase64(file), dataset }, timeoutMs: 60_000 });
    setSource({ ...parsed, name: file.name });
    setMapping(Object.fromEntries(fields.map((f) => [f, parsed.headers.includes(f) ? f : parsed.headers[0] ?? ""])));
  });
  const body = () => ({ restaurant_id: config.data!.restaurant.id, headers: source!.headers, mapping, rows: source!.rows });
  const check = useAction(async () => { setSaved(null); setPreview(await api<ImportResult>(`/setup/imports/${dataset}/preview`, { method: "POST", body: body(), timeoutMs: 120_000 })); });
  const commit = useAction(async () => { setSaved(await api<ImportResult>(`/setup/imports/${dataset}/commit`, { method: "POST", body: body(), timeoutMs: 120_000 })); setPreview(null); });
  const template = () => {
    const url = URL.createObjectURL(new Blob([fields.join(",") + "\n"], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `${dataset}.csv` });
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Async res={config} label="Loading the restaurant profile">
      {(c) => (
        <>
          <Card title={c.restaurant.name}>
            <Pairs rows={[["Location", c.restaurant.location ?? "–"], ["Cuisine", c.restaurant.cuisine ?? "–"], ["Opening hours", c.restaurant.operating_hours ?? "–"]]} />
          </Card>
          <Card title="Import a dataset">
            <div className="form">
              <Field label="Dataset" hint="Add stations before menu items, ingredients before recipes, and suppliers before supplier items. Prices are in paise.">
                <select value={dataset} onChange={(e) => { setDataset(e.target.value); setSource(null); reset(); }}>
                  <option value="">Choose</option>{Object.keys(c.datasets).map((d) => <option key={d} value={d}>{words(d)}</option>)}
                </select>
              </Field>
              {dataset && <Field label="CSV or Excel file" hint="Up to 512 KiB, with a header row."><input type="file" accept=".csv,.xlsx" onChange={(e) => e.target.files?.[0] && void read.go(e.target.files[0])} /></Field>}
              {dataset && <Button type="button" variant="ghost" onClick={template}>Download CSV template</Button>}
            </div>
            {dataset && <p className="muted">Columns: {fields.join(", ")}</p>}
            {read.busy && <p className="muted">Reading the file…</p>}
            {read.error && <Notice tone="bad">{read.error}</Notice>}
            {source && (source.rows.length === 0 ? <Notice tone="info">The file has no rows below the header.</Notice> : (
              <div className="stack">
                <strong>{source.name}: {source.rows.length} rows. Match each field to a column in the file.</strong>
                <div className="form">
                  {fields.map((f) => (
                    <Field key={f} label={f}><select value={mapping[f] ?? ""} onChange={(e) => { setMapping({ ...mapping, [f]: e.target.value }); reset(); }}>{source.headers.map((h) => <option key={h} value={h}>{h}</option>)}</select></Field>
                  ))}
                </div>
                <div className="row"><Button variant="primary" busy={check.busy} onClick={() => void check.go()}>Validate and preview</Button></div>
                {check.error && <Notice tone="bad">{check.error}</Notice>}
              </div>
            ))}
          </Card>
          {preview && <ImportOutcome result={preview} rows={source?.rows.length ?? 0} commit={() => void commit.go()} busy={commit.busy} />}
          {commit.error && <Notice tone="bad">{commit.error}</Notice>}
          {saved && (saved.errors.length ? <ImportOutcome result={saved} rows={source?.rows.length ?? 0} /> : <Notice tone="good">Import {words(saved.status)}. {saved.added} rows added.</Notice>)}
        </>
      )}
    </Async>
  );
}

function ImportOutcome({ result, rows, commit, busy }: { result: ImportResult; rows: number; commit?: () => void; busy?: boolean }) {
  if (result.errors.length)
    return (
      <Card title={`${result.error_count} rows need correcting`}>
        <Notice tone="bad">Nothing was saved. Correct the file and preview again.</Notice>
        <DataTable rows={result.errors} rowKey={(e, i) => `${e.row}-${i}`} caption="Rows with errors" columns={[{ key: "row", label: "Row", align: "right" }, { key: "error", label: "Problem" }]} />
      </Card>
    );
  if (result.status === "already_applied") return <Notice tone="info">This import has already been applied.</Notice>;
  const preview = result.preview ?? [];
  const keys = Object.keys(preview[0] ?? {});
  return (
    <Card title="Preview" actions={commit && <Button variant="primary" busy={busy} onClick={commit}>Save import</Button>}>
      <p style={{ marginTop: 0 }}>{rows} rows validated: {result.added} new, {result.unchanged} already stored. Nothing is saved yet. Showing the first rows.</p>
      {result.warnings.map((w) => <Notice key={w} tone="warn">{w}</Notice>)}
      <DataTable rows={preview} rowKey={(_, i) => i} caption="Preview" pageSize={20} columns={keys.map((k) => ({ key: k, label: k, value: (r: Record<string, unknown>) => (r[k] == null ? "" : String(r[k])) }))} />
    </Card>
  );
}

function History() {
  const imports = useResource("imports", () => api<{ id: number; user_id: number; dataset: string; row_count: number; status: string; created_at: string }[]>("/setup/imports"));
  return (
    <Card title="Import history">
      <Async res={imports}>{(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Import history" empty="No imports yet." columns={[
        { key: "created_at", label: "When", render: (r) => dateTime(r.created_at) }, { key: "dataset", label: "Dataset", value: (r) => words(r.dataset) },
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
          <Card title="What the records can support">
            <DataTable rows={r.forecasting.flatMap((s) => ([["the next day", s.next_day_ready, s.next_day], ["seven days", s.seven_day_ready, s.seven_day]] as const).map(([name, ready, checks]) => ({ s, name, ready, checks })))}
              rowKey={(x) => x.s.source + x.name} caption="Forecasting readiness" columns={[
                { key: "use", label: "Use", value: (x) => `Forecast ${x.name} from ${x.s.label.toLowerCase()}` },
                { key: "ready", label: "Ready", value: (x) => (x.ready ? 1 : 0), render: (x) => <Badge tone={x.ready ? "good" : "warn"}>{x.ready ? "Yes" : "Not yet"}</Badge> },
                { key: "found", label: "Found", value: (x) => `${x.s.dates} dates${x.s.dates ? `, ${x.s.first_date} to ${x.s.last_date}` : ""}` },
                { key: "missing", label: "Missing", value: (x) => x.checks.filter((c) => !c.met).map((c) => `${c.criterion.toLowerCase()}: ${c.actual}, ${c.required} needed`).join("; ") || "–" },
              ]} />
          </Card>
          <Card title="Scheduling calibration" actions={<Badge tone={r.calibration.ready ? "good" : "info"}>{r.calibration.ready ? "Ready" : "Not yet"}</Badge>}>
            <p style={{ marginTop: 0 }}>{r.calibration.summary}</p>
            <DataTable rows={r.calibration.needs} rowKey={(n) => n.name} caption="Needed for calibration" columns={[
              { key: "name", label: "Needed" }, { key: "status", label: "Status", value: (n) => words(n.status) }, { key: "found", label: "Found" }, { key: "needed", label: "Needed amount" }, { key: "how", label: "How to get it" },
            ]} />
            {r.calibration.durations.some((d) => d.usable) && (
              <DataTable rows={r.calibration.durations.filter((d) => d.usable)} rowKey={(d) => d.dish} caption="Measured preparation minutes, next to the menu's" columns={[
                { key: "dish", label: "Dish" }, { key: "recorded_minutes", label: "Menu", align: "right" }, { key: "median_minutes", label: "Median", align: "right" },
                { key: "p10_minutes", label: "Fastest 10%", align: "right" }, { key: "p90_minutes", label: "Slowest 10%", align: "right" }, { key: "timed_orders", label: "Timed orders", align: "right" },
              ]} />
            )}
          </Card>
          <Card title="Problems in the records">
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
          <Card title="What is recorded">
            <DataTable rows={r.fields} rowKey={(f) => f.field} caption="Recorded fields" columns={[
              { key: "field", label: "Field" }, { key: "status", label: "Status", value: (f) => words(f.status) }, { key: "records", label: "Records", align: "right" },
              { key: "expected", label: "Expected", align: "right" }, { key: "needed_for", label: "Needed for", value: (f) => f.needed_for.join(", ") }, { key: "note", label: "Meaning and limits" },
            ]} />
          </Card>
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
      <Card title="Change password">
        <form className="form" onSubmit={(e) => { e.preventDefault(); setDone(null); void change.go(e.currentTarget); }}>
          <Field label="Current password"><input name="current" type="password" autoComplete="current-password" required maxLength={256} /></Field>
          <Field label="New password" hint="At least 12 characters."><input name="new" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
          <Field label="Repeat new password"><input name="again" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
          <Button variant="primary" type="submit" busy={change.busy}>Change password</Button>
        </form>
        {change.error && <Notice tone="bad">{change.error}</Notice>}
        {done && <Notice tone="good">{done}</Notice>}
      </Card>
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
        { key: "user_id", label: "User number", align: "right" }, { key: "username", label: "Username" }, { key: "role", label: "Role", value: (p) => words(p.role) },
        { key: "actions", label: "", value: () => "", render: (p) => p.role === "owner" ? null : (
          <ConfirmButton label="Remove access…" title={`Remove ${p.username}'s access?`} body={`${p.username} will no longer be able to open this restaurant. You can give access again later.`} confirm="Remove access" busy={revoke.busy} onConfirm={() => void revoke.go(p.user_id)} />
        ) },
      ]} />}</Async>
      {revoke.error && <Notice tone="bad">{revoke.error}</Notice>}
      <Invitations />
      <h3 style={{ marginTop: 16 }}>Give access to an existing account</h3>
      <p className="muted">If the person already has an account, enter the user number shown under their Account & Access.</p>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void grant.go(e.currentTarget); }}>
        <Field label="User number"><input name="user" type="number" min={1} required /></Field>
        <Field label="Role"><select name="role" defaultValue="service_staff"><option value="service_staff">Service staff</option><option value="kitchen_staff">Kitchen staff</option><option value="manager">Manager</option></select></Field>
        <Button variant="primary" type="submit" busy={grant.busy}>Give access</Button>
      </form>
      {grant.error && <Notice tone="bad">{grant.error}</Notice>}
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
        <Field label="Role"><select name="role" defaultValue="service_staff"><option value="service_staff">Service staff</option><option value="kitchen_staff">Kitchen staff</option><option value="manager">Manager</option></select></Field>
        <Button variant="primary" type="submit" busy={send.busy}>Create invitation</Button>
      </form>
      {send.error && <Notice tone="bad">{send.error}</Notice>}
      {made && <InvitationLink invitation={made} />}
      <Async res={list}>{(rows) => rows.length === 0 ? null : (
        <DataTable rows={rows} rowKey={(i) => i.id} caption="Invitations" columns={[
          { key: "username", label: "Username" }, { key: "role", label: "Role", value: (i) => words(i.role) },
          { key: "state", label: "State", value: state, render: (i) => <Badge tone={state(i) === "open" ? "info" : state(i) === "accepted" ? "good" : "neutral"}>{words(state(i))}</Badge> },
          { key: "expires_at", label: "Valid until", render: (i) => dateTime(i.expires_at) },
          { key: "actions", label: "", value: () => "", render: (i) => state(i) !== "open" || i.role === "owner" ? null : <Button variant="ghost" busy={revoke.busy} onClick={() => void revoke.go(i.id)}>Withdraw</Button> },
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
        <List items={["After approval, add the menu, stations, stock, recipes and staff under Data & Documents → Restaurant Data."]} />
      </Card>}
    </Page>
  );
}
