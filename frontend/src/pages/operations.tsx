import { useState, type FormEvent } from "react";
import { api, type S } from "../api/client";
import type { Monitor, KitchenStation, MenuItem, Order, OrderLine, PlannedShift, Recipe, Records, StaffMember, StockItem, StockMovement, Summary, Supplier, TableRow } from "../api/types";
import { Lines } from "../components/charts";
import { Icon } from "../components/icons";
import { DataTable } from "../components/table";
import { Async, Badge, Button, Card, Empty, Field, Grid, Kind, Notice, Page, Stat, Tabs, type Tone } from "../components/ui";
import { dateTime, day, inr, num, plural, minutes, paise, pct, qty, time, words } from "../lib/format";
import { useAction, useResource } from "../lib/hooks";
import { isManager, useSession } from "../session";

export default function Operations({ route }: { route: string }) {
  if (route === "orders") return <Orders />;
  if (route === "kitchen") return <Kitchen />;
  if (route === "inventory") return <Inventory />;
  if (route === "menu") return <Menu />;
  if (route === "staff") return <Staff />;
  return <Overview />;
}

const STATUS_TONE: Record<string, Tone> = { pending: "info", preparing: "warn", completed: "good", cancelled: "neutral" };
const status = (s: string) => <Badge tone={STATUS_TONE[s] ?? "neutral"}>{words(s)}</Badge>;

function Overview() {
  const health = useResource("health", () => api<S["Health"]>("/analytics/health"));
  const summary = useResource("summary", () => api<Summary>("/analytics/summary"));
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const stations = useResource("stations", () => api<S["Station"][]>("/analytics/operations/kitchen"));
  const shortages = useResource("shortages", () => api<S["Shortage"][]>("/analytics/operations/shortages"));
  const shifts = useResource("shifts", () => api<S["Shift"][]>("/analytics/operations/staff"));
  const demand = useResource("demand", () => api<S["Demand"][]>("/analytics/historical/demand", { query: { period: "week" } }));
  const monitor = useResource("monitor", () => api<Monitor>("/monitor"));
  const refresh = () => [health, summary, orders, stations, shortages, shifts, monitor].forEach((r) => r.reload());
  return (
    <Page title="Overview" intro="Today's service at a glance, from the restaurant's own records. Each panel says whether its figures are recorded, synthetic demo data or a recommendation."
      actions={<Button onClick={refresh}>Refresh</Button>}>
      <Async res={summary} label="Loading today's orders">
        {(s) => (
          <div className="kpis" aria-label="Service now">
            <Stat label="Pending orders" value={s.pending_orders} tone={s.pending_orders ? "info" : "neutral"} hint="Waiting to start" />
            <Stat label="Preparing" value={s.preparing_orders} tone={s.preparing_orders ? "warn" : "neutral"} hint="In the kitchen now" />
            <Stat label="Completed" value={s.completed_orders} tone="good" hint={`Revenue ${paise(s.completed_order_revenue_paise)}`} />
            <Stat label="Cancelled" value={s.cancelled_orders} />
            <Stat label="Staff available" value={s.available_staff} tone={s.available_staff ? "good" : "warn"} />
            <Stat label="Ingredients below reorder level" value={s.low_stock_items} tone={s.low_stock_items ? "bad" : "good"} />
          </div>
        )}
      </Async>
      <nav className="quick" aria-label="Frequent tasks">
        <a href="#/orders"><Icon name="orders" />Take an order</a>
        <a href="#/kitchen"><Icon name="kitchen" />Kitchen tickets</a>
        <a href="#/inventory"><Icon name="inventory" />Record a delivery</a>
        <a href="#/assistant"><Icon name="assistant" />Ask L'Atelier</a>
        <a href="#/scheduling"><Icon name="scheduling" />Compare schedules</a>
      </nav>
      <div className="split">
        <Card title="Recorded weekly demand" actions={<Kind kind="observed" />}>
          <Async res={demand} label="Loading the sales history">
            {(rows) => {
              const last = [...rows].sort((a, b) => a.period_start.localeCompare(b.period_start)).slice(-16);
              return last.length < 2 ? <Empty>Not enough sales history for a trend. Import sales under Restaurant Data.</Empty> : (
                <>
                  <Lines label="Units sold per week in the imported sales history" yLabel="units per week" series={[{ name: "Units sold", tone: "a", points: last.map((r) => ({ x: r.period_start, y: r.units })) }]} />
                  <p className="muted" style={{ margin: "6px 0 0", fontSize: ".84rem" }}>The last {last.length} recorded weeks, {day(last[0].period_start)} to {day(last.at(-1)!.period_start)}. Forecasts are under <a href="#/forecasting">Expected Sales</a>.</p>
                </>
              );
            }}
          </Async>
          <Async res={health} label="Loading sales totals">
            {(h) => (
              <div className="mini-stats">
                <Stat label="Revenue, whole history" value={inr(h.historical_balaji.revenue_inr)} />
                <Stat label="Transactions" value={num(h.historical_balaji.transactions, 0)} />
                <Stat label="Units sold" value={num(h.historical_balaji.units, 0)} />
              </div>
            )}
          </Async>
        </Card>
        <Card title="Kitchen now" actions={<Kind kind="synthetic" />}>
          <Async res={health} label="Loading kitchen figures">
            {(h) => (
              <div className="mini-stats">
                <Stat label="Free station slots" value={h.synthetic_operations.remaining_station_slots} />
                <Stat label="Full stations" value={h.synthetic_operations.full_stations} tone={h.synthetic_operations.full_stations ? "warn" : "good"} />
                <Stat label="Blocked orders" value={h.synthetic_operations.blocked_pending_orders} tone={h.synthetic_operations.blocked_pending_orders ? "bad" : "good"} />
              </div>
            )}
          </Async>
          <Async res={stations} label="Loading stations">
            {(rows) => rows.length === 0 ? <Empty>No kitchen stations are set up.</Empty> : (
              <div style={{ marginTop: 12 }}>
                {rows.map((st) => {
                  const used = Number(st.utilization_percent);
                  return (
                    <div className="station" key={st.id}>
                      <span>{st.name}</span><span className="muted">{st.occupied} of {st.capacity} in use</span>
                      <div className={`meter tone-${used >= 100 ? "bad" : used >= 70 ? "warn" : "good"}`} role="img" aria-label={`${st.name}: ${pct(used)} in use`}><span style={{ width: `${Math.min(100, used)}%` }} /></div>
                    </div>
                  );
                })}
              </div>
            )}
          </Async>
          <p className="muted" style={{ fontSize: ".82rem", marginBottom: 0 }}>Stations, staff and stock in the demonstration restaurant are synthetic, not recorded service.</p>
        </Card>
      </div>
      <Grid min={300}>
        <Card title={<><Icon name="alert" />Low stock</>} actions={<a href="#/inventory">Inventory</a>}>
          <Async res={shortages} label="Loading stock">
            {(rows) => rows.length === 0 ? <Empty>Every ingredient is at or above its reorder level.</Empty> : (
              <ul className="feed">
                {rows.slice(0, 6).map((r) => (
                  <li key={r.ingredient}><Badge tone="bad">Low</Badge><span><strong>{r.ingredient}</strong> <span className="muted">{qty(r.quantity, r.unit)} left, reorder at {qty(r.reorder_level, r.unit)}</span></span><span className="when">order {qty(r.reorder_quantity, r.unit)}</span></li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
        <Card title={<><Icon name="staff" />Staffing</>} actions={<a href="#/staff">Staff</a>}>
          <Async res={shifts} label="Loading shifts">
            {(rows) => rows.length === 0 ? <Empty>No shifts are recorded.</Empty> : (
              <ul className="feed">
                {rows.slice(0, 6).map((r, i) => (
                  <li key={i}><Badge tone={r.available_snapshot >= r.staff_count ? "good" : r.available_snapshot ? "warn" : "bad"}>{r.available_snapshot}/{r.staff_count}</Badge>
                    <span><strong>{words(r.role)}</strong> <span className="muted">available of planned</span></span><span className="when">{r.starts_at ? `${time(r.starts_at)}–${time(r.ends_at)}` : "No shift time"}</span></li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
        <Card title={<><Icon name="clock" />Recent orders</>} actions={<a href="#/orders">Orders</a>}>
          <Async res={orders} label="Loading orders">
            {(rows) => rows.length === 0 ? <Empty>No orders yet.</Empty> : (
              <ul className="feed">
                {rows.slice(0, 6).map((o) => (
                  <li key={o.id}>{status(o.status)}<span><strong>#{o.id}</strong> <span className="muted">{dishes(o) || "No dishes"}</span></span><span className="when">{time(o.created_at)}</span></li>
                ))}
              </ul>
            )}
          </Async>
        </Card>
        <Card title={<><Icon name="spark" />Waiting for your review</>} actions={<Kind kind="recommendation" />}>
          <Async res={monitor} label="Loading proposals">
            {(m) => {
              const open = m.proposals.filter((p) => p.effective_status === "pending");
              const alerts = m.alerts.filter((a) => !a.resolved_at);
              return open.length === 0 && alerts.length === 0 ? <Empty>No open alerts and no proposals waiting. Proposals come from monitoring, scheduling and the agents; none is applied without a person.</Empty> : (
                <ul className="feed">
                  {alerts.slice(0, 3).map((a) => <li key={"a" + a.id}><Badge tone={a.severity === "high" ? "bad" : "warn"}>Alert</Badge><span><strong>{words(a.kind)}</strong> <span className="muted">{a.resource}</span></span><span className="when">{time(a.last_seen)}</span></li>)}
                  {open.slice(0, 3).map((p) => <li key={"p" + p.id}><Badge tone="info">Proposal</Badge><span><strong>#{p.id}</strong> <span className="muted">{words(p.action)}</span></span><span className="when"><a href="#/operations">Review</a></span></li>)}
                </ul>
              );
            }}
          </Async>
        </Card>
      </Grid>
    </Page>
  );
}

const CANCEL_REASONS = ["customer_request", "out_of_stock", "kitchen_delay", "entry_mistake", "other"] as const;

function Orders() {
  const { role } = useSession();
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const menu = useResource("menu", () => api<MenuItem[]>("/menu"));
  const [lines, setLines] = useState<Record<number, number>>({});
  const [done, setDone] = useState<string | null>(null);
  const [filter, setFilter] = useState<"open" | "all">("open");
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
    <Page title="Orders" intro="Take orders and move them through the kitchen. The server checks every change, so an order only moves forward.">
      {canCreate && (
        <Card title="New order">
          <Async res={menu} label="Loading the menu">
            {(items) => items.length === 0 ? <Empty>The menu has no dishes yet. Add them under Restaurant Data.</Empty> : (
              <form className="stack" onSubmit={(e) => { e.preventDefault(); setDone(null); void place.go(); }}>
                <div className="tickets">
                  {items.map((m) => (
                    <div className="ticket" key={m.id} style={{ borderTopColor: lines[m.id] ? "var(--accent)" : undefined }}>
                      <strong>{m.name}</strong>
                      <span className="muted">{paise(m.price_paise)} · {minutes(m.prep_minutes)}</span>
                      <div className="stepper">
                        <Button type="button" aria-label={`One fewer ${m.name}`} disabled={!lines[m.id]} onClick={() => setLines({ ...lines, [m.id]: Math.max(0, (lines[m.id] ?? 0) - 1) })}>−</Button>
                        <output aria-live="polite" aria-label={`${m.name} quantity`}>{lines[m.id] ?? 0}</output>
                        <Button type="button" aria-label={`One more ${m.name}`} disabled={(lines[m.id] ?? 0) >= 100} onClick={() => setLines({ ...lines, [m.id]: (lines[m.id] ?? 0) + 1 })}>+</Button>
                      </div>
                    </div>
                  ))}
                </div>
                {place.error && <Notice tone="bad">{place.error}</Notice>}
                {done && <Notice tone="good">{done}</Notice>}
                <div className="row">
                  <Button variant="primary" type="submit" busy={place.busy} disabled={!count}>Place order{count ? ` · ${count} items · ${paise(total)}` : ""}</Button>
                  {count > 0 && <Button type="button" variant="ghost" onClick={() => setLines({})}>Clear</Button>}
                </div>
                <p className="muted" style={{ margin: 0 }}>This total is a preview. The server prices the order from the menu.</p>
              </form>
            )}
          </Async>
        </Card>
      )}
      <Card title="Orders" actions={<div className="row"><Tabs label="Which orders" value={filter} onChange={setFilter} tabs={[{ id: "open", label: "Open" }, { id: "all", label: "All" }]} /><Button variant="ghost" onClick={orders.reload}>Refresh</Button></div>}>
        <Async res={orders} label="Loading orders">
          {() => <DataTable rows={shown} rowKey={(o) => o.id} caption="Orders" empty={filter === "open" ? "No open orders." : "No orders yet."} search={(o) => `${o.id} ${o.status} ${dishes(o)}`}
            columns={[
              { key: "id", label: "Order", render: (o) => `#${o.id}` },
              { key: "created_at", label: "Placed", render: (o) => dateTime(o.created_at) },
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
        {kitchen && order.status === "pending" && <Button busy={move.busy} onClick={() => void move.go("preparing")}>Start</Button>}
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

function Kitchen() {
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const stations = useResource("stations", () => api<S["Station"][]>("/analytics/operations/kitchen"));
  const blocks = useResource("blocks", () => api<S["Block"][]>("/analytics/operations/bottlenecks"));
  const refresh = () => { orders.reload(); stations.reload(); blocks.reload(); };
  return (
    <Page title="Kitchen" intro="Open tickets in the order they arrived. Starting a ticket reserves its station and ingredients; the server refuses it when either is short." actions={<Button onClick={refresh}>Refresh</Button>}>
      <Card title="Tickets">
        <Async res={orders} label="Loading tickets">
          {(all) => {
            const open = all.filter((o) => o.status === "pending" || o.status === "preparing").sort((a, b) => a.created_at.localeCompare(b.created_at));
            const blocked = new Map((blocks.data ?? []).map((b) => [b.order_id, b]));
            return open.length === 0 ? <Empty>No open tickets.</Empty> : (
              <div className="tickets">
                {open.map((o) => (
                  <article key={o.id} className={"ticket" + (o.status === "preparing" ? " preparing" : "")} aria-label={`Order ${o.id}`}>
                    <div className="ticket-head"><strong>Order #{o.id}</strong>{status(o.status)}</div>
                    <div className="ticket-meta"><span>Placed {time(o.created_at)}</span><span>{plural((o.items ?? []).reduce((n, i) => n + i.quantity, 0), "item")}</span></div>
                    <ul className="ticket-lines" aria-label={`Dishes in order ${o.id}`}>
                      {(o.items ?? []).map((i) => <li key={i.menu_id}><strong>{i.quantity} ×</strong> {dishName(i)}</li>)}
                    </ul>
                    {blocked.has(o.id) && <Notice tone="warn">Blocked: {words(blocked.get(o.id)!.reason)} ({blocked.get(o.id)!.resource})</Notice>}
                    <OrderActions order={o} changed={refresh} />
                  </article>
                ))}
              </div>
            );
          }}
        </Async>
      </Card>
      <Grid min={320}>
        <Card title="Stations">
          <Async res={stations}>
            {(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Station use" empty="No stations configured." columns={[
              { key: "name", label: "Station" },
              { key: "occupied", label: "In use", align: "right", render: (r) => `${r.occupied} of ${r.capacity}` },
              { key: "utilization_percent", label: "Use", align: "right", value: (r) => Number(r.utilization_percent), render: (r) => <Badge tone={r.remaining === 0 ? "bad" : Number(r.utilization_percent) >= 75 ? "warn" : "good"}>{pct(r.utilization_percent)}</Badge> },
            ]} />}
          </Async>
        </Card>
        <Card title="Blocked orders">
          <Async res={blocks}>
            {(rows) => <DataTable rows={rows} rowKey={(r, i) => `${r.order_id}-${i}`} caption="Pending orders that cannot start" empty="Nothing is blocking pending orders." columns={[
              { key: "order_id", label: "Order", render: (r) => `#${r.order_id}` },
              { key: "reason", label: "Reason", render: (r) => words(r.reason) },
              { key: "resource", label: "Resource" },
            ]} />}
          </Async>
        </Card>
      </Grid>
    </Page>
  );
}

const WASTE = ["spoiled", "expired", "damaged", "preparation_error", "other"] as const;

function Inventory() {
  const { role } = useSession();
  const stock = useResource("stock", () => api<StockItem[]>("/inventory"));
  const short = useResource("short", () => api<S["Shortage"][]>("/analytics/operations/shortages"));
  const lead = isManager(role);
  const moves = useResource(lead ? "moves" : null, () => api<Records<StockMovement> | StockMovement[]>("/operations/movements"));
  const suppliers = useResource(lead ? "suppliers" : null, () => api<Records<Supplier>>("/operations/suppliers"));
  const [kind, setKind] = useState<"delivery" | "waste">("delivery");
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
    void record.go(new FormData(form)).then((ok) => ok && form.reset());
  };
  const movementRows = (m: Records<StockMovement> | StockMovement[]) => (Array.isArray(m) ? m : m.records);
  return (
    <Page title="Inventory" intro="Stock levels, items to reorder and every delivery and waste entry. Recording a movement changes the stock level in the same step.">
      <Async res={short} label="Checking reorder levels">
        {(rows) => rows.length === 0 ? <Notice tone="good">Every ingredient is above its reorder level.</Notice> : (
          <Card title={`Reorder now · ${rows.length}`}>
            <DataTable rows={rows} rowKey={(r) => r.ingredient} caption="Ingredients below reorder level" columns={[
              { key: "ingredient", label: "Ingredient" },
              { key: "quantity", label: "In stock", align: "right", value: (r) => Number(r.quantity), render: (r) => qty(r.quantity, r.unit) },
              { key: "reorder_level", label: "Reorder level", align: "right", value: (r) => Number(r.reorder_level), render: (r) => qty(r.reorder_level, r.unit) },
              { key: "reorder_quantity", label: "Suggested order", align: "right", value: (r) => Number(r.reorder_quantity), render: (r) => qty(r.reorder_quantity, r.unit) },
            ]} />
          </Card>
        )}
      </Async>
      <Card title="Stock">
        <Async res={stock} label="Loading stock">
          {(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Stock levels" search={(r) => r.ingredient} empty="No ingredients recorded." columns={[
            { key: "ingredient", label: "Ingredient" },
            { key: "quantity", label: "In stock", align: "right", value: (r) => Number(r.quantity), render: (r) => qty(r.quantity, r.unit) },
            { key: "reorder_level", label: "Reorder level", align: "right", value: (r) => Number(r.reorder_level), render: (r) => qty(r.reorder_level, r.unit) },
            { key: "state", label: "State", value: (r) => Number(r.quantity) - Number(r.reorder_level), render: (r) => Number(r.quantity) <= Number(r.reorder_level) ? <Badge tone="bad">Reorder</Badge> : <Badge tone="good">OK</Badge> },
          ]} />}
        </Async>
      </Card>
      {lead && (
        <Card title="Record a delivery or waste">
          <Tabs label="Movement type" value={kind} onChange={setKind} tabs={[{ id: "delivery", label: "Delivery" }, { id: "waste", label: "Waste" }]} />
          <form className="form" onSubmit={submit} style={{ marginTop: 12 }}>
            <Field label="Ingredient">
              <select name="ingredient" required defaultValue="">
                <option value="" disabled>Choose</option>
                {(stock.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.ingredient} ({s.unit})</option>)}
              </select>
            </Field>
            <Field label="Quantity"><input name="quantity" type="number" min="0.000001" step="any" required inputMode="decimal" /></Field>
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
        </Card>
      )}
      {lead && (
        <Card title="Recent movements">
          <Async res={moves} label="Loading movements">
            {(m) => <DataTable rows={movementRows(m)} rowKey={(r) => r.id} caption="Deliveries and waste" search={(r) => `${r.ingredient} ${r.kind} ${r.reference ?? ""} ${r.supplier ?? ""}`} empty="No deliveries or waste recorded yet." columns={[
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
    <Page title="Menu" intro="Dishes, what goes into them, where they are prepared and who supplies the ingredients. Change these under Restaurant Data by importing an updated file.">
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
  const staff = useResource("staff", () => api<StaffMember[]>("/staff"));
  const cover = useResource("cover", () => api<S["Shift"][]>("/analytics/operations/staff"));
  const shifts = useResource("shifts", () => api<Records<PlannedShift>>("/operations/shifts"));
  const name = (id: number) => staff.data?.find((s) => s.id === id)?.name ?? `Staff ${id}`;
  return (
    <Page title="Team" intro="The roster, who is available now and the planned shifts. To give someone access to this app, use Settings → Account & Access.">
      <Card title="Cover by role and shift" actions={<Kind kind="synthetic" />}>
        <Async res={cover}>{(rows) => <DataTable rows={rows} rowKey={(r, i) => `${r.role}-${i}`} caption="Cover by shift" empty="No shifts planned." columns={[
          { key: "role", label: "Role", render: (r) => words(r.role) }, { key: "starts_at", label: "From", render: (r) => dateTime(r.starts_at) }, { key: "ends_at", label: "To", render: (r) => dateTime(r.ends_at) },
          { key: "staff_count", label: "Planned", align: "right" }, { key: "available_snapshot", label: "Available now", align: "right" },
        ]} />}</Async>
      </Card>
      <Grid min={340}>
        <Card title="Roster">
          <Async res={staff}>{(rows) => <DataTable rows={rows} rowKey={(r) => r.id} caption="Roster" search={(r) => `${r.name} ${r.role}`} empty="No staff recorded." columns={[
            { key: "name", label: "Name" }, { key: "role", label: "Role", render: (r) => words(r.role) }, { key: "available", label: "Available", render: (r) => <Badge tone={r.available ? "good" : "neutral"}>{r.available ? "Yes" : "No"}</Badge> },
          ]} />}</Async>
        </Card>
        <Card title="Planned shifts" actions={shifts.data && <Kind kind={shifts.data.source === "synthetic" ? "synthetic" : "observed"} />}>
          <Async res={shifts}>{(r) => <DataTable rows={r.records} rowKey={(x, i) => `${x.staff_id}-${i}`} caption="Planned shifts" search={(x) => name(x.staff_id)} empty="No shifts planned." columns={[
            { key: "who", label: "Who", value: (x) => name(x.staff_id) }, { key: "starts_at", label: "From", render: (x) => dateTime(x.starts_at) }, { key: "ends_at", label: "To", render: (x) => dateTime(x.ends_at) },
          ]} />}</Async>
        </Card>
      </Grid>
    </Page>
  );
}

function dishName(line: OrderLine) {
  return line.name ?? `Dish ${line.menu_id}`;
}
function dishes(order: Order) {
  return (order.items ?? []).map((i) => `${i.quantity} × ${dishName(i)}`).join(", ");
}
