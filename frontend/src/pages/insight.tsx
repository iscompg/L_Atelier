import { useState } from "react";
import { api, type S } from "../api/client";
import { Bars, Lines } from "../components/charts";
import { DataTable } from "../components/table";
import { Advanced, Async, Badge, Button, Card, Empty, Field, Grid, Kind, List, Notice, Page, Pairs, Related, Stat, Tabs } from "../components/ui";
import { day, inr, num, pct, plural, qty, tidy } from "../lib/format";
import { useResource } from "../lib/hooks";

export default function Insight({ route }: { route: string }) {
  return route === "forecasting" ? <Forecasting /> : <Sales />;
}

const PAGE = 50;

function Sales() {
  const [range, setRange] = useState({ start_date: "", end_date: "" });
  const [draft, setDraft] = useState(range);
  const [period, setPeriod] = useState<"day" | "week" | "month">("week");
  const [offset, setOffset] = useState(0);
  const [table, setTable] = useState(false);
  const key = `${range.start_date}|${range.end_date}`;
  const totals = useResource("sales" + key, () => api<S["Sales"]>("/analytics/historical/sales", { query: range }));
  const demand = useResource(`demand${key}|${period}`, () => api<S["Demand"][]>("/analytics/historical/demand", { query: { ...range, period } }));
  const dishes = useResource("dishes" + key, () => api<S["app__analytics__Dish"][]>("/analytics/historical/popular-dishes", { query: range }));
  const lastDay = useResource("audit-sales", () => api<S["Audit"]>("/forecasts/audit", { query: { source: "sales_history" } }));
  const records = useResource(!table ? null : `records${key}|${offset}`, () => api<S["SaleRecord"][]>("/analytics/historical/sales/records", { query: { ...range, limit: PAGE, offset } }));
  const dates = (demand.data ?? []).map((d) => d.period_start).sort();
  const covers = range.start_date || range.end_date ? `${range.start_date ? day(range.start_date) : "the beginning"} to ${range.end_date ? day(range.end_date) : "the last recorded day"}`
    : dates.length ? `the whole history, from ${period === "day" ? "" : `the ${period} of `}${day(dates[0])} to ${period === "day" ? "" : `the ${period} of `}${day(dates.at(-1))}` : "";
  const show = (days: number) => {
    // Counted back from the last recorded day, not from today, so an older history still shows something.
    const end = lastDay.data?.last_date;
    if (!end) return;
    const from = new Date(end + "T00:00:00Z"); from.setUTCDate(from.getUTCDate() - days + 1);
    const next = { start_date: from.toISOString().slice(0, 10), end_date: end };
    setDraft(next); setRange(next); setOffset(0);
  };
  return (
    <Page title="Sales" intro="Your past sales, from the files you added. Nothing here is estimated. Orders taken in this app are on the Orders page.">
      <Card>
        <div className="row"><Button onClick={() => show(30)} disabled={!lastDay.data?.last_date}>Last 30 recorded days</Button><Button onClick={() => show(90)} disabled={!lastDay.data?.last_date}>Last 90</Button>
          <Button onClick={() => { const all = { start_date: "", end_date: "" }; setDraft(all); setRange(all); setOffset(0); }}>Whole history</Button></div>
        <Advanced title="Choose your own dates">
          <form className="form" onSubmit={(e) => { e.preventDefault(); setOffset(0); setRange(draft); }}>
            <Field label="From"><input type="date" value={draft.start_date} max={draft.end_date || undefined} onChange={(e) => setDraft({ ...draft, start_date: e.target.value })} /></Field>
            <Field label="To"><input type="date" value={draft.end_date} min={draft.start_date || undefined} onChange={(e) => setDraft({ ...draft, end_date: e.target.value })} /></Field>
            <Button variant="primary" type="submit">Show</Button>
          </form>
        </Advanced>
        {covers && totals.data && totals.data.transactions > 0 && <p style={{ marginBottom: 0 }}>Showing <strong>{covers}</strong>.</p>}
      </Card>
      <Async res={totals}>
        {(t) => t.transactions === 0 ? <Notice tone="info">{range.start_date || range.end_date ? "No sales are recorded in these dates." : <>No past sales are recorded yet. <a href="#/setup">Add them under Restaurant Data</a> to see trends, best sellers and expected sales.</>}</Notice> : (
          <Grid min={180}>
            <Stat label="Sales" value={inr(t.revenue_inr)} />
            <Stat label="Number of sales" value={num(t.transactions, 0)} />
            <Stat label="Portions sold" value={num(t.units, 0)} />
            <Stat label="Average per sale" value={inr(Number(t.revenue_inr) / t.transactions)} />
          </Grid>
        )}
      </Async>
      {(range.start_date || range.end_date || totals.data?.transactions !== 0) && <>
      <Card title="Portions sold over time" actions={<div className="row"><Kind kind="observed" /><Tabs label="Period" value={period} onChange={setPeriod} tabs={[{ id: "day", label: "Daily" }, { id: "week", label: "Weekly" }, { id: "month", label: "Monthly" }]} /></div>}>
        <Async res={demand}>{(rows) => rows.length === 0 ? <Empty>No sales in these dates.</Empty> : (
          <Lines label={`Portions sold per ${period}`} yLabel={`Portions sold per ${period}`} xLabel={(v) => day(v).replace(/ \d{4}$/, "")} series={[{ name: "Portions sold", tone: "a", points: rows.map((r) => ({ x: r.period_start, y: r.units })) }]} />
        )}</Async>
        {period !== "day" && (demand.data?.length ?? 0) > 1 && <p className="muted" style={{ marginBottom: 0 }}>The first and last {period} can be part of a {period} only, so they may look lower than they were.</p>}
      </Card>
      <Card title="Best-selling dishes">
        <Async res={dishes}>{(rows) => rows.length === 0 ? <Empty>No dishes sold in these dates.</Empty> : (
          <Grid min={340}>
            <Bars label="Sales by dish, top 10" format={inr} rows={rows.slice(0, 10).map((r) => ({ label: r.item_name, value: Number(r.revenue_inr) }))} />
            <DataTable rows={rows} rowKey={(r) => r.item_name} caption="Dishes by sales" pageSize={10} search={(r) => r.item_name} columns={[
              { key: "item_name", label: "Dish" }, { key: "units", label: "Portions", align: "right" },
              { key: "revenue_inr", label: "Sales", align: "right", value: (r) => Number(r.revenue_inr), render: (r) => inr(r.revenue_inr) },
              { key: "revenue_percent", label: "Share", align: "right", value: (r) => Number(r.revenue_percent), render: (r) => pct(r.revenue_percent) },
            ]} />
          </Grid>
        )}</Async>
      </Card>
      <details className="card" onToggle={(e) => setTable(e.currentTarget.open)}><summary>Every recorded sale</summary>
        <Async res={records}>{(rows) => (
          <>
            <DataTable rows={rows} rowKey={(r, i) => `${r.order_id}-${r.item_name}-${i}`} caption="Sale records" pageSize={PAGE} empty="No sales in these dates." columns={[
              { key: "sale_date", label: "Date", render: (r) => day(r.sale_date) }, { key: "order_id", label: "Order" }, { key: "item_name", label: "Dish" },
              { key: "quantity", label: "Quantity", align: "right" }, { key: "unit_price_inr", label: "Price", align: "right", render: (r) => inr(r.unit_price_inr) },
              { key: "revenue_inr", label: "Total", align: "right", render: (r) => inr(r.revenue_inr) }, { key: "transaction_type", label: "Payment", render: (r) => r.transaction_type ?? "Not recorded" },
              { key: "time_of_sale", label: "Time of day" },
            ]} />
            <div className="pager">
              <span>Records {offset + 1}–{offset + rows.length}</span>
              <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
              <Button disabled={rows.length < PAGE} onClick={() => setOffset(offset + PAGE)}>Next</Button>
            </div>
          </>
        )}</Async>
      </details>
      </>}
      <Related links={[{ to: "forecasting", label: "Expected Sales", why: "What will probably be sold next" }, { to: "agents?goal=business", label: "Review business performance", why: "What changed, and what to do about it" }, { to: "assistant?ask=" + encodeURIComponent("What were our best-selling dishes last month?"), label: "Ask about sales", why: "In your own words" }]} />
    </Page>
  );
}

/** The estimate in one sentence. */
function expected(f: S["Forecast"]) {
  const total = f.forecasts.reduce((n, p) => n + (p.units ?? 0), 0), top = [...f.forecasts].sort((a, b) => (b.units ?? 0) - (a.units ?? 0))[0];
  if (!top) return "No estimate.";
  const name = (d: string) => new Date(d + "T00:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
  return f.forecasts.length === 1 ? `About ${num(top.units, 0)} portions on ${name(top.date)}.` : `About ${num(total, 0)} portions over ${f.forecasts.length} days. The busiest day should be ${name(top.date)}, with about ${num(top.units, 0)}.`;
}

function Forecasting() {
  const [source, setSource] = useState<"sales_history" | "orders">("sales_history");
  const [horizon, setHorizon] = useState<"1" | "7">("7");
  const [item, setItem] = useState("");
  const audit = useResource("audit" + source, () => api<S["Audit"]>("/forecasts/audit", { query: { source } }));
  const forecast = useResource(`f${source}|${horizon}|${item}`, () => api<S["Forecast"]>("/forecasts/demand", { query: { source, horizon, item: item || undefined }, timeoutMs: 120_000 }));
  const items = (audit.data?.items ?? []).filter((i) => i.forecast_supported);
  return (
    <Page title="Expected Sales" intro="How many portions will probably be sold, so you can buy and prepare the right amount. It is an estimate from your past sales, with a range.">
      <Card>
        <div className="form">
          <Field label="Based on"><select value={source} onChange={(e) => { setSource(e.target.value as typeof source); setItem(""); }}><option value="sales_history">Past sales you added</option><option value="orders">Orders taken in this app</option></select></Field>
          <Field label="For"><select value={horizon} onChange={(e) => setHorizon(e.target.value as typeof horizon)}><option value="1">The next day</option><option value="7">The next 7 days</option></select></Field>
          <Field label="Dish" hint="Only dishes with enough history are listed."><select value={item} onChange={(e) => setItem(e.target.value)}><option value="">All dishes</option>{items.map((i) => <option key={i.item} value={i.item}>{i.item}</option>)}</select></Field>
        </div>
      </Card>
      <Async res={forecast} label="Working out the estimate (the first time can take a minute)">
        {(f) => (
          <>
            {f.status !== "supported" ? <Card title="Not enough past sales yet">
              <p style={{ marginTop: 0 }}>{Number(audit.data?.dates_with_records ?? 0) === 0 ? "No past sales are recorded for this choice." : `Sales are recorded on ${plural(audit.data!.dates_with_records, "day")}.`} An estimate needs about 200 days of sales.</p>
              <p><a className="btn btn-primary" href="#/setup">Add past sales</a></p>
              <Advanced title="What exactly is missing"><List items={f.limitations.map((l) => tidy(l))} /></Advanced></Card> : (
              <Card title={`Expected sales: ${f.item ?? "all dishes"}`} actions={<Kind kind="forecast" />}>
                <p className="verdict">{expected(f)}</p>
                {f.stale ? <Notice tone="warn">Your last recorded sales are {plural(f.days_since_cutoff ?? 0, "day")} old, so this follows on from {day(f.training_cutoff)}, not from today. <a href="#/setup">Add recent sales</a>.</Notice> : null}
                <Lines label="Recorded and expected portions per day" yLabel="Portions per day" xLabel={(v) => day(v).replace(/ \d{4}$/, "")} series={[
                  { name: "Recorded", tone: "a", points: [...f.history.slice(-28).map((d) => ({ x: d.date, y: d.units })), ...f.forecasts.map((p) => ({ x: p.date, y: null }))] },
                  { name: `Expected${f.interval_level ? ` with ${num(f.interval_level * 100, 0)}% range` : ""}`, tone: "b", points: [...f.history.slice(-28).map((d) => ({ x: d.date, y: null })), ...f.forecasts.map((p) => ({ x: p.date, y: p.units, low: p.lower, high: p.upper }))] },
                ]} />
                <DataTable rows={f.forecasts} rowKey={(p) => p.date} caption="Expected by day" columns={[
                  { key: "date", label: "Date", render: (p) => day(p.date) }, { key: "units", label: "Expected portions", align: "right", render: (p) => num(p.units, 0) },
                  { key: "range", label: "Likely range", align: "right", value: (p) => p.lower, render: (p) => (p.lower === null ? "–" : `${num(p.lower, 0)} to ${num(p.upper, 0)}`) },
                ]} />
              </Card>
            )}
            <div className="card">
              {f.status === "supported" && f.limitations.length > 0 && <Advanced title="What this estimate cannot know"><List items={f.limitations.map((l) => tidy(l))} /></Advanced>}
              {f.status === "supported" && <Advanced title="How it was calculated (advanced)">
                <Pairs rows={[["Method", f.model ?? "–"], ["Chosen by", f.selection_rule], ["Uses sales up to", day(f.training_cutoff)], ["Based on", f.source_label]]} />
                <DataTable rows={[...f.validation.map((m) => ({ ...m, split: "Validation" })), ...f.test.map((m) => ({ ...m, split: "Test" }))]} rowKey={(m) => m.split + m.model} caption="How the methods did on past days they had not seen" columns={[
                  { key: "split", label: "Period" }, { key: "model", label: "Model" }, { key: "mae", label: "Average error (portions)", align: "right", render: (m) => num(m.mae) },
                  { key: "wape_percent", label: "WAPE", align: "right", render: (m) => pct(m.wape_percent) }, { key: "bias", label: "Bias", align: "right", render: (m) => num(m.bias) },
                  { key: "interval_coverage_percent", label: "Range coverage", align: "right", render: (m) => pct(m.interval_coverage_percent) },
                ]} />
              </Advanced>}
              <Advanced title="Checks on your sales history (advanced)">
              <DataTable rows={f.checks} rowKey={(c) => c.criterion} caption="Data sufficiency checks" columns={[
                { key: "criterion", label: "Check" }, { key: "required", label: "Needed" }, { key: "actual", label: "Found" },
                { key: "met", label: "Result", render: (c) => <Badge tone={c.met ? "good" : "bad"}>{c.met ? "Met" : "Not met"}</Badge> },
              ]} />
              </Advanced>
            </div>
          </>
        )}
      </Async>
      <div className="card"><Advanced title="How complete your sales history is">
        <Async res={audit}>{(a) => a.transactions === 0 ? <Empty>No history recorded for this source.</Empty> : (
          <>
            <Grid min={170}>
              <Stat label="Dates with sales" value={`${a.dates_with_records} of ${a.calendar_days}`} />
              <Stat label="Longest gap" value={`${a.longest_gap_days} days`} tone={a.longest_gap_days > 7 ? "warn" : "neutral"} />
              <Stat label="First and last date" value={<span style={{ fontSize: "1rem" }}>{day(a.first_date)} – {day(a.last_date)}</span>} />
              <Stat label="Transactions" value={num(a.transactions, 0)} />
            </Grid>
            {a.notes.length > 0 && <List items={a.notes} />}
            <DataTable rows={a.items} rowKey={(i) => i.item} caption="Dishes" pageSize={10} search={(i) => i.item} columns={[
              { key: "item", label: "Dish" }, { key: "units", label: "Units", align: "right", render: (i) => qty(i.units) }, { key: "dates", label: "Dates sold", align: "right" },
              { key: "coverage_percent", label: "Coverage", align: "right", render: (i) => pct(i.coverage_percent) },
              { key: "forecast_supported", label: "Forecast", render: (i) => <Badge tone={i.forecast_supported ? "good" : "neutral"}>{i.forecast_supported ? "Supported" : "Too sparse"}</Badge> },
            ]} />
          </>
        )}</Async>
      </Advanced></div>
      <Related links={[{ to: "what-if?try=busy", label: "Try a busy evening", why: "Can the kitchen handle more orders?" }, { to: "twin", label: "Restaurant Simulator", why: "Check a whole service" }, { to: "agents?goal=tomorrow", label: "Plan tomorrow's preparation", why: "What to buy and prepare" }]} />
    </Page>
  );
}
