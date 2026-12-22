import { useState, type FormEvent } from "react";
import { api, type S } from "../api/client";
import type { Doc, MemoryOptions, MemoryRecord, SavedRun } from "../api/types";
import { DataTable } from "../components/table";
import { Async, ConfirmButton, Badge, Button, Card, Empty, Field, List, Notice, Page, Pairs, AnswerText } from "../components/ui";
import { dateTime, words } from "../lib/format";
import { readBase64, useAction, useResource } from "../lib/hooks";
import { isManager, useSession } from "../session";

export default function Knowledge({ route }: { route: string }) {
  return route === "memory" ? <Memory /> : <Documents />;
}

const MAX_FILE = 1024 * 1024;
const AUDIENCE: Record<string, string> = { team: "Whole team", management: "Managers and owner", owner: "Owner only", personal: "Only me" };

function Documents() {
  const { role } = useSession();
  const editor = isManager(role);
  const catalog = useResource("docs", () => api<{ ready: boolean; documents: Doc[] }>("/knowledge"));
  const [found, setFound] = useState<{ query: string; answer: S["Answer"] } | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const upload = useAction(async (form: HTMLFormElement) => {
    const data = new FormData(form);
    const file = data.get("file") as File | null;
    if (!file || !file.size) throw new Error("Choose a file.");
    if (file.size > MAX_FILE) throw new Error("Choose a file of 1 MiB or less.");
    const made = await api<{ chunks: number }>("/knowledge", { method: "POST", body: { name: file.name.slice(0, 100), audience: data.get("audience"), content: await readBase64(file) }, timeoutMs: 180_000 });
    form.reset();
    setDone(`${file.name} is indexed in ${made.chunks} passages.`);
    catalog.reload();
  });
  const search = useAction(async (query: string) => setFound({ query, answer: await api<S["Answer"]>("/knowledge/search", { query: { query }, timeoutMs: 90_000 }) }));
  const act = useAction(async (doc: Doc, what: "reindex" | "delete") => {
    await api(`/knowledge/${doc.id}${what === "reindex" ? "/reindex" : ""}`, { method: what === "reindex" ? "POST" : "DELETE", timeoutMs: 180_000 });
    setConfirm(null);
    setDone(what === "reindex" ? `${doc.name} was indexed again.` : `${doc.name} was deleted.`);
    catalog.reload();
  });
  const uploadError = upload.error ?? null;
  return (
    <Page title="Restaurant Documents" intro="SOPs, handover notes and other documents. Ask L'Atelier quotes passages from them with the document and section, and only shows each person the documents they may see.">
      <Async res={catalog}>
        {(c) => (
          <>
            {!c.ready && <Notice tone="warn" title="The document index is not installed">Searching and uploading need the PostgreSQL vector index. See the setup documentation.</Notice>}
            {editor && (
              <Card title="Add a document">
                <form className="form" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); setDone(null); void upload.go(e.currentTarget); }}>
                  <Field label="File" hint="PDF, Word or text, up to 1 MiB."><input name="file" type="file" accept=".pdf,.docx,.txt" required /></Field>
                  <Field label="Visible to">
                    <select name="audience" defaultValue="team">
                      {["team", "management", ...(role === "owner" ? ["owner"] : [])].map((a) => <option key={a} value={a}>{AUDIENCE[a]}</option>)}
                    </select>
                  </Field>
                  <Button variant="primary" type="submit" busy={upload.busy} disabled={!c.ready}>Upload and index</Button>
                </form>
                {uploadError && <Notice tone="bad">{uploadError}</Notice>}
              </Card>
            )}
            {done && <Notice tone="good">{done}</Notice>}
            <Card title="Search the documents">
              <form className="row" onSubmit={(e) => { e.preventDefault(); const q = String(new FormData(e.currentTarget).get("q") ?? "").trim(); if (q.length >= 2) void search.go(q); }}>
                <input name="q" aria-label="Search the documents" minLength={2} maxLength={500} placeholder="For example: closing checklist" style={{ maxWidth: 420 }} />
                <Button type="submit" busy={search.busy} disabled={!c.ready}>Search</Button>
              </form>
              {search.error && <Notice tone="bad">{search.error}</Notice>}
              {found && (
                <div className="stack" style={{ marginTop: 12 }}>
                  <strong>Passages for “{found.query}”</strong>
                  {found.answer.evidence.map((e, i) => (
                    <div key={i} className="card" style={{ padding: 12 }}>
                      {e.citation && <div className="row"><Badge tone="info">{e.citation.name}</Badge><span className="muted">section {e.citation.section}, passage {e.citation.chunk}</span></div>}
                      <p style={{ margin: "6px 0 0" }}>{e.citation ? e.detail.replace(/^\[[^\]]*\]\s*/, "") : e.detail}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
            <Card title="Documents">
              <DataTable rows={c.documents} rowKey={(d) => d.id} caption="Documents" search={(d) => d.name} empty="No documents yet." columns={[
                { key: "name", label: "Document" }, { key: "audience", label: "Visible to", render: (d) => AUDIENCE[d.audience] ?? d.audience },
                { key: "indexed_at", label: "Indexed", render: (d) => (d.indexed_at ? dateTime(d.indexed_at) : <Badge tone="warn">Not indexed</Badge>) },
                ...(editor ? [{ key: "actions", label: "Actions", value: () => "", render: (d: Doc) => (
                  <div className="row">
                    <Button busy={act.busy} disabled={!c.ready} onClick={() => void act.go(d, "reindex")}>Index again</Button>
                    {confirm === d.id ? <><Button variant="danger" busy={act.busy} onClick={() => void act.go(d, "delete")}>Confirm delete</Button><Button variant="ghost" onClick={() => setConfirm(null)}>Keep</Button></>
                      : <Button variant="danger" onClick={() => setConfirm(d.id)}>Delete…</Button>}
                  </div>
                ) }] : []),
              ]} />
              {act.error && <Notice tone="bad">{act.error}</Notice>}
            </Card>
          </>
        )}
      </Async>
    </Page>
  );
}

function Memory() {
  const { role } = useSession();
  const lead = isManager(role);
  const options = useResource("memopts", () => api<MemoryOptions>("/memory/options"));
  const records = useResource("memory", () => api<MemoryRecord[]>("/memory"));
  const runs = useResource(lead ? "runs" : null, () => api<SavedRun[]>("/memory/sessions"));
  const [editing, setEditing] = useState<MemoryRecord | "new" | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [matches, setMatches] = useState<MemoryRecord[] | null>(null);
  const [recovered, setRecovered] = useState<{ answer: { reply: string }; approved_context: { kind: string; text: string }[] } | null>(null);
  const act = useAction(async (row: MemoryRecord, what: "approve" | "delete" | "run") => {
    if (what === "run") await api("/memory/sessions", { method: "POST", body: { goal_id: row.id, revision: row.revision } });
    else await api(`/memory/${row.id}${what === "approve" ? "/approve" : ""}`, { method: what === "approve" ? "POST" : "DELETE", query: { revision: row.revision }, timeoutMs: 90_000 });
    setNotice({ approve: "Approved. Agents may now use it.", delete: "Deleted.", run: "A saved session was started for this goal." }[what]);
    records.reload(); runs.reload();
  });
  const search = useAction(async (query: string) => setMatches(await api<MemoryRecord[]>("/memory/search", { method: "POST", body: { query }, timeoutMs: 90_000 })));
  const recover = useAction(async (run: SavedRun) => setRecovered(await api("/ai/recover/" + run.id, { method: "POST", timeoutMs: 180_000 })));
  const goal = (id: string) => records.data?.find((r) => r.id === id)?.text ?? "Goal no longer available";
  return (
    <Page title="Saved Preferences" intro="Preferences, goals, decisions and feedback that Ask L'Atelier and Smart Planning may take into account. Each one is a fixed sentence, expires, and is used only once a manager approves it. Editing an approved memory sends it back for approval."
      actions={<Button variant="primary" onClick={() => { setEditing("new"); setNotice(null); }}>New preference</Button>}>
      {notice && <Notice tone="good">{notice}</Notice>}
      {editing && options.data && <MemoryForm key={editing === "new" ? "new" : editing.id} options={options.data} row={editing === "new" ? null : editing} done={(text) => { setEditing(null); setNotice(text); records.reload(); }} cancel={() => setEditing(null)} />}
      <Card title="Memories">
        <Async res={records}>{(rows) => (
          <DataTable rows={rows} rowKey={(r) => r.id} caption="Saved preferences" search={(r) => `${r.text} ${r.kind}`} empty="No preferences saved." columns={[
            { key: "text", label: "Memory" }, { key: "kind", label: "Type", render: (r) => words(r.kind) }, { key: "audience", label: "Visible to", render: (r) => AUDIENCE[r.audience] ?? r.audience },
            { key: "state", label: "State", value: (r) => (r.expired ? 2 : r.approved_at ? 0 : 1), render: (r) => r.expired ? <Badge tone="neutral">Expired</Badge> : r.approved_at ? <Badge tone="good">Approved</Badge> : <Badge tone="warn">Awaiting approval</Badge> },
            { key: "expires_at", label: "Expires", render: (r) => dateTime(r.expires_at) },
            { key: "actions", label: "Actions", value: () => "", render: (r) => (
              <div className="row">
                <Button onClick={() => { setEditing(r); setNotice(null); }}>Edit</Button>
                {lead && !r.approved_at && !r.expired && <Button busy={act.busy} onClick={() => void act.go(r, "approve")}>Approve</Button>}
                {lead && r.kind === "goal" && r.approved_at && !r.expired && <Button busy={act.busy} onClick={() => void act.go(r, "run")}>Start session</Button>}
                <ConfirmButton label="Delete" title={`Delete preference ${r.id}?`} body="The preference is removed for everyone in this restaurant. This cannot be undone." confirm="Delete preference" busy={act.busy} onConfirm={() => void act.go(r, "delete")} />
              </div>
            ) },
          ]} />
        )}</Async>
        {act.error && <Notice tone="bad">{act.error}</Notice>}
        <details><summary>Who added and approved each preference</summary>
          <DataTable rows={records.data ?? []} rowKey={(r) => r.id} caption="Memory provenance" pageSize={10} columns={[
            { key: "text", label: "Memory" }, { key: "author", label: "Author (user)" }, { key: "editor", label: "Last edited by" }, { key: "approved_by", label: "Approved by", render: (r) => r.approved_by ?? "–" },
            { key: "created_at", label: "Created", render: (r) => dateTime(r.created_at) }, { key: "updated_at", label: "Updated", render: (r) => dateTime(r.updated_at) }, { key: "revision", label: "Revision", align: "right" },
          ]} />
        </details>
      </Card>
      <Card title="Find related approved preferences">
        <form className="row" onSubmit={(e) => { e.preventDefault(); const q = String(new FormData(e.currentTarget).get("q") ?? "").trim(); if (q.length >= 2) void search.go(q); }}>
          <input name="q" aria-label="Find preference" minLength={2} maxLength={500} style={{ maxWidth: 420 }} placeholder="For example: handover" />
          <Button type="submit" busy={search.busy}>Find</Button>
        </form>
        {search.error && <Notice tone="bad">{search.error}</Notice>}
        {matches && (matches.length ? <List items={matches.map((m) => `${m.text} (${words(m.kind)})`)} /> : <Empty>No approved preference matches.</Empty>)}
      </Card>
      {lead && (
        <Card title="Saved goal sessions">
          <Async res={runs}>{(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Saved sessions" empty="No saved sessions. Start one from an approved goal." columns={[
            { key: "goal", label: "Goal", value: (r) => goal(r.goal_id) }, { key: "status", label: "Status", render: (r) => words(r.status) }, { key: "updated_at", label: "Updated", render: (r) => dateTime(r.updated_at) },
            { key: "actions", label: "", value: () => "", render: (r) => <Button busy={recover.busy} onClick={() => void recover.go(r)}>Resume with current data</Button> },
          ]} />}</Async>
          {recover.error && <Notice tone="bad">{recover.error}</Notice>}
          {recovered && <Notice tone="info" title="Resumed session"><AnswerText text={recovered.answer.reply} style={{ margin: 0 }} />{recovered.approved_context.length > 0 && <List items={recovered.approved_context.map((m) => `Approved ${m.kind}: ${m.text}`)} />}</Notice>}
        </Card>
      )}
    </Page>
  );
}

function MemoryForm({ options, row, done, cancel }: { options: MemoryOptions; row: MemoryRecord | null; done: (text: string) => void; cancel: () => void }) {
  const { role } = useSession();
  const kinds = Object.keys(options.options);
  const topics = Object.keys(options.topics);
  const [draft, setDraft] = useState({ kind: row?.kind ?? kinds[0], topic: row?.topic ?? topics[0], secondary: row?.secondary ?? "", choice: row?.choice ?? "", audience: row?.audience ?? "personal", days: 30 });
  const choices = options.options[draft.kind] ?? {};
  const choice = draft.choice in choices ? draft.choice : Object.keys(choices)[0];
  const subject = options.topics[draft.topic] + (draft.kind === "goal" && draft.secondary ? " and " + options.topics[draft.secondary] : "");
  const audiences = ["personal", ...(isManager(role) ? ["management"] : []), ...(role === "owner" ? ["owner"] : [])];
  const save = useAction(async () => {
    const body = { ...draft, choice, secondary: draft.kind === "goal" ? draft.secondary : "" };
    if (row) await api(`/memory/${row.id}`, { method: "PUT", body, query: { revision: row.revision } });
    else await api("/memory", { method: "POST", body });
    done(row ? "Saved. The edit waits for approval." : "Draft created. It waits for approval.");
  });
  return (
    <Card title={row ? "Edit preference" : "New preference"}>
      <form className="form" onSubmit={(e) => { e.preventDefault(); void save.go(); }}>
        <Field label="Type"><select value={draft.kind} onChange={(e) => setDraft({ ...draft, kind: e.target.value, choice: "" })}>{kinds.map((k) => <option key={k} value={k}>{words(k)}</option>)}</select></Field>
        <Field label="About"><select value={draft.topic} onChange={(e) => setDraft({ ...draft, topic: e.target.value })}>{topics.map((t) => <option key={t} value={t}>{words(options.topics[t])}</option>)}</select></Field>
        {draft.kind === "goal" && <Field label="Also about"><select value={draft.secondary} onChange={(e) => setDraft({ ...draft, secondary: e.target.value })}><option value="">Nothing else</option>{topics.filter((t) => t !== draft.topic).map((t) => <option key={t} value={t}>{words(options.topics[t])}</option>)}</select></Field>}
        <Field label="Memory" wide><select value={choice} onChange={(e) => setDraft({ ...draft, choice: e.target.value })}>{Object.entries(choices).map(([k, text]) => <option key={k} value={k}>{text.replace("{subject}", subject)}</option>)}</select></Field>
        <Field label="Visible to" hint={row ? "Visibility cannot change after creation." : undefined}><select value={draft.audience} disabled={!!row} onChange={(e) => setDraft({ ...draft, audience: e.target.value })}>{audiences.map((a) => <option key={a} value={a}>{AUDIENCE[a]}</option>)}</select></Field>
        <Field label="Valid for (days)"><input type="number" min={1} max={365} value={draft.days} onChange={(e) => setDraft({ ...draft, days: Number(e.target.value) })} /></Field>
        <div className="row"><Button variant="primary" type="submit" busy={save.busy}>{row ? "Save for approval" : "Create draft"}</Button><Button type="button" variant="ghost" onClick={cancel}>Cancel</Button></div>
      </form>
      {row && <Pairs rows={[["Revision", row.revision], ["Created", dateTime(row.created_at)], ["Expires", dateTime(row.expires_at)]]} />}
      {save.error && <Notice tone="bad">{save.error}</Notice>}
    </Card>
  );
}
