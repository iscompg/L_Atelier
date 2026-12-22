import { useEffect, useState, type FormEvent } from "react";
import { api, message } from "../api/client";
import { DataTable } from "../components/table";
import { Async, Badge, Button, Card, ConfirmButton, Field, Grid, Notice, Page, Pairs, Stat, Tabs, type Tone } from "../components/ui";
import { dateTime, words } from "../lib/format";
import { useAction, useResource, type Resource } from "../lib/hooks";

/* Platform administration: restaurants and their owners, restaurant requests and the administration log. No operational records. */

interface PlatformRestaurant { id: number; name: string; location: string | null; cuisine: string | null; owners: string[]; members: number; open_invitations: number }
interface Invitation { invitation_id: number; username: string; role: string; expires_at: string; token: string; activation_path: string }
interface RestaurantRequest {
  id: number; name: string; location: string; cuisine: string; operating_hours: string; status: "pending" | "approved" | "rejected";
  created_at: string; decided_at: string | null; note: string | null; restaurant_id: number | null; user_id: number; username: string;
}
interface PlatformAudit { id: number; action: string; restaurant_id: number | null; detail: Record<string, unknown>; recorded_at: string; actor: string | null; subject: string | null }

const STATUS: Record<string, Tone> = { pending: "info", approved: "good", rejected: "neutral" };

export default function Platform() {
  const [tab, setTab] = useState<"restaurants" | "requests" | "log">("restaurants");
  const restaurants = useResource("platform-restaurants", () => api<PlatformRestaurant[]>("/platform/restaurants"));
  const requests = useResource("platform-requests", () => api<RestaurantRequest[]>("/platform/requests"));
  const pending = requests.data?.filter((r) => r.status === "pending").length ?? 0;
  return (
    <Page title="Platform Administration" intro="Register restaurants, give each one its owner and decide on restaurant requests. Orders, stock, staff and other restaurant records stay with each restaurant; they are not shown here. Every action on this page is logged.">
      <Grid min={180}>
        <Stat label="Restaurants" value={restaurants.data?.length ?? "–"} />
        <Stat label="Requests waiting" value={pending} tone={pending ? "info" : "neutral"} />
      </Grid>
      <Tabs label="Section" value={tab} onChange={setTab} tabs={[{ id: "restaurants", label: "Restaurants" }, { id: "requests", label: `Requests (${pending})` }, { id: "log", label: "Administration log" }]} />
      {tab === "restaurants" && <Restaurants list={restaurants} />}
      {tab === "requests" && <Requests list={requests} decided={restaurants.reload} />}
      {tab === "log" && <Log />}
    </Page>
  );
}

/** The activation link for an invitation, shown once: only its digest is stored, so it cannot be shown again. */
export function InvitationLink({ invitation }: { invitation: Invitation }) {
  const link = window.location.origin + window.location.pathname + invitation.activation_path.replace(/^\//, "");
  const [copied, setCopied] = useState(false);
  return (
    <Notice tone="good" title={`Invitation for ${invitation.username} (${words(invitation.role)})`}>
      <p style={{ margin: "4px 0" }}>Send this link to {invitation.username} privately. It works once, until {dateTime(invitation.expires_at)}, and is not shown again.</p>
      <div className="row"><input readOnly value={link} aria-label="Activation link" style={{ flex: 1, minWidth: 0 }} onFocus={(e) => e.currentTarget.select()} />
        <Button onClick={() => void navigator.clipboard?.writeText(link).then(() => setCopied(true), () => setCopied(false))}>{copied ? "Copied" : "Copy link"}</Button></div>
    </Notice>
  );
}

function Restaurants({ list }: { list: Resource<PlatformRestaurant[]> }) {
  const [invitation, setInvitation] = useState<Invitation | null>(null);
  const [mode, setMode] = useState<"invite" | "existing">("invite");
  const create = useAction(async (form: HTMLFormElement) => {
    setInvitation(null);
    const f = new FormData(form);
    const text = (k: string) => String(f.get(k) ?? "").trim();
    const owner = mode === "invite" ? { username: text("owner") } : { user_id: Number(f.get("owner")) };
    const made = await api<{ restaurant_id: number; invitation?: Invitation }>("/platform/restaurants", { method: "POST", body: {
      name: text("name"), location: text("location"), cuisine: text("cuisine"), operating_hours: text("operating_hours"), owner } });
    if (made.invitation) setInvitation(made.invitation);
    form.reset();
    list.reload();
  });
  const reinvite = useAction(async (id: number, username: string) => {
    setInvitation(await api<Invitation>(`/platform/restaurants/${id}/owner-invitations`, { method: "POST", body: { username } }));
    list.reload();
  });
  return (
    <>
      {invitation && <InvitationLink invitation={invitation} />}
      <Card title="Registered restaurants">
        <Async res={list} label="Loading restaurants">{(rows) => (
          <DataTable rows={rows} rowKey={(r) => r.id} caption="Registered restaurants" empty="No restaurants registered yet." search={(r) => `${r.name} ${r.owners.join(" ")}`} columns={[
            { key: "id", label: "No.", align: "right" }, { key: "name", label: "Name" }, { key: "location", label: "Location", value: (r) => r.location ?? "–" },
            { key: "owners", label: "Owner", value: (r) => r.owners.join(", ") || "None yet" },
            { key: "members", label: "People", align: "right" }, { key: "open_invitations", label: "Open invitations", align: "right" },
            { key: "invite", label: "", value: () => "", render: (r) => r.owners.length ? null : <OwnerInviteButton busy={reinvite.busy} send={(u) => void reinvite.go(r.id, u)} /> },
          ]} />
        )}</Async>
        {reinvite.error && <Notice tone="bad">{reinvite.error}</Notice>}
      </Card>
      <Card title="Register a restaurant">
        <form className="form" onSubmit={(e) => { e.preventDefault(); void create.go(e.currentTarget); }}>
          <Field label="Name"><input name="name" required maxLength={200} /></Field>
          <Field label="Location"><input name="location" required maxLength={200} /></Field>
          <Field label="Cuisine"><input name="cuisine" required maxLength={200} /></Field>
          <Field label="Opening hours" hint="For example: 11:00–23:00"><input name="operating_hours" required maxLength={200} /></Field>
          <Field label="Owner">
            <select value={mode} onChange={(e) => setMode(e.target.value as "invite" | "existing")}>
              <option value="invite">Invite a new owner by username</option><option value="existing">An existing account, by user number</option>
            </select>
          </Field>
          {mode === "invite"
            ? <Field label="Owner's username" hint="They choose their own password when they open the invitation."><input key="u" name="owner" required maxLength={100} pattern="[a-zA-Z0-9_.@\-]+" /></Field>
            : <Field label="Owner's user number" hint="Shown to them under Account & Access."><input key="n" name="owner" type="number" min={1} required /></Field>}
          <Button variant="primary" type="submit" busy={create.busy}>Register restaurant</Button>
        </form>
        {create.error && <Notice tone="bad">{create.error}</Notice>}
      </Card>
    </>
  );
}

function OwnerInviteButton({ send, busy }: { send: (username: string) => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  if (!open) return <Button variant="ghost" onClick={() => setOpen(true)}>Invite owner…</Button>;
  return (
    <form className="row" onSubmit={(e) => { e.preventDefault(); if (name.trim()) send(name.trim()); }}>
      <input aria-label="Owner's username" value={name} maxLength={100} pattern="[a-zA-Z0-9_.@\-]+" onChange={(e) => setName(e.target.value)} />
      <Button type="submit" variant="primary" busy={busy}>Send</Button>
    </form>
  );
}

function Requests({ list, decided }: { list: Resource<RestaurantRequest[]>; decided: () => void }) {
  const [note, setNote] = useState<Record<number, string>>({});
  const decide = useAction(async (id: number, decision: "approve" | "reject") => {
    await api(`/platform/requests/${id}`, { method: "POST", body: { decision, note: note[id] ?? "" } });
    list.reload();
    decided();
  });
  return (
    <Card title="Restaurant requests">
      <p className="muted" style={{ marginTop: 0 }}>People with an account can ask for a restaurant. Approving creates it and makes the person who asked its owner.</p>
      <Async res={list} label="Loading requests">{(rows) => (
        <DataTable rows={rows} rowKey={(r) => r.id} caption="Restaurant requests" empty="No requests." columns={[
          { key: "created_at", label: "Asked", render: (r) => dateTime(r.created_at) }, { key: "username", label: "By" }, { key: "name", label: "Restaurant" },
          { key: "location", label: "Location" }, { key: "cuisine", label: "Cuisine" },
          { key: "status", label: "Status", render: (r) => <Badge tone={STATUS[r.status]}>{words(r.status)}</Badge> },
          { key: "decide", label: "", value: () => "", render: (r) => r.status !== "pending" ? (r.note || null) : (
            <div className="row">
              <input aria-label={`Note for request ${r.id}`} placeholder="Note (optional)" maxLength={500} value={note[r.id] ?? ""} onChange={(e) => setNote({ ...note, [r.id]: e.target.value })} />
              <ConfirmButton label="Approve…" title={`Approve ${r.name}?`} body={`This creates the restaurant ${r.name} and makes ${r.username} its owner.`} confirm="Approve" variant="primary" busy={decide.busy} onConfirm={() => void decide.go(r.id, "approve")} />
              <Button variant="danger" busy={decide.busy} onClick={() => void decide.go(r.id, "reject")}>Reject</Button>
            </div>
          ) },
        ]} />
      )}</Async>
      {decide.error && <Notice tone="bad">{decide.error}</Notice>}
    </Card>
  );
}

function Log() {
  const log = useResource("platform-audit", () => api<PlatformAudit[]>("/platform/audit"));
  return (
    <Card title="Administration log">
      <p className="muted" style={{ marginTop: 0 }}>Every administration action, including refused attempts. Entries cannot be changed or removed.</p>
      <Async res={log}>{(rows) => (
        <DataTable rows={rows} rowKey={(r) => r.id} caption="Administration log" empty="Nothing recorded yet." search={(r) => `${r.action} ${r.actor ?? ""}`} columns={[
          { key: "recorded_at", label: "When", render: (r) => dateTime(r.recorded_at) }, { key: "action", label: "Action", value: (r) => words(r.action) },
          { key: "actor", label: "By", value: (r) => r.actor ?? "System" }, { key: "restaurant_id", label: "Restaurant", render: (r) => r.restaurant_id ?? "–" },
          { key: "subject", label: "Account", value: (r) => r.subject ?? "–" },
          { key: "detail", label: "Detail", value: () => "", render: (r) => Object.keys(r.detail ?? {}).length ? <details><summary>Show</summary><pre>{JSON.stringify(r.detail, null, 2)}</pre></details> : "–" },
        ]} />
      )}</Async>
    </Card>
  );
}

/* Activation: whoever holds an invitation link sets a password (or confirms their existing one) and joins the restaurant. */

interface Inspected { restaurant: string; role: string; username: string; expires_at: string; existing_account: boolean }

export function Activate({ token, done }: { token: string; done: () => void }) {
  const [info, setInfo] = useState<Inspected | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [joined, setJoined] = useState<{ restaurant: string; role: string } | null>(null);
  useEffect(() => {
    let live = true;
    api<Inspected>("/auth/invitations/inspect", { method: "POST", body: { token } }).then((i) => live && setInfo(i), (e) => live && setError(message(e)));
    return () => { live = false; };
  }, [token]);
  const accept = useAction(async (form: HTMLFormElement) => {
    const f = new FormData(form);
    const password = String(f.get("password") ?? "");
    if (!info!.existing_account && password !== f.get("confirm")) throw new Error("The two passwords differ.");
    const r = await api<{ username: string; restaurant: string; role: string }>("/auth/invitations/accept", { method: "POST", body: { token, password } });
    await api("/auth/browser-login", { method: "POST", body: { username: r.username, password } });
    setJoined(r);
  });
  return (
    <form className="card" aria-labelledby="auth-title" onSubmit={(e: FormEvent<HTMLFormElement>) => { e.preventDefault(); void accept.go(e.currentTarget); }}>
      <h1 id="auth-title">Activate your account</h1>
      {!info && !error && <p className="muted">Checking the invitation…</p>}
      {error && <Notice tone="bad" title="This invitation cannot be used">{error} Ask whoever invited you for a new link.</Notice>}
      {joined && (
        <>
          <Notice tone="good">You now have access to {joined.restaurant} as {words(joined.role).toLowerCase()}.</Notice>
          <Button variant="primary" type="button" onClick={() => { window.location.hash = "/"; done(); }}>Open L'Atelier</Button>
        </>
      )}
      {info && !joined && (
        <>
          <Pairs rows={[["Restaurant", info.restaurant], ["Role", words(info.role)], ["Username", info.username], ["Link valid until", dateTime(info.expires_at)]]} />
          {info.existing_account
            ? <Field label="Your current password" hint="You already have an account. Enter its password to add this restaurant to it."><input name="password" type="password" autoComplete="current-password" required maxLength={256} autoFocus /></Field>
            : <>
                <Field label="Choose a password" hint="At least 12 characters."><input name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={256} autoFocus /></Field>
                <Field label="Repeat password"><input name="confirm" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></Field>
              </>}
          {accept.error && <Notice tone="bad">{accept.error}</Notice>}
          <Button variant="primary" type="submit" busy={accept.busy}>{info.existing_account ? "Join restaurant" : "Activate and sign in"}</Button>
        </>
      )}
      <Button variant="ghost" type="button" onClick={() => { window.location.hash = "/"; done(); }}>Back to sign in</Button>
    </form>
  );
}
