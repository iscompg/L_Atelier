import { useState } from "react";
import { api, type S } from "../api/client";
import { Bars, Lines } from "../components/charts";
import { DataTable } from "../components/table";
import { Async, Badge, Button, Card, Empty, Field, Grid, Kind, List, Notice, Page, Pairs, Stat, Tabs } from "../components/ui";
import { day, inr, num, pct, qty } from "../lib/format";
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
  const key = `${range.start_date}|${range.end_date}`;
  const totals = useResource("sales" + key, () => api<S["Sales"]>("/analytics/historical/sales", { query: range }));
  const demand = useResource(`demand${key}|${period}`, () => api<S["Demand"][]>("/analytics/historical/demand", { query: { ...range, period } }));
  const dishes = useResource("dishes" + key, () => api<S["app__analytics__Dish"][]>("/analytics/historical/popular-dishes", { query: range }));
  const records = useResource(`records${key}|${offset}`, () => api<S["SaleRecord"][]>("/analytics/historical/sales/records", { query: { ...range, limit: PAGE, offset } }));
  return (
    <Page title="Sales" intro="Recorded sales from the imported sales history. Figures are in rupees as recorded; nothing here is estimated.">
      <Card>
        <form className="form" onSubmit={(e) => { e.preventDefault(); setOffset(0); setRange(draft); }}>
          <Field label="From"><input type="date" value={draft.start_date} onChange={(e) => setDraft({ ...draft, start_date: e.target.value })} /></Field>
          <Field label="To"><input type="date" value={draft.end_date} onChange={(e) => setDraft({ ...draft, end_date: e.target.value })} /></Field>
          <div className="row"><Button variant="primary" type="submit">Apply</Button>
            <Button type="button" variant="ghost" onClick={() => { const all = { start_date: "", end_date: "" }; setDraft(all); setRange(all); setOffset(0); }}>Whole history</Button></div>
        </form>
      </Card>
      <Async res={totals}>
        {(t) => t.transactions === 0 ? <Notice tone="info">No sales recorded in this range.</Notice> : (
          <Grid min={180}>
            <Stat label="Revenue" value={inr(t.revenue_inr)} />
            <Stat label="Transactions" value={num(t.transactions, 0)} />
            <Stat label="Units sold" value={num(t.units, 0)} />
            <Stat label="Average per transaction" value={inr(Number(t.revenue_inr) / t.transactions)} />
          </Grid>
        )}
      </Async>
      <Card title="Demand over time" actions={<div className="row"><Kind kind="observed" /><Tabs label="Period" value={period} onChange={setPeriod} tabs={[{ id: "day", label: "Daily" }, { id: "week", label: "Weekly" }, { id: "month", label: "Monthly" }]} /></div>}>
        <Async res={demand}>{(rows) => rows.length === 0 ? <Empty>No sales in this range.</Empty> : (
          <Lines label={`Units sold per ${period}`} yLabel="Units" series={[{ name: "Units sold", tone: "a", points: rows.map((r) => ({ x: r.period_start, y: r.units })) }]} />
        )}</Async>
      </Card>
      <Card title="Best-selling dishes">
        <Async res={dishes}>{(rows) => rows.length === 0 ? <Empty>No dishes sold in this range.</Empty> : (
          <Grid min={340}>
            <Bars label="Revenue by dish, top 10" format={inr} rows={rows.slice(0, 10).map((r) => ({ label: r.item_name, value: Number(r.revenue_inr) }))} />
            <DataTable rows={rows} rowKey={(r) => r.item_name} caption="Dishes by revenue" pageSize={10} search={(r) => r.item_name} columns={[
              { key: "item_name", label: "Dish" }, { key: "units", label: "Units", align: "right" },
              { key: "revenue_inr", label: "Revenue", align: "right", value: (r) => Number(r.revenue_inr), render: (r) => inr(r.revenue_inr) },
              { key: "revenue_percent", label: "Share", align: "right", value: (r) => Number(r.revenue_percent), render: (r) => pct(r.revenue_percent) },
            ]} />
          </Grid>
        )}</Async>
      </Card>
      <Card title="Sale records">
        <Async res={records}>{(rows) => (
          <>
            <DataTable rows={rows} rowKey={(r, i) => `${r.order_id}-${r.item_name}-${i}`} caption="Sale records" pageSize={PAGE} empty="No records in this range." columns={[
              { key: "sale_date", label: "Date", render: (r) => day(r.sale_date) }, { key: "order_id", label: "Order" }, { key: "item_name", label: "Dish" },
              { key: "quantity", label: "Quantity", align: "right" }, { key: "unit_price_inr", label: "Price", align: "right", render: (r) => inr(r.unit_price_inr) },
              { key: "revenue_inr", label: "Revenue", align: "right", render: (r) => inr(r.revenue_inr) }, { key: "transaction_type", label: "Payment", render: (r) => r.transaction_type ?? "Not recorded" },
              { key: "time_of_sale", label: "Time of day" },
            ]} />
            <div className="pager">
              <span>Records {offset + 1}–{offset + rows.length}</span>
              <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
              <Button disabled={rows.length < PAGE} onClick={() => setOffset(offset + PAGE)}>Next</Button>
            </div>
          </>
        )}</Async>
      </Card>
    </Page>
  );
}

function Forecasting() {
  const [source, setSource] = useState<"sales_history" | "orders">("sales_history");
  const [horizon, setHorizon] = useState<"1" | "7">("7");
  const [item, setItem] = useState("");
  const audit = useResource("audit" + source, () => api<S["Audit"]>("/forecasts/audit", { query: { source } }));
  const forecast = useResource(`f${source}|${horizon}|${item}`, () => api<S["Forecast"]>("/forecasts/demand", { query: { source, horizon, item: item || undefined }, timeoutMs: 120_000 }));
  const items = (audit.data?.items ?? []).filter((i) => i.forecast_supported);
  return (
    <Page title="Demand forecasting" intro="Forecasts of units sold, with ranges, from models checked against held-back history. A forecast is an estimate, not a record.">
      <Card>
        <div className="form">
          <Field label="Data"><select value={source} onChange={(e) => { setSource(e.target.value as typeof source); setItem(""); }}><option value="sales_history">Imported sales history</option><option value="orders">Orders taken in this app</option></select></Field>
          <Field label="Horizon"><select value={horizon} onChange={(e) => setHorizon(e.target.value as typeof horizon)}><option value="1">Next day</option><option value="7">Next 7 days</option></select></Field>
          <Field label="Dish" hint="Only dishes with enough history are listed."><select value={item} onChange={(e) => setItem(e.target.value)}><option value="">All dishes</option>{items.map((i) => <option key={i.item} value={i.item}>{i.item}</option>)}</select></Field>
        </div>
      </Card>
      <Async res={forecast} label="Fitting and checking forecast models (this can take a minute the first time)">
        {(f) => (
          <>
            {f.status !== "supported" ? <Notice tone="warn" title="Not enough data for a forecast"><List items={f.limitations} /></Notice> : (
              <Card title={`Forecast · ${f.item ?? "all dishes"}`} actions={<div className="row"><Kind kind="forecast" />{f.stale && <Badge tone="warn">History is {f.days_since_cutoff} days old</Badge>}</div>}>
                <Lines label="Recorded and forecast units per day" yLabel="Units" series={[
                  { name: "Recorded", tone: "a", points: [...f.history.slice(-28).map((d) => ({ x: d.date, y: d.units })), ...f.forecasts.map((p) => ({ x: p.date, y: null }))] },
                  { name: `Forecast${f.interval_level ? ` with ${num(f.interval_level * 100, 0)}% range` : ""}`, tone: "b", points: [...f.history.slice(-28).map((d) => ({ x: d.date, y: null })), ...f.forecasts.map((p) => ({ x: p.date, y: p.units, low: p.lower, high: p.upper }))] },
                ]} />
                <DataTable rows={f.forecasts} rowKey={(p) => p.date} caption="Forecast by day" columns={[
                  { key: "date", label: "Date", render: (p) => day(p.date) }, { key: "units", label: "Forecast units", align: "right", render: (p) => num(p.units, 1) },
                  { key: "range", label: "Likely range", align: "right", value: (p) => p.lower, render: (p) => (p.lower === null ? "–" : `${num(p.lower, 1)} – ${num(p.upper, 1)}`) },
                ]} />
                <Pairs rows={[["Model", f.model ?? "–"], ["Chosen by", f.selection_rule], ["Trained on data up to", day(f.training_cutoff)], ["Data", f.source_label]]} />
                {f.limitations.length > 0 && <Notice tone="info" title="Limitations"><List items={f.limitations} /></Notice>}
              </Card>
            )}
            {(f.validation.length > 0 || f.test.length > 0) && (
              <Card title="How the models did on held-back history">
                <DataTable rows={[...f.validation.map((m) => ({ ...m, split: "Validation" })), ...f.test.map((m) => ({ ...m, split: "Test" }))]} rowKey={(m) => m.split + m.model} caption="Model errors" columns={[
                  { key: "split", label: "Period" }, { key: "model", label: "Model" }, { key: "mae", label: "Mean error (units)", align: "right", render: (m) => num(m.mae) },
                  { key: "wape_percent", label: "WAPE", align: "right", render: (m) => pct(m.wape_percent) }, { key: "bias", label: "Bias", align: "right", render: (m) => num(m.bias) },
                  { key: "interval_coverage_percent", label: "Range coverage", align: "right", render: (m) => pct(m.interval_coverage_percent) },
                ]} />
              </Card>
            )}
            <Card title="Data checks">
              <DataTable rows={f.checks} rowKey={(c) => c.criterion} caption="Data sufficiency checks" columns={[
                { key: "criterion", label: "Check" }, { key: "required", label: "Needed" }, { key: "actual", label: "Found" },
                { key: "met", label: "Result", render: (c) => <Badge tone={c.met ? "good" : "bad"}>{c.met ? "Met" : "Not met"}</Badge> },
              ]} />
            </Card>
          </>
        )}
      </Async>
      <Card title="History coverage">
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
      </Card>
    </Page>
  );
}
