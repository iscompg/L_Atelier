# Pilot guide

For the person who runs a first trial of L'Atelier in one restaurant, and for the owner and managers who take part. **No pilot has taken place yet.** Nothing in this
project shows an effect in a real kitchen.

The purpose of a first pilot is to collect honest records and to learn whether staff can keep them during service. Judging the recommendations comes second, because it
needs those records. Plan at least four weeks: the first two only to record, without using recommendations.

## 1. Onboarding checklist

Before the first day:

- [ ] The owner agrees in writing what is recorded, who sees it and when it is deleted. Staff are told, because start and finish times show how work went.
- [ ] The system is installed on a computer in the restaurant's own network, following [operations.md](operations.md). The database uses a restricted role, and a backup has been restored once.
- [ ] The restaurant is created, and each person has their own account with the right role (section 4).
- [ ] Setup files are imported in this order: stations, menu, inventory, recipes, staff, tables, suppliers, supplier items. Then past sales or order logs, if there are any.
- [ ] **Restaurant Setup → Data Quality and Readiness** shows no errors, and its warnings are understood.
- [ ] Two or three test orders were entered, started and finished, with the stock change checked. Note their numbers so they can be left out later.
- [ ] Monitoring is configured in Operations Center, with the staffing minimums of the restaurant.
- [ ] One person is named for incidents, and everyone knows the paper fallback (section 10).

## 2. Import formats

CSV (UTF-8) or Excel with one worksheet and no formulas, up to 512 KiB. Limits are 500 rows for setup files and 5,000 for past sales and order logs; split longer files. Templates can be
downloaded on the import page, and columns can have other names because you match them on screen.

| File | Columns | Notes |
|---|---|---|
| Stations | `id, name, capacity` | Capacity is how many orders the station can work on at once |
| Menu | `id, name, price_paise, prep_minutes, station_id` | Price in paise: INR 250 is 25000 |
| Inventory | `id, ingredient, unit, quantity, reorder_level` | Count the stock on the day of import |
| Recipes | `menu_id, ingredient_id, quantity` | Quantity for one portion, in the unit of the ingredient |
| Staff | `id, name, role, available` | `available` is 1 or 0 |
| Tables | `id, seats` | |
| Suppliers | `id, name` | |
| Supplier items | `ingredient_id, supplier_id, lead_days` | Promised days |
| Past sales | `order_id, sale_date, item_name, item_price, quantity, transaction_amount` | Finished days only, `YYYY-MM-DD`. Amounts in rupees. Amount must equal price × quantity |
| Past orders | `order_ref, menu_id, quantity, received_at, started_at, completed_at, cancelled_at` | One row per dish. Times need an offset, such as `2026-12-05T18:00:00+05:30`. The last three may be empty |

Every import is checked first and shows errors by row. Nothing is saved until you confirm, and then all rows are saved or none. Importing the same file again adds nothing. A row that
contradicts a stored one is refused, not overwritten. Past orders never appear as live work.

## 3. Minimum records for each function

| To use | You need |
|---|---|
| Orders, stock and kitchen views | Stations, menu, inventory, recipes |
| Staffing checks | Staff, and minimums in Operations Center |
| Sales questions | Past sales, or orders entered in the system |
| Demand forecast | Enough dates with sales. The Demand Forecasting page lists each requirement and whether it is met |
| Judging preparation times | At least 30 timed orders of a dish, over at least 14 different days |
| Replaying a past day | At least 10 timed orders that day, and times for 90% of the orders |
| Supplier lead times | At least 10 deliveries with the date they were ordered |

The minimums for preparation, replay and lead times are assumptions chosen for this project. They allow a median and a rough spread, not fine detail.

## 4. Staff and owner accounts

1. A platform administrator registers the restaurant and sends the owner an activation link (see [permissions.md](permissions.md)).
2. The owner invites each person under **Settings → Account & Access → Invite someone new**, choosing their role, and sends them their own link. Someone who already has an account can instead be added by the user number shown on their Account & Access page.

| Role | Can do |
|---|---|
| Owner | Everything, including access for others |
| Manager | All operations, forecasts, simulations, questions and reviews, but not access for others |
| Kitchen staff | See and update kitchen work, not create orders |
| Service staff | Enter and follow orders |

Do not share accounts: the records show who started an order, and shared accounts make that worthless. Remove a person's access on their last day; it ends at once.

## 5. Collecting good records

- **Press "preparing" when cooking starts and "completed" when the dish leaves the kitchen.** The system saves the moment the button is pressed, and it cannot be corrected later. Times pressed in
  batches after service are worse than none.
- Choose a reason when cancelling an order.
- Enter deliveries when they arrive, with the date they were ordered, and waste when it is thrown away.
- Recount stock once a week. Consumption is worked out from recipes, so the stock figure drifts away from the shelf.
- Open Data Quality and Readiness once a week and correct what it lists.
- Do not put customer names, phone numbers or health details in any field.

Not collected at all: staff attendance, guest numbers, sales lost because a dish was unavailable, and who cooked which order.

## 6. Daily workflow

| When | Who | What |
|---|---|---|
| Before service | Manager | Check shortages and staff available; correct stock; look at open alerts |
| During service | Service staff | Enter each order as it is taken |
| During service | Kitchen staff | Mark each order preparing and completed as it happens |
| During service | Manager | Use recommendations only if there is time. Service does not wait for the system |
| After service | Manager | Cancel orders that were never made, with a reason; enter waste; review pending proposals |
| Weekly | Owner | Data quality page, metrics (section 9), incident list, backup check |

## 7. Approving a recommendation

1. A manager runs What-If Analysis, Intelligent Scheduling or Agent Collaboration, reads the summary table (benefit, drawbacks, limits and basis), and submits it.
2. An owner or manager reviews it in **Operations Center**. The system checks that the records are still the same and refuses outdated proposals.
3. Approve or reject, with a reason. Use the reason to say what the recommendation missed.
4. **Nothing happens by itself.** If approved, a person carries it out.

Reject it when the kitchen knows something the records do not. That is the expected use, not a failure.

## 8. Reporting an incident

Write down every failure, wrong figure, confusing answer or delay, however small. Keep the list with the manager:

| Field | Example |
|---|---|
| Date and time | 12 January, 19:40 |
| Who noticed, and their role | Shift manager |
| Page or question | AI Manager: "can we take ten more biryanis?" |
| What happened | Said there was enough rice; the shelf was empty |
| What was expected | A warning |
| Effect on service | Two orders delayed |
| What was done | Switched to paper for rice dishes, recounted |

Stop using the system for orders and go to paper at once if stock or orders are visibly wrong, if anyone sees another restaurant's data, or if it slows down service. Tell the person who
runs the system the same day. Do not include passwords or customer details in the report.

## 9. Pilot metrics

Agree the list and the dates before the pilot starts. Compare the weeks of recording only with the weeks of using recommendations, and say what else changed: holidays, menu, staff. Four weeks
in one restaurant can show that something works in practice. They cannot prove that it caused an improvement.

[pilot_metrics.sql](pilot_metrics.sql) calculates the rows marked *query* for one restaurant and period.

| Metric | Calculation | Records needed | Source |
|---|---|---|---|
| Order completion rate | Completed ÷ all orders received | Every order entered, cancelled ones included | query |
| Waiting before start, mean and 90th percentile | Start − received | "Preparing" pressed on time | query |
| Actual preparation time | Completed − start | Both buttons pressed on time | query |
| Stockout frequency | Orders blocked for a resource per day, from alerts. Open each alert to separate stock from station slots | Monitoring switched on; correct stock | query, then by hand |
| Forecast accuracy | Mean of \|forecast − units sold\|, and that total ÷ units sold | The forecast noted each morning before opening (it is not stored), and complete sales that day | by hand |
| Staff utilization | Not measurable: attendance and who did the work are not recorded. Station use can be seen in a replay of the day | – | – |
| Recommendation acceptance | Approved ÷ (approved + rejected). Also count proposals nobody reviewed | Reviews done in Operations Center | query |
| Human overrides | Approved recommendations that were not followed, or were changed. The system does not see this | A note in the incident list | by hand |
| Application failures | Requests with status 500 or more ÷ all requests, and minutes unavailable | Server log kept for the whole pilot; incident list | log |
| Latency | Median and 95th percentile of the milliseconds on each `request` line | Server log | log |

Report the number of records beside every figure, and how many orders had no usable times. A metric with few records is reported as "not enough data".

## 10. Limits and fallback

- Recommendations come from a simulation that uses the menu's preparation times. Until enough real times exist, how well they fit this kitchen is unknown.
- The forecast is usually an average of past days. In the tests on public sales data it missed by about 47% of sales, and it always underestimated busy days.
- Staffing is a headcount. Skills, breaks and attendance are not known to the system.
- Waste, deliveries and stock are only as good as what people enter.
- The AI Manager answers from records and may misread a question. Open the evidence before acting on an answer.
- It must never be used for food safety, allergens, pay or judging individual staff.

| If this fails | Then |
|---|---|
| Language model | Keep working. The AI Manager answers from rules; document search is off |
| Monitoring worker | Keep working. Check stock and blocked orders by hand |
| Database, API or network | Write orders on numbered paper tickets with the times received, started and finished. Afterwards import them as past orders, then correct the stock by hand |
