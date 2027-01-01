import { useState, type FormEvent } from "react";
import { api, type S } from "../api/client";
import type { KitchenStation, MenuItem, Monitor, Order, OrderLine, PlannedShift, Recipe, Records, StaffMember, StockItem, StockMovement, Supplier, TableRow } from "../api/types";
import { DataTable } from "../components/table";
import { Advanced, Async, Badge, Button, Card, Empty, Field, Grid, Kind, Notice, Page, Related, Stat, Tabs, type Tone } from "../components/ui";
import { dateTime, isToday, plural, minutes, paise, pct, qty, since, time, words } from "../lib/format";
import { routeParam, useAction, useNow, useResource } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { copyText } from "../lib/share";
import { isManager, useSession } from "../session";
import { BLOCK } from "./overview";

export default function Operations({ route }: { route: string }) {
  if (route === "orders") return <Orders />;
  if (route === "kitchen") return <Kitchen />;
  if (route === "inventory") return <Inventory />;
  if (route === "menu") return <Menu />;
  return <Staff />;
}

const STATUS_TONE: Record<string, Tone> = { pending: "info", preparing: "warn", completed: "good", cancelled: "neutral" };
const status = (s: string) => <Badge tone={STATUS_TONE[s] ?? "neutral"}>{words(s)}</Badge>;

const CANCEL_REASONS = ["customer_request", "out_of_stock", "kitchen_delay", "entry_mistake", "other"] as const;

/** How often the pages used during service read the records again. */
const SERVICE_MS = 20_000;

function Orders() {
  const { role } = useSession();
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const menu = useResource("menu", () => api<MenuItem[]>("/menu"));
  const [lines, setLines] = useState<Record<number, number>>({});
  const [done, setDone] = useState<string | null>(null);
  const [filter, setFilter] = useState<"open" | "all">("open");
  const [find, setFind] = useState("");
  const now = useNow(SERVICE_MS, orders.reload);
  const finished = (orders.data ?? []).filter((o) => o.status === "completed" && o.changed_at && now - new Date(o.changed_at).getTime() < 30 * 60_000).sort((a, b) => b.changed_at!.localeCompare(a.changed_at!));
  const canCreate = role !== "kitchen_staff";
  const place = useAction(async () => {
    const items = Object.entries(lines).filter(([, n]) => n > 0).map(([id, n]) => ({ menu_id: Number(id), quantity: n }));
    const made = await api<{ order_id: number; total_paise: number }>("/orders", { method: "POST", body: { items } });
    setLines({});
    setDone(`Order ${made.order_id} placed, total ${paise(made.total_paise)}.`);
    orders.reload();
  });
  const count = Object.values(lines).reduce((a, b) => a + b, 0);
  const total = (menu.data ?? []).reduce((sum, m) => sum + (lines[m.id] ?? 0) * m.price_paise, 0);
  const shown = (orders.data ?? []).filter((o) => filter === "all" || o.status === "pending" || o.status === "preparing");
  return (
    <Page title="Orders" intro={canCreate ? "Take a new order and follow the open ones. Completed means the kitchen has finished the order; whether it was served is not recorded." : "Every order and its status. Completed means the kitchen has finished the order."}>
      {canCreate && (
        <Async res={menu} label="Loading the menu">
          {(items) => items.length === 0 ? <Card title="New order"><Empty>The menu has no dishes yet. Add them under Restaurant Data.</Empty></Card> : (
            <form className="till" onSubmit={(e) => { e.preventDefault(); setDone(null); void place.go(); }}>
              <Card title="New order" actions={items.length > 10 && <input type="search" className="search" aria-label="Find a dish" placeholder="Find a dish" value={find} onChange={(e) => setFind(e.target.value)} />}>
                <div className="dishes">
                  {items.filter((m) => m.name.toLowerCase().includes(find.trim().toLowerCase())).map((m) => (
                    <div className={`dish lit hue-${(m.station_id ?? m.id) % 6}${lines[m.id] ? " chosen" : ""}`} key={m.id}>
                      <button type="button" className="dish-add" aria-label={`Add ${m.name}`} disabled={(lines[m.id] ?? 0) >= 100} onClick={() => setLines((now) => ({ ...now, [m.id]: (now[m.id] ?? 0) + 1 }))}>
                        <strong>{m.name}</strong><span>{paise(m.price_paise)} · {minutes(m.prep_minutes)}</span>
                      </button>
                      <div className="stepper">
                        <Button type="button" aria-label={`One fewer ${m.name}`} disabled={!lines[m.id]} onClick={() => setLines((now) => ({ ...now, [m.id]: Math.max(0, (now[m.id] ?? 0) - 1) }))}>−</Button>
                        <output key={lines[m.id] ?? 0} aria-live="polite" aria-label={`${m.name} quantity`}>{lines[m.id] ?? 0}</output>
                        <Button type="button" aria-label={`One more ${m.name}`} disabled={(lines[m.id] ?? 0) >= 100} onClick={() => setLines((now) => ({ ...now, [m.id]: (now[m.id] ?? 0) + 1 }))}>+</Button>
                      </div>
                    </div>
                  ))}
                </div>
              </Card>
              <Card className="bill" title="This order" actions={count > 0 && <Button type="button" variant="ghost" onClick={() => setLines({})}>Clear</Button>}>
                {count === 0 ? <p className="muted bill-empty">Tap a dish to add it.</p> : (
                  <ul className="bill-lines">{items.filter((m) => lines[m.id]).map((m) => <li key={m.id}><span><strong>{lines[m.id]} ×</strong> {m.name}</span><span>{paise(lines[m.id] * m.price_paise)}</span></li>)}</ul>
                )}
                {place.error && <Notice tone="bad">{place.error}</Notice>}
                {done && <Notice tone="good">{done}</Notice>}
                <div className="bill-total"><span>Total</span><strong>{paise(total)}</strong></div>
                <Button variant="primary" type="submit" busy={place.busy} disabled={!count}>{count ? `Place order · ${plural(count, "item")}` : "Choose dishes to start"}</Button>
              </Card>
            </form>
          )}
        </Async>
      )}
      {canCreate && finished.length > 0 && (
        <Card title={`Just finished by the kitchen (${finished.length})`}>
          <ul className="finished" aria-label="Orders finished in the last 30 minutes">{finished.slice(0, 8).map((o) => <li key={o.id}><strong>Order {o.id}</strong><span>{dishes(o)}</span><span className="muted">{since(o.changed_at, now)}{now - new Date(o.changed_at!).getTime() < 60_000 ? "" : " ago"}</span></li>)}</ul>
          <p className="muted" style={{ margin: "10px 0 0" }}>From the last 30 minutes. Whether an order was served is not recorded.</p>
        </Card>
      )}
      <Card title={filter === "open" ? "Open orders" : "All orders"} actions={<div className="row"><Tabs label="Which orders" value={filter} onChange={setFilter} tabs={[{ id: "open", label: "Open" }, { id: "all", label: "All" }]} /><Button variant="ghost" onClick={orders.reload}>Refresh</Button></div>}>
        <Async res={orders} label="Loading orders">
          {() => <DataTable rows={shown} rowKey={(o) => o.id} caption="Orders" empty={filter === "open" ? "No open orders. New ones appear here as soon as they are placed." : "No orders yet."} search={(o) => `${o.id} ${o.status} ${dishes(o)}`}
            columns={[
              { key: "id", label: "Order", render: (o) => `#${o.id}` },
              { key: "created_at", label: "Placed", render: (o) => (o.status === "pending" || o.status === "preparing") ? `${since(o.created_at, now)}${now - new Date(o.created_at).getTime() < 60_000 ? "" : " ago"}` : dateTime(o.created_at) },
              { key: "status", label: "Status", render: (o) => status(o.status) },
              { key: "items", label: "Dishes", value: (o) => dishes(o), render: (o) => dishes(o) },
              { key: "total_paise", label: "Total", align: "right", render: (o) => paise(o.total_paise) },
              { key: "actions", label: "Actions", value: () => "", render: (o) => <OrderActions order={o} changed={orders.reload} /> },
            ]} />}
        </Async>
      </Card>
    </Page>
  );
}

function OrderActions({ order, changed }: { order: Order; changed: () => void }) {
  const { role } = useSession();
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState<string>("customer_request");
  const move = useAction(async (next: string, why?: string) => {
    await api(`/orders/${order.id}/status`, { method: "PATCH", body: { status: next, reason: why } });
    changed();
  });
  const kitchen = role !== "service_staff";
  const cancel = role !== "kitchen_staff";
  if (order.status === "completed" || order.status === "cancelled") return <span className="muted">–</span>;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row">
        {kitchen && order.status === "pending" && <Button variant="primary" busy={move.busy} onClick={() => void move.go("preparing")}>Start</Button>}
        {kitchen && order.status === "preparing" && <Button variant="primary" busy={move.busy} onClick={() => void move.go("completed")}>Complete</Button>}
        {cancel && !cancelling && <Button variant="danger" onClick={() => setCancelling(true)}>Cancel…</Button>}
      </div>
      {cancelling && (
        <div className="row">
          <select aria-label={`Reason to cancel order ${order.id}`} value={reason} onChange={(e) => setReason(e.target.value)} style={{ width: "auto" }}>
            {CANCEL_REASONS.map((r) => <option key={r} value={r}>{words(r)}</option>)}
          </select>
          <Button variant="danger" busy={move.busy} onClick={() => void move.go("cancelled", reason)}>Confirm cancel</Button>
          <Button variant="ghost" onClick={() => setCancelling(false)}>Keep</Button>
        </div>
      )}
      {move.error && <Notice tone="bad">{move.error}</Notice>}
    </div>
  );
}

/** How urgent a ticket looks. The limits are shown on the page; they are a reading aid, not a rule of the restaurant. */
const age = (placed: string, now: number) => { const m = (now - new Date(placed).getTime()) / 60_000; return m < 15 ? "short" : m <= 30 ? "long" : "late"; };

function Kitchen() {
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const stations = useResource("stations", () => api<S["Station"][]>("/analytics/operations/kitchen"));
  const blocks = useResource("blocks", () => api<S["Block"][]>("/analytics/operations/bottlenecks"));
  const refresh = () => { orders.reload(); stations.reload(); blocks.reload(); };
  const recipes = useResource("recipes", () => api<Records<Recipe>>("/operations/recipes"));
  const [station, setStation] = useKept<number | null>("kitchen.station", null);
  const now = useNow(SERVICE_MS, refresh);
  const placeOf = new Map((recipes.data?.records ?? []).map((r) => [r.menu_id, r.station_id]));
  const here = (i: OrderLine) => station === null || placeOf.get(i.menu_id) === station;
  return (
    <Page title="Kitchen" intro="Open tickets, oldest first. Starting one takes its ingredients and a place at its station. Updates by itself every 20 seconds." actions={<Button onClick={refresh}>Refresh</Button>}>
      <div>
        <Async res={orders} label="Loading tickets">
          {(all) => {
            const every = all.filter((o) => o.status === "pending" || o.status === "preparing").sort((a, b) => a.created_at.localeCompare(b.created_at));
            const open = every.filter((o) => (o.items ?? []).some(here));
            const blocked = new Map((blocks.data ?? []).map((b) => [b.order_id, b]));
            // The oldest waiting order that nothing holds back. Only a hint: the kitchen decides. One left open since an earlier day is not it.
            const next = blocks.data ? open.find((o) => o.status === "pending" && !blocked.has(o.id) && now - new Date(o.created_at).getTime() < 86_400_000)?.id : undefined;
            const column = (title: string, list: Order[], none: string) => (
              <section aria-label={title}><h2 style={{ marginBottom: 10 }}>{title} ({list.length})</h2>{list.length === 0 ? <Empty>{none}</Empty> : <div className="tickets">{list.map(ticket)}</div>}</section>
            );
            const ticket = (o: Order) => (
                  <article key={o.id} className={`ticket lit wait-${age(o.created_at, now)}` + (o.status === "preparing" ? " preparing" : blocked.has(o.id) ? " blocked" : "")} aria-label={`Order ${o.id}`}>
                    <div className="ticket-head"><strong>Order {o.id}{o.id === next && <>{" "}<span className="next-up">Start next</span></>}</strong><span className="wait" title={`Placed ${dateTime(o.created_at)}`}>{since(o.created_at, now)}</span></div>
                    <div className="ticket-meta"><span>Placed {isToday(o.created_at, now) ? time(o.created_at) : dateTime(o.created_at)}</span><span>{plural((o.items ?? []).reduce((n, i) => n + i.quantity, 0), "item")}</span></div>
                    <ul className="ticket-lines" aria-label={`Dishes in order ${o.id}`}>
                      {(o.items ?? []).map((i) => <li key={i.menu_id} className={here(i) ? undefined : "elsewhere"}><strong>{i.quantity} ×</strong> {dishName(i)}</li>)}
                    </ul>
                    {blocked.has(o.id) && <Notice tone="warn" title="Cannot start yet:">{BLOCK[blocked.get(o.id)!.reason](blocked.get(o.id)!.resource)}.</Notice>}
                    <OrderActions order={o} changed={refresh} />
                  </article>
            );
            const portions = new Map<string, number>();
            for (const o of open) for (const i of (o.items ?? []).filter(here)) portions.set(dishName(i), (portions.get(dishName(i)) ?? 0) + i.quantity);
            const pick = (stations.data?.length ?? 0) > 1 && placeOf.size > 0 && (
              <div className="chips station-pick" role="group" aria-label="Show one station">
                {[{ id: null as number | null, name: "All stations" }, ...stations.data!].map((s) => <button type="button" key={s.id ?? 0} className="chip" aria-pressed={station === s.id} onClick={() => setStation(s.id)}>{s.name} <strong>{s.id === null ? every.length : every.filter((o) => (o.items ?? []).some((i) => placeOf.get(i.menu_id) === s.id)).length}</strong></button>)}
              </div>
            );
            return open.length === 0 ? <div className="stack">{every.length > 0 && pick}<Empty>{every.length ? "No open ticket for this station." : "No open tickets. New orders appear here on their own."}</Empty></div> : (
              <>
              {pick}
              <p className="key-row muted"><span className="swatch wait-short" />Waiting under 15 min<span className="swatch wait-long" />15 to 30 min<span className="swatch wait-late" />Over 30 min</p>
              <div className="board">
                {column("Waiting to start", open.filter((o) => o.status === "pending"), "Nothing is waiting.")}
                {column("Being prepared", open.filter((o) => o.status === "preparing"), "Nothing is being prepared.")}
              </div>
              <section className="all-day" aria-label={station === null ? "Portions in all open tickets" : "Portions for this station"}><strong>To cook in total</strong><ul>{[...portions].sort((a, b) => b[1] - a[1]).map(([name, n]) => <li key={name}><strong>{n}</strong> {name}</li>)}</ul></section>
              </>
            );
          }}
        </Async>
      </div>
      <>
        <Card title="Stations">
          <Async res={stations}>
            {(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Station use" empty="No stations configured." columns={[
              { key: "name", label: "Station" },
              { key: "occupied", label: "In use", align: "right", render: (r) => `${r.occupied} of ${r.capacity}` },
              { key: "utilization_percent", label: "Use", align: "right", value: (r) => Number(r.utilization_percent), render: (r) => <Badge tone={r.remaining === 0 ? "bad" : Number(r.utilization_percent) >= 75 ? "warn" : "good"}>{pct(r.utilization_percent)}</Badge> },
            ]} />}
          </Async>
        </Card>
      </>
    </Page>
  );
}

/** Stock as a share of the reorder level: under 1 is time to reorder. Without a level, anything in stock is enough. */
const fill = (s: StockItem) => (Number(s.reorder_level) ? Number(s.quantity) / Number(s.reorder_level) : Number(s.quantity) > 0 ? 9 : 0);

const WASTE = ["spoiled", "expired", "damaged", "preparation_error", "other"] as const;

function Inventory() {
  const { role } = useSession();
  const stock = useResource("stock", () => api<StockItem[]>("/inventory"));
  const short = useResource("short", () => api<S["Shortage"][]>("/analytics/operations/shortages"));
  const lead = isManager(role);
  const moves = useResource(lead ? "moves" : null, () => api<Records<StockMovement> | StockMovement[]>("/operations/movements"));
  const suppliers = useResource(lead ? "suppliers" : null, () => api<Records<Supplier>>("/operations/suppliers"));
  const [kind, setKind] = useState<"delivery" | "waste">("delivery");
  const [entry, setEntry] = useState({ ingredient: "", quantity: "" });
  const [recording, setRecording] = useState(routeParam("record") !== "");
  const [copied, setCopied] = useState<string | null>(null);
  /** Opens the delivery form with the ingredient and the amount to order filled in; the person corrects what really arrived. */
  const receive = (r: S["Shortage"]) => {
    setKind("delivery"); setRecording(true); setSaved(null);
    setEntry({ ingredient: String(stock.data?.find((s) => s.ingredient === r.ingredient)?.id ?? ""), quantity: String(Number(r.order_quantity ?? r.reorder_quantity)) });
    setTimeout(() => { const box = document.getElementById("record"); box?.scrollIntoView?.({ block: "start" }); box?.querySelector<HTMLInputElement>("input[name=quantity]")?.focus({ preventScroll: true }); }, 60);
  };
  const from = (name: string) => { const id = stock.data?.find((s) => s.ingredient === name)?.id; return (suppliers.data?.records ?? []).filter((s) => s.ingredient_id === id).sort((a, b) => (a.lead_days ?? 99) - (b.lead_days ?? 99))[0]; };
  const copyList = async (rows: S["Shortage"][]) => {
    const groups = new Map<string, string[]>();
    for (const r of rows) { const who = from(r.ingredient)?.name ?? "No supplier recorded"; groups.set(who, [...(groups.get(who) ?? []), `- ${r.ingredient}: ${qty(r.order_quantity ?? r.reorder_quantity, r.unit)}`]); }
    const ok = await copyText([...groups].map(([who, lines]) => `${who}\n${lines.join("\n")}`).join("\n\n"));
    setCopied(ok ? "Shopping list copied. Paste it into a message to your supplier." : "The list could not be copied. Your browser does not allow it here.");
  };
  const [saved, setSaved] = useState<string | null>(null);
  const record = useAction(async (form: FormData) => {
    const get = (k: string) => String(form.get(k) ?? "").trim();
    const iso = (k: string) => (get(k) ? new Date(get(k)).toISOString() : undefined);
    const body: Record<string, unknown> = { ingredient_id: Number(get("ingredient")), kind, quantity: get("quantity"), occurred_at: iso("occurred"), reference: get("reference") || undefined };
    if (kind === "waste") body.reason = get("reason");
    else {
      body.ordered_at = iso("ordered");
      if (get("supplier")) body.supplier_id = Number(get("supplier"));
      if (get("cost")) body.cost_paise = Math.round(Number(get("cost")) * 100);
    }
    const made = await api<{ id: number; quantity: string }>("/operations/movements", { method: "POST", body });
    setSaved(`Recorded. Stock is now ${qty(made.quantity)}.`);
    stock.reload(); short.reload(); moves.reload();
    return true;
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setSaved(null);
    const form = e.currentTarget;
    void record.go(new FormData(form)).then((ok) => { if (ok) { form.reset(); setEntry({ ingredient: "", quantity: "" }); } });
  };
  const movementRows = (m: Records<StockMovement> | StockMovement[]) => (Array.isArray(m) ? m : m.records);
  return (
    <Page title="Inventory" intro="What is in stock, what to reorder, and every delivery and waste entry. Recording one changes the stock level straight away.">
      <Async res={short} label="Checking reorder levels">
        {(rows) => rows.length === 0 ? <Notice tone="good">Every ingredient is at or above its reorder level.</Notice> : (
          <Card title={`Below the reorder level (${rows.length})`} actions={lead && <Button onClick={() => void copyList(rows)}>Copy shopping list</Button>}>
            {copied && <Notice tone={copied.startsWith("Shopping") ? "good" : "warn"}>{copied}</Notice>}
            <DataTable rows={rows} rowKey={(r) => r.ingredient} caption="Ingredients below reorder level" columns={[
              { key: "ingredient", label: "Ingredient" },
              { key: "quantity", label: "In stock", align: "right", value: (r) => Number(r.quantity), render: (r) => qty(r.quantity, r.unit) },
              { key: "reorder_level", label: "Reorder level", align: "right", value: (r) => Number(r.reorder_level), render: (r) => qty(r.reorder_level, r.unit) },
              { key: "order_quantity", label: "Order now", align: "right", value: (r) => Number(r.order_quantity ?? r.reorder_quantity), render: (r) => <strong>{qty(r.order_quantity ?? r.reorder_quantity, r.unit)}</strong> },
              ...(lead ? [{ key: "supplier", label: "From", value: (r: S["Shortage"]) => { const s = from(r.ingredient); return s ? `${s.name}${s.lead_days === null ? "" : `, ${plural(s.lead_days, "day")}`}` : "Not recorded"; } },
                { key: "actions", label: "Actions", value: () => "", render: (r: S["Shortage"]) => <Button onClick={() => receive(r)} aria-label={`Record a delivery of ${r.ingredient}`}>It arrived</Button> }] : []),
            ]} />
            <p className="muted" style={{ marginBottom: 0 }}>“Order now” covers the open orders and brings the ingredient back to its reorder level.</p>
          </Card>
        )}
      </Async>
      {!!stock.data?.length && (
        <Card title="Stock at a glance" actions={<p className="key-row muted"><span className="swatch stock-low" />Reorder<span className="swatch stock-near" />Close to the level<span className="swatch stock-fine" />Enough</p>}>
          <ul className="stock-map">{[...stock.data].sort((a, b) => fill(a) - fill(b)).map((s) => (
            <li key={s.id} className={`lit stock-${fill(s) < 1 ? "low" : fill(s) < 1.5 ? "near" : "fine"}`}>
              <strong>{s.ingredient}</strong><span className="stock-figure">{qty(s.quantity, s.unit)}</span><span className="stock-note">{fill(s) < 1 ? "Reorder" : fill(s) < 1.5 ? "Close to the level" : "Enough"} · level {qty(s.reorder_level, s.unit)}</span>
            </li>
          ))}</ul>
        </Card>
      )}
      <div className="card"><Advanced title="The same stock as a table" open={!stock.data?.length || undefined}>
        <Async res={stock} label="Loading stock">
          {(rows) => <DataTable pageSize={12} rows={rows} rowKey={(r) => r.id} caption="Stock levels" search={(r) => r.ingredient} empty="No ingredients recorded." columns={[
            { key: "ingredient", label: "Ingredient" },
            { key: "quantity", label: "In stock", align: "right", value: (r) => Number(r.quantity), render: (r) => qty(r.quantity, r.unit) },
            { key: "reorder_level", label: "Reorder level", align: "right", value: (r) => Number(r.reorder_level), render: (r) => qty(r.reorder_level, r.unit) },
            { key: "state", label: "State", value: (r) => Number(r.quantity) - Number(r.reorder_level), render: (r) => Number(r.quantity) < Number(r.reorder_level) ? <Badge tone="bad">Reorder</Badge> : <Badge tone="good">Enough</Badge> },
          ]} />}
        </Async>
      </Advanced></div>
      {lead && (
        <div className="card" id="record"><Advanced title="Record a delivery or waste" open={recording || undefined}>
          <Tabs label="Movement type" value={kind} onChange={setKind} tabs={[{ id: "delivery", label: "Delivery" }, { id: "waste", label: "Waste" }]} />
          <form className="form" onSubmit={submit} style={{ marginTop: 12 }}>
            <Field label="Ingredient">
              <select name="ingredient" required value={entry.ingredient} onChange={(e) => setEntry({ ...entry, ingredient: e.target.value })}>
                <option value="" disabled>Choose</option>
                {(stock.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.ingredient} ({s.unit})</option>)}
              </select>
            </Field>
            <Field label="Quantity"><input name="quantity" type="number" min="0.000001" step="any" required inputMode="decimal" value={entry.quantity} onChange={(e) => setEntry({ ...entry, quantity: e.target.value })} /></Field>
            <Field label={kind === "delivery" ? "Received at" : "Thrown away at"} hint="Leave empty for now."><input name="occurred" type="datetime-local" /></Field>
            {kind === "waste" ? (
              <Field label="Reason"><select name="reason" required>{WASTE.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select></Field>
            ) : (
              <>
                <Field label="Ordered at" hint="Gives the real lead time."><input name="ordered" type="datetime-local" /></Field>
                <Field label="Supplier">
                  <select name="supplier" defaultValue=""><option value="">Not recorded</option>
                    {[...new Map((suppliers.data?.records ?? []).map((s) => [s.id, s.name])).entries()].map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                  </select>
                </Field>
                <Field label="Cost (₹)"><input name="cost" type="number" min="0" step="0.01" inputMode="decimal" /></Field>
              </>
            )}
            <Field label="Reference" hint="Delivery note or other reference. The same one cannot be recorded twice."><input name="reference" maxLength={100} /></Field>
            <Button variant="primary" type="submit" busy={record.busy}>Record {kind}</Button>
          </form>
          {record.error && <Notice tone="bad">{record.error}</Notice>}
          {saved && <Notice tone="good">{saved}</Notice>}
        </Advanced></div>
      )}
      {lead && (
        <Card title="Deliveries and waste">
          <Async res={moves} label="Loading movements">
            {(m) => <DataTable pageSize={8} rows={movementRows(m)} rowKey={(r) => r.id} caption="Deliveries and waste" search={(r) => `${r.ingredient} ${r.kind} ${r.reference ?? ""} ${r.supplier ?? ""}`} empty="No deliveries or waste recorded yet. Record each delivery above, and the stock level and real delivery times keep themselves up to date." columns={[
              { key: "occurred_at", label: "When", render: (r) => dateTime(r.occurred_at) },
              { key: "ingredient", label: "Ingredient" },
              { key: "kind", label: "Type", render: (r) => <Badge tone={r.kind === "waste" ? "warn" : "info"}>{words(r.kind)}</Badge> },
              { key: "quantity", label: "Quantity", align: "right", value: (r) => Number(r.quantity), render: (r) => qty(r.quantity, r.unit) },
              { key: "detail", label: "Detail", value: (r) => r.reason ?? r.supplier ?? "", render: (r) => r.kind === "waste" ? words(r.reason) : [r.supplier, r.cost_paise !== null ? paise(r.cost_paise) : null].filter(Boolean).join(" · ") || "–" },
              { key: "reference", label: "Reference", render: (r) => r.reference ?? "–" },
            ]} />}
          </Async>
        </Card>
      )}
      {lead && <Related links={[
        { to: "agents?goal=low_stock", label: "Plan what to reorder", why: "What to order first, and from whom" }, { to: "what-if?try=ingredient", label: "What if an ingredient runs out?", why: "Which orders would wait, and for how long" },
        { to: "assistant?ask=" + encodeURIComponent("What should we reorder?"), label: "Ask about stock", why: "In your own words" },
      ]} />}
    </Page>
  );
}

function Menu() {
  const [tab, setTab] = useState<"menu" | "recipes" | "stations" | "suppliers" | "tables">("menu");
  const menu = useResource("menu", () => api<MenuItem[]>("/menu"));
  const recipes = useResource(tab === "recipes" ? "recipes" : null, () => api<Records<Recipe>>("/operations/recipes"));
  const stations = useResource(tab === "stations" || tab === "recipes" ? "stations" : null, () => api<Records<KitchenStation>>("/operations/stations"));
  const suppliers = useResource(tab === "suppliers" ? "suppliers" : null, () => api<Records<Supplier>>("/operations/suppliers"));
  const stock = useResource(tab === "suppliers" ? "stock" : null, () => api<StockItem[]>("/inventory"));
  const tables = useResource(tab === "tables" ? "tables" : null, () => api<Records<TableRow>>("/operations/tables"));
  const dish = (id: number) => menu.data?.find((m) => m.id === id)?.name ?? `Dish ${id}`;
  const station = (id: number | null) => (id === null ? "–" : stations.data?.records.find((s) => s.id === id)?.name ?? `Station ${id}`);
  const source = (r?: { source: string }) => r && <Kind kind={r.source === "synthetic" ? "synthetic" : "observed"} />;
  return (
    <Page title="Menu" intro={<>Dishes, what goes into them, where they are prepared and who supplies the ingredients. To change them, import an updated file under <a href="#/setup">Restaurant Data</a>.</>}>
      <Tabs label="Section" value={tab} onChange={setTab} tabs={[{ id: "menu", label: "Menu" }, { id: "recipes", label: "Recipes" }, { id: "stations", label: "Stations" }, { id: "suppliers", label: "Suppliers" }, { id: "tables", label: "Tables" }]} />
      {tab === "menu" && <Card><Async res={menu}>{(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Menu" search={(r) => r.name} empty="No dishes yet." columns={[
        { key: "name", label: "Dish" }, { key: "price_paise", label: "Price", align: "right", render: (r) => paise(r.price_paise) }, { key: "prep_minutes", label: "Preparation", align: "right", render: (r) => minutes(r.prep_minutes) },
      ]} />}</Async></Card>}
      {tab === "recipes" && <Card actions={source(recipes.data)}><Async res={recipes}>{(r) => <DataTable rows={r.records} rowKey={(x) => `${x.menu_id}-${x.ingredient_id}`} caption="Recipes" search={(x) => `${dish(x.menu_id)} ${x.ingredient}`} empty="No recipes recorded." columns={[
        { key: "dish", label: "Dish", value: (x) => dish(x.menu_id) }, { key: "ingredient", label: "Ingredient" }, { key: "quantity", label: "Per portion", align: "right", value: (x) => Number(x.quantity), render: (x) => qty(x.quantity, x.unit) }, { key: "station", label: "Station", value: (x) => station(x.station_id) },
      ]} />}</Async></Card>}
      {tab === "stations" && <Card actions={source(stations.data)}><Async res={stations}>{(r) => <DataTable rows={r.records} rowKey={(x) => x.id} caption="Stations" empty="No stations." columns={[
        { key: "name", label: "Station" }, { key: "capacity", label: "Capacity", align: "right" }, { key: "occupied", label: "In use", align: "right" },
      ]} />}</Async></Card>}
      {tab === "suppliers" && <Card actions={source(suppliers.data)}><Async res={suppliers}>{(r) => <DataTable rows={r.records} rowKey={(x, i) => `${x.id}-${i}`} caption="Suppliers" search={(x) => x.name} empty="No suppliers." columns={[
        { key: "name", label: "Supplier" }, { key: "ingredient", label: "Ingredient", value: (x) => stock.data?.find((s) => s.id === x.ingredient_id)?.ingredient ?? (x.ingredient_id ? `Ingredient ${x.ingredient_id}` : "–") }, { key: "lead_days", label: "Lead time", align: "right", render: (x) => (x.lead_days === null ? "–" : `${x.lead_days} days`) },
      ]} />}</Async></Card>}
      {tab === "tables" && <Card actions={source(tables.data)}><Async res={tables}>{(r) => <DataTable rows={r.records} rowKey={(x) => x.id} caption="Tables" empty="No tables." columns={[
        { key: "id", label: "Table", render: (x) => `Table ${x.id}` }, { key: "seats", label: "Seats", align: "right" },
      ]} />}</Async></Card>}
    </Page>
  );
}

function Staff() {
  const { role: mine } = useSession();
  const monitor = useResource(isManager(mine) ? "monitor" : null, () => api<Monitor>("/monitor"));
  const staff = useResource("staff", () => api<StaffMember[]>("/staff"));
  const mark = useAction(async (person: StaffMember) => {
    await api(`/staff/${person.id}`, { method: "PATCH", body: { available: !person.available } });
    staff.reload(); monitor.reload();
  });
  const shifts = useResource("shifts", () => api<Records<PlannedShift>>("/operations/shifts"));
  const now = useNow();
  const name = (id: number) => staff.data?.find((s) => s.id === id)?.name ?? `Staff ${id}`;
  const role = (id: number) => words(staff.data?.find((s) => s.id === id)?.role);
  const table = (rows: PlannedShift[], caption: string, empty: string) => (
    <DataTable rows={rows} rowKey={(x, i) => `${x.staff_id}-${i}`} caption={caption} empty={empty} pageSize={8} columns={[
      { key: "who", label: "Who", value: (x) => name(x.staff_id) }, { key: "role", label: "Role", value: (x) => role(x.staff_id) },
      { key: "starts_at", label: "From", render: (x) => dateTime(x.starts_at) }, { key: "ends_at", label: "To", render: (x) => dateTime(x.ends_at) },
    ]} />
  );
  return (
    <Page title="Team" intro={<>Who can work now, and the planned shifts. To let someone use this app, open <a href="#/account">Account & Access</a>.</>}>
      <Async res={staff} label="Loading the team">{(all) => (
        <>
          <div className="kpis" role="group" aria-label="Available now by role">
            {[...new Set(all.map((s) => s.role))].map((r) => {
              const here = all.filter((s) => s.role === r && s.available).length, least = monitor.data?.config?.staffing[r];
              return <Stat key={r} label={words(r)} value={`${here} of ${all.filter((s) => s.role === r).length}`} hint={least === undefined ? "marked available" : here < least ? `${least - here} short of your minimum of ${least}` : `meets your minimum of ${least}`} tone={least === undefined ? (here ? "neutral" : "warn") : here < least ? "bad" : "good"} />;
            })}
          </div>
          <Grid min={340}>
            <Card title="Team members" actions={shifts.data?.source === "synthetic" && <Kind kind="synthetic" />}>
              {mark.error && <Notice tone="bad">{mark.error}</Notice>}
              <DataTable rows={[...all].sort((a, b) => b.available - a.available)} rowKey={(r) => r.id} pageSize={8} caption="Team members" search={(r) => `${r.name} ${r.role}`} empty="No team is recorded. Add it under Restaurant Data." columns={[
                { key: "name", label: "Name" }, { key: "role", label: "Role", render: (r) => words(r.role) }, { key: "available", label: "Now", render: (r) => <Badge tone={r.available ? "good" : "neutral"}>{r.available ? "Available" : "Not available"}</Badge> },
                { key: "actions", label: "Change", value: () => "", render: (r) => <Button variant="ghost" disabled={mark.busy} aria-label={`Mark ${r.name} as ${r.available ? "not available" : "available"}`} onClick={() => void mark.go(r)}>{r.available ? "Mark away" : "Mark available"}</Button> },
              ]} />
              <p className="muted" style={{ marginBottom: 0 }}>Change this when someone arrives, leaves or calls in sick. Alerts, plans and simulations use it straight away.</p>
            </Card>
            <Card title="Today's and coming shifts">
              <Async res={shifts}>{(r) => {
                const next = r.records.filter((s) => new Date(s.ends_at).getTime() > now).sort((a, b) => a.starts_at.localeCompare(b.starts_at));
                const past = r.records.filter((s) => !next.includes(s)).sort((a, b) => b.starts_at.localeCompare(a.starts_at));
                return (
                  <>
                    {table(next, "Coming shifts", "No shift is recorded from now on.")}
                    {past.length > 0 && <Advanced title={`Past shifts (${past.length})`}>{table(past, "Past shifts", "")}</Advanced>}
                  </>
                );
              }}</Async>
            </Card>
          </Grid>
        </>
      )}</Async>
      <Related links={[{ to: "agents?goal=staff", label: "Plan for a staff shortage", why: "Who is available, whether it is enough, and what to do" }, { to: "what-if?try=staff", label: "Try one fewer person", why: "What it would mean for orders and waiting" }]} />
    </Page>
  );
}

function dishName(line: OrderLine) {
  return line.name ?? `Dish ${line.menu_id}`;
}
function dishes(order: Order) {
  return (order.items ?? []).map((i) => `${i.quantity} × ${dishName(i)}`).join(", ");
}
