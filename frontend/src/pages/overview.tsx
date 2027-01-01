import { useState, type ReactNode } from "react";
import { api, type S } from "../api/client";
import type { Monitor, Order, PlannedShift, Records, StaffMember } from "../api/types";
import { Lines } from "../components/charts";
import { Arc, Columns, Count, Dial } from "../components/gauge";
import { Icon } from "../components/icons";
import { Async, Badge, Button, Card, Empty, Kind, Loading, Notice, Page, Related, Stat } from "../components/ui";
import { day, inr, num, paise, plural, qty, since, time, words, isToday } from "../lib/format";
import { useNow, useResource, type Resource } from "../lib/hooks";
import { useKept } from "../lib/memo";
import { useSession } from "../session";

interface Item { key: string; tone: "bad" | "warn" | "info"; text: ReactNode; to: string; action: string }
export const BLOCK: Record<S["Block"]["reason"], (resource: string) => string> = {
  insufficient_stock: (r) => `not enough ${r}`, station_full: (r) => `${r} is full`, missing_recipe_or_station: (r) => `no recipe or station is recorded for ${r}`,
};
const some = (names: string[]) => (names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", "));

/** What needs a person now, worked out from the records on this page. It never guesses: each line names the record behind it. */
function attention(now: number, orders: Order[], blocks: S["Block"][], short: S["Shortage"][], monitor?: Monitor): Item[] {
  const open = orders.filter((o) => o.status === "pending" || o.status === "preparing"), out: Item[] = [];
  const stale = open.filter((o) => now - new Date(o.created_at).getTime() > 86_400_000);
  const blocked = [...new Map(blocks.map((b) => [b.order_id, b])).values()];
  if (blocked.length) out.push({ key: "blocked", tone: "bad", to: "kitchen", action: "Open Kitchen", text: <><strong>{plural(blocked.length, "order")} cannot start.</strong> {blocked.slice(0, 3).map((b) => `Order ${b.order_id}: ${BLOCK[b.reason](b.resource)}`).join(". ")}.</> });
  const waiting = open.filter((o) => o.status === "pending" && !stale.includes(o)).sort((a, b) => a.created_at.localeCompare(b.created_at));
  if (waiting.length) out.push({ key: "waiting", tone: "warn", to: "kitchen", action: "Open Kitchen", text: <><strong>{plural(waiting.length, "order")} waiting to start.</strong> The oldest, order {waiting[0].id}, was placed {since(waiting[0].created_at, now)} ago.</> });
  if (stale.length) out.push({ key: "stale", tone: "warn", to: "orders", action: "Open Orders", text: <><strong>{plural(stale.length, "order")} still open from an earlier day.</strong> Complete or cancel {stale.length === 1 ? "it" : "them"} so today's figures are right.</> });
  if (short.length) out.push({ key: "stock", tone: "bad", to: "inventory", action: "Open Inventory", text: <><strong>{plural(short.length, "ingredient")} below the reorder level:</strong> {some(short.map((s) => `${s.ingredient} (${qty(s.quantity, s.unit)} left)`))}.</> });
  const alerts = monitor?.alerts.filter((a) => !a.resolved_at) ?? [], staff = alerts.filter((a) => a.kind === "staffing");
  if (staff.length) out.push({ key: "staff", tone: "warn", to: "staff", action: "Open Team", text: <><strong>Below your minimum team:</strong> {some(staff.map((a) => `${words(a.resource).toLowerCase()} (${String(a.evidence.available ?? "?")} of ${String(a.evidence.minimum ?? "?")})`))}.</> });
  const proposals = monitor?.proposals.filter((p) => p.effective_status === "pending").length ?? 0;
  if (proposals) out.push({ key: "review", tone: "info", to: "operations", action: "Review", text: <><strong>{plural(proposals, "suggestion")} waiting for your decision.</strong> Nothing happens until you decide.</> });
  return out;
}

export default function Overview() {
  const { me, role, current } = useSession();
  const orders = useResource("orders", () => api<Order[]>("/orders"));
  const blocks = useResource("blocks", () => api<S["Block"][]>("/analytics/operations/bottlenecks"));
  const stations = useResource("stations", () => api<S["Station"][]>("/analytics/operations/kitchen"));
  const shortages = useResource("shortages", () => api<S["Shortage"][]>("/analytics/operations/shortages"));
  const staff = useResource("staff", () => api<StaffMember[]>("/staff"));
  const shifts = useResource("shifts", () => api<Records<PlannedShift>>("/operations/shifts"));
  const health = useResource("health", () => api<S["Health"]>("/analytics/health"));
  const demand = useResource("demand", () => api<S["Demand"][]>("/analytics/historical/demand", { query: { period: "week" } }));
  const monitor = useResource("monitor", () => api<Monitor>("/monitor"));
  const live: Resource<unknown>[] = [orders, blocks, stations, shortages, monitor];
  const refresh = () => [...live, staff, shifts, health].forEach((r) => r.reload());
  const now = useNow(60_000, () => live.forEach((r) => r.reload()));
  const demo = shifts.data?.source === "synthetic";
  const today = (orders.data ?? []).filter((o) => isToday(o.created_at, now));
  const done = today.filter((o) => o.status === "completed");
  const ready = orders.data && blocks.data && shortages.data;
  const failed = [orders, blocks, shortages].find((r) => r.error && r.data === undefined);
  const items = ready ? attention(now, orders.data!, blocks.data!, shortages.data!, monitor.data) : [];

  const open = (orders.data ?? []).filter((o) => o.status === "pending" || o.status === "preparing");
  const stuck = new Set((blocks.data ?? []).map((b) => b.order_id));
  const waiting = open.filter((o) => o.status === "pending" && !stuck.has(o.id)).length, held = open.filter((o) => o.status === "pending" && stuck.has(o.id)).length;
  const cooking = open.filter((o) => o.status === "preparing").length, all = waiting + held + cooking + done.length;
  const oldest = [...open].sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  const earned = done.reduce((n, o) => n + (o.total_paise ?? 0), 0);
  const slots = (stations.data ?? []).reduce((n, st) => ({ used: n.used + st.occupied, of: n.of + st.capacity }), { used: 0, of: 0 });
  const here = (staff.data ?? []).filter((s) => s.available).length;

  const week7 = week(orders.data ?? [], now), [pickedDay, setPickedDay] = useState<number | null>(null);
  // The same weekday a week ago, up to this time of day: a fair comparison while today is still running.
  const weekAgo = now - 7 * 86_400_000, before = (orders.data ?? []).filter((o) => isToday(o.created_at, weekAgo) && new Date(o.created_at).getTime() <= weekAgo).length;
  const weekday = new Date(now).toLocaleDateString("en-IN", { weekday: "long", ...ZONED });

  const service = (
    <div className="bento" key="service">
      <Card className="night span-7" title="Orders right now" actions={<a className="round-link" href="#/orders" aria-label="Open Orders"><Icon name="arrow" /></a>}>
        <Async res={orders} label="Loading orders">{() => (
          <>
            <div className="dials">
              <Dial value={waiting} total={all} label="Waiting to start" tone="butter" />
              <Dial value={cooking} total={all} label="Being prepared" tone="sky" />
              <Dial value={held} total={all} label="Cannot start yet" tone="ember" />
              <Dial value={done.length} total={all} label="Completed today" tone="plain" />
            </div>
            <p className="muted" style={{ margin: "14px 0 0" }}>{oldest ? <>The oldest open order, {oldest.id}, has waited {since(oldest.created_at, now)}.</> : "No order is open."}</p>
          </>
        )}</Async>
      </Card>
      <Card className="sky span-5" title="Kitchen now" actions={<a className="round-link" href="#/kitchen" aria-label="Open Kitchen"><Icon name="arrow" /></a>}>
        <Async res={stations} label="Loading stations">
          {(rows) => rows.length === 0 ? <Empty>No kitchen stations are set up. Add them under <a href="#/setup">Restaurant Data</a>.</Empty> : (
            <>
              <Arc value={slots.used} total={slots.of}><strong><Count value={slots.used} /></strong><span>of {slots.of} places in use</span></Arc>
              <ul className="stations">{rows.map((st) => <li key={st.id}><span>{st.name}</span><strong>{st.occupied} of {st.capacity}{st.remaining === 0 ? ", full" : ""}</strong></li>)}</ul>
            </>
          )}
        </Async>
      </Card>
      <Card className="butter span-5" title="Orders this week" actions={<a className="round-link" href="#/orders" aria-label="Open all orders"><Icon name="arrow" /></a>}>
        <Async res={orders} label="Loading orders">{(rows) => (
          <>
            <div className="figure"><strong><Count value={earned} format={(n) => paise(n === earned ? earned : Math.round(n / 100) * 100)} /></strong><span>from orders placed and completed today</span></div>
            {week7.some((d) => d.value) ? <>
              <Columns label="Orders placed on each of the last seven days" rows={week7} picked={pickedDay} onPick={(i) => setPickedDay(pickedDay === i ? null : i)} />
              <p className="day-note" aria-live="polite">{pickedDay === null ? "Choose a day to see how it went." : dayNote(rows, week7[pickedDay])}</p>
            </> : <p className="day-note">No orders were placed in the last seven days.</p>}
          </>
        )}</Async>
      </Card>
      <Card className="span-4" title="Team now" actions={<a href="#/staff">Team</a>}>
        <Async res={staff} label="Loading the team">{(people) => people.length === 0 ? <Empty>No team is recorded.</Empty> : <TeamNow all={people} shifts={shifts.data?.records} now={now} />}</Async>
      </Card>
      <Card className="span-3" title="Low stock" actions={<a href="#/inventory">Inventory</a>}>
        <Async res={shortages} label="Loading stock">
          {(rows) => rows.length === 0 ? <Empty>Every ingredient is at or above its reorder level.</Empty> : (
            <ul className="levels">{rows.slice(0, 5).map((r) => (
              <li key={r.ingredient}><span><strong>{r.ingredient}</strong><span className="muted">{qty(r.quantity, r.unit)} of {qty(r.reorder_level, r.unit)}</span></span>
                <span className="meter tone-bad" aria-hidden="true"><span style={{ width: `${Math.min(100, (100 * Number(r.quantity)) / (Number(r.reorder_level) || 1))}%` }} /></span></li>
            ))}</ul>
          )}
        </Async>
      </Card>
    </div>
  );
  const business = (
    <Card key="business" title="How sales have developed" actions={<div className="row"><Kind kind={demo ? "synthetic" : "observed"} /><a href="#/sales">Sales</a></div>}>
      <Async res={demand} label="Loading the sales history">{(rows) => <Trend rows={rows} />}</Async>
      {health.data && Number(health.data.historical_balaji.transactions) > 0 && (
        <div className="mini-stats" style={{ marginTop: 14 }}>
          <Stat label="Sales, whole history" value={inr(health.data.historical_balaji.revenue_inr)} />
          <Stat label="Sales recorded" value={num(health.data.historical_balaji.transactions, 0)} />
          <Stat label="Portions sold" value={num(health.data.historical_balaji.units, 0)} />
        </div>
      )}
    </Card>
  );
  return (
    <Page title="Overview" eyebrow={`${greeting(now)}, ${me.username}`} intro={`What needs attention at ${current?.name ?? "your restaurant"}, and how it is doing. Updates every minute.`} actions={<Button onClick={refresh}>Refresh</Button>}>
      {demo && <p className="muted" style={{ margin: 0 }}><Kind kind="synthetic" /> This is the demonstration restaurant. Its records are invented.</p>}
      <Card className="attend" title="Needs your attention">
        {failed ? <Notice tone="bad">The records could not be checked. {failed.error} <Button variant="ghost" onClick={refresh}>Try again</Button></Notice>
          : !ready ? <Loading label="Checking orders, stock and kitchen" />
            : items.length === 0 ? <Notice tone="good">Nothing needs attention: no order is waiting or blocked, and no ingredient is below its reorder level.</Notice>
              : <ul className="attention">{items.map((i) => <li key={i.key} className={i.tone}><Icon name={i.tone === "info" ? "spark" : i.key === "waiting" || i.key === "stale" ? "clock" : "alert"} /><span>{i.text}</span><a href={"#/" + i.to}>{i.action}</a></li>)}</ul>}
        {monitor.error && <p className="muted">Alerts and suggestions could not be read. {monitor.error}</p>}
      </Card>
      {orders.data && (
        <div className="kpis" role="group" aria-label="At a glance">
          <Stat label="Open orders" value={<Count value={open.length} />} hint={`${plural(today.length, "order")} placed today${before || today.length ? `, ${before} by this time last ${weekday}` : ""}`} />
          <Stat label="Longest wait" value={oldest ? since(oldest.created_at, now) : "–"} hint={oldest ? `Order ${oldest.id}` : "No order is open"} />
          <Stat label="Ingredients to reorder" value={shortages.data ? <Count value={shortages.data.length} /> : "–"} hint="Below their reorder level" tone={shortages.data?.length ? "warn" : "neutral"} />
          <Stat label="Team available" value={staff.data ? <><Count value={here} /> <small>of {staff.data.length}</small></> : "–"} hint="Marked available now" />
        </div>
      )}
      <nav className="quick" aria-label="Frequent tasks">
        <a href="#/orders"><Icon name="orders" />Take an order</a>
        <a href="#/inventory?record=1"><Icon name="inventory" />Record a delivery</a>
        <a href="#/assistant"><Icon name="assistant" />Ask a question</a>
        <a href="#/agents?goal=tonight"><Icon name="agents" />Plan tonight</a>
      </nav>
      {role === "owner" && !(demand.data && demand.data.length === 0) ? [business, service] : [service, business]}
      <Related links={[
        { to: "what-if", label: "Try a Scenario", why: "What if the evening is busy, or a supplier is late?" }, { to: "forecasting", label: "Expected Sales", why: "How much will probably be sold in the coming days" },
      ]} />
    </Page>
  );
}

const ZONED = { timeZone: "Asia/Kolkata" } as const;
function greeting(now: number) {
  const h = Number(new Date(now).toLocaleString("en-GB", { hour: "2-digit", hour12: false, ...ZONED }));
  return h >= 5 && h < 12 ? "Good morning" : h >= 12 && h < 17 ? "Good afternoon" : "Good evening";
}
/** Orders placed on each of the last seven days, in the restaurant's time zone. A day without orders is a real zero here. */
function week(orders: Order[], now: number) {
  const key = (v: number | string) => new Date(v).toLocaleDateString("en-CA", ZONED);
  return Array.from({ length: 7 }, (_, i) => now - (6 - i) * 86_400_000).map((t, i) => (
    { label: i === 6 ? "Today" : new Date(t).toLocaleDateString("en-IN", { weekday: "short", ...ZONED }), value: orders.filter((o) => key(o.created_at) === key(t)).length, now: i === 6, time: t }));
}

/** One day in words, from its own orders. */
function dayNote(orders: Order[], d: { label: string; time: number }) {
  const of = orders.filter((o) => isToday(o.created_at, d.time)), finished = of.filter((o) => o.status === "completed"), cancelled = of.filter((o) => o.status === "cancelled").length;
  const name = d.label === "Today" ? "Today" : new Date(d.time).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", ...ZONED });
  return of.length ? `${name}: ${plural(of.length, "order")}, ${finished.length} completed for ${paise(finished.reduce((n, o) => n + (o.total_paise ?? 0), 0))}${cancelled ? `, ${cancelled} cancelled` : ""}.` : `${name}: no orders.`;
}

function TeamNow({ all, shifts, now }: { all: StaffMember[]; shifts?: PlannedShift[]; now: number }) {
  const roles = [...new Set(all.map((s) => s.role))];
  const who = (id: number) => all.find((s) => s.id === id)?.name ?? `Staff ${id}`;
  const next = (shifts ?? []).filter((s) => new Date(s.ends_at).getTime() > now && isToday(s.starts_at, now)).sort((a, b) => a.starts_at.localeCompare(b.starts_at));
  return (
    <>
      <ul className="feed">
        {roles.map((r) => {
          const n = all.filter((s) => s.role === r && s.available).length, of = all.filter((s) => s.role === r).length;
          return <li key={r}><Badge tone={n ? "neutral" : "warn"}>{n} of {of}</Badge><span><strong>{words(r)}</strong> <span className="muted">marked available</span></span><span className="when" /></li>;
        })}
      </ul>
      <p className="muted" style={{ marginBottom: 0 }}>{next.length ? <>Shifts today: {next.slice(0, 4).map((s) => `${who(s.staff_id)} ${time(s.starts_at)}–${time(s.ends_at)}`).join(", ")}{next.length > 4 ? ` and ${next.length - 4} more` : ""}.</> : "No shifts are recorded for the rest of today."}</p>
    </>
  );
}

const RANGES: [number, string][] = [[8, "8 weeks"], [16, "16 weeks"], [52, "1 year"]];
/** The last recorded weeks. A week that is still running is left out of the line's reading, because it always looks like a drop. */
function Trend({ rows }: { rows: S["Demand"][] }) {
  const [today] = useState(() => Date.now());
  const sorted = [...rows].sort((a, b) => a.period_start.localeCompare(b.period_start));
  const [range, setRange] = useKept("overview.range", 16);
  const every = sorted.filter((r) => new Date(r.period_start + "T00:00:00").getTime() + 7 * 86_400_000 <= today), whole = every.slice(-range);
  if (whole.length < 2) return <Empty>There is no sales history to show yet. Import past sales under <a href="#/setup">Restaurant Data</a> to see trends and expected sales.</Empty>;
  const last = whole.at(-1)!, prior = whole.at(-2)!, next = Date.parse(last.period_start) - Date.parse(prior.period_start) === 7 * 86_400_000;
  const change = Number(prior.units) ? Math.round((100 * (Number(last.units) - Number(prior.units))) / Number(prior.units)) : null;
  return (
    <>
      <div className="row trend-head">
        <p style={{ margin: 0 }}>{next && change !== null ? <><strong>{num(last.units, 0)} portions</strong> in the week of {day(last.period_start)}, {change === 0 ? "about the same as" : `${Math.abs(change)}% ${change > 0 ? "more" : "fewer"} than`} the week before.</> : <><strong>{num(last.units, 0)} portions</strong> in the week of {day(last.period_start)}.</>}</p>
        {every.length > 8 && <div className="chips" role="group" aria-label="Period shown">{RANGES.filter((_, i) => i === 0 || every.length > RANGES[i - 1][0]).map(([n, t]) => <button type="button" key={n} className="chip" aria-pressed={range === n} onClick={() => setRange(n)}>{t}</button>)}</div>}
      </div>
      <Lines label="Portions sold per week in the recorded sales history" yLabel="Portions sold per week" xLabel={(v) => day(v).replace(/ \d{4}$/, "")} series={[{ name: "Portions sold", tone: "a", points: whole.map((r) => ({ x: r.period_start, y: r.units })) }]} />
      <p className="muted" style={{ margin: "6px 0 0", fontSize: ".86rem" }}>Complete weeks from {day(whole[0].period_start)} to the week of {day(whole.at(-1)!.period_start)}.</p>
    </>
  );
}
