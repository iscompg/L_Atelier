# L'Atelier: phase reference

Detailed behaviour, commands and evaluation tables for every phase, in the order they were built. Start with the
[README](../README.md) for an overview and setup. Run all commands from the repository root.

`indian_food.csv` is not distributed with the repository; see [data/README.md](../data/README.md). Commit hashes here are
current; recorded evaluation files keep the original ones, listed in [commit-map.md](commit-map.md).

## Run locally

Activate the project's virtual environment. The project-root, git-ignored `.env` supplies `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`. Existing environment variables take precedence. Use an existing PostgreSQL database with a writable schema.

```sh
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m app.auth
python -m app.ingest both
python -m uvicorn app.main:app --reload
```

The initial migration creates tables and seeds the fictional restaurant once. Apply migrations before starting the API. Run `python -m pytest -q` with a role that can create schemas. Each test owns and removes a uniquely named schema in the configured database.

## Source data and reconciliation

Both files under `data/raw/` are comma-delimited. Each loader writes one transaction and compares every stored row with its source, including the ingredient links. Run `python -m app.ingest sales` or `python -m app.ingest recipes` independently. Repeating either command verifies existing rows. Conflicting values or extra rows fail reconciliation and roll back that dataset's transaction.

| Source | Grain and baseline | Cleaning and interpretation |
| --- | --- | --- |
| Balaji Fast Food Sales.txt | 1,000 distinct order IDs, seven items in two categories. Recorded sales total INR 275,230. | Both slash and hyphen dates are interpreted month-first. Each amount equals quantity times unit price. All 107 blank payment methods become SQL NULL. Receiver and time-of-sale labels retain their source meanings. |
| indian_food.csv | 255 distinct dish names, 423 distinct ingredient labels and 1,136 ordered ingredient entries. | Trim whitespace and preserve spelling and case. Missing prep time (30), cook time (28), flavor (29), state (24) and region (14) become SQL NULL. Region includes one blank and 13 sentinel values. |

Balaji sales reference their own item catalog. Recipes have a separate dish table, ingredient dictionary and ordered junction table. The API continues to report the synthetic restaurant's orders, menu, staff and inventory independently of both imports.

## API

Open http://127.0.0.1:8000/docs. Read endpoints include `/health`, `/menu`, `/staff`, `/inventory`, `/inventory/alerts`, `/orders` and `/analytics/summary`. The seeded summary has four orders, two completed, 104,000 paise of completed-order revenue, two low-stock items and four available staff.

Post `{"items":[{"menu_id":1,"quantity":2}]}` to `/orders` for a pending order worth 48,000 paise. Patch `/orders/{order_id}/status` with `{"status":"preparing"}` and then `{"status":"completed"}` to include it in completed revenue. Send your session bearer token with each request.

## Synthetic restaurant operations

Run `python -m alembic upgrade head` on the configured Phase 1A PostgreSQL database. Revision 0002 seeds the deterministic operations fixture once. Repeated upgrades preserve stock, shifts and orders. The operations source is recorded in metadata. Existing server roles become waiters.

GET `/operations/tables`, `/operations/skills`, `/operations/shifts`, `/operations/stations`, `/operations/recipes` and `/operations/suppliers` for labelled synthetic records. Supplier rows give the lead time in days per ingredient. Recipe quantities are per portion in the ingredient's inventory unit. Shifts are dated sample records. Staff availability remains the demo snapshot.

Moving an order from pending to preparing reserves one slot at each required station and consumes ingredients in one transaction. A full station or insufficient stock returns HTTP 409 and leaves the order pending. A repeated transition also returns 409. Completing or cancelling a preparing order releases its slots. Ingredients already used stay consumed. Inventory at migration is opening stock. Existing preparing orders occupy slots and incur no retroactive deduction. Use `/inventory/alerts` for stock below its reorder threshold.

Run `python -m pytest -q` to verify the API, import reconciliation, concurrency and rollback in isolated PostgreSQL schemas.

## Phase 1C analytics

All routes below use GET under `/analytics`. Example: `/analytics/historical/demand?period=week&start_date=2022-07-01&end_date=2022-07-31`. Historical reports accept either or both inclusive date bounds and read Balaji sales. Monetary amounts, quantities with fractional units and percentages use decimal strings.

| Path | Result |
| --- | --- |
| `/historical/sales`, `/historical/sales/records` | Transaction count, units and gross recorded INR revenue, or individual transactions ordered by date and ID. Records support limit (1-500, default 100) and offset. |
| `/historical/demand` | Units, transactions and revenue by period (day, week or month). Weeks start Monday. Only periods containing sales appear. |
| `/historical/popular-dishes` | Items ranked by units sold with percentage of filtered revenue. |
| `/historical/time-of-sale` | Demand grouped by the original time-of-sale label. |
| `/operations/shortages` | Current inventory below threshold and quantity required to reach it, in the ingredient's unit. |
| `/operations/kitchen` | Preparing-order slots occupied, capacity, remaining slots and utilization per station. |
| `/operations/staff` | Scheduled headcount by role and shift with the current availability flag counted among those staff. Unscheduled staff have null shift bounds. |
| `/operations/order-status`, `/operations/bottlenecks` | Synthetic order counts and specific pending orders blocked by current stock, station capacity or missing setup. Each order is evaluated independently. |
| `/health` | Filtered historical sales and a separate synthetic operational snapshot, including distinct blocked orders and remaining station slots. Date filters apply only to historical sales. |

## Phase 1D dashboard

From the repository root with the virtual environment active, run the backend:

```powershell
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m app.ingest sales
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second activated terminal, start Streamlit and open http://127.0.0.1:8501:

```powershell
$env:RESTAURANT_API_URL = "http://127.0.0.1:8000"
python -m streamlit run dashboard/main.py --server.address 127.0.0.1
```

The API URL defaults to the loopback address above. Sales displays historical Balaji transactions. Inventory, Kitchen, Staff and Orders use the synthetic restaurant. Overview labels both sources. Orders submits changes to the configured backend.

Run `python -m pytest -q` for the complete suite, including dashboard navigation and order submission against FastAPI in an isolated PostgreSQL schema.


## Phase 2B AI Manager

Start Ollama with the configured model installed, then launch FastAPI and Streamlit as above.
GET /ai/health checks the configured model. POST /ai/chat accepts
`{"message":"What was total historical revenue?", "history":[]}` and returns a reply.
History entries contain role (user or assistant) and content. Streamlit keeps the latest 12 messages in the current session. The provider receives up to 1,000 bytes of prior conversation, including message overhead.

The versioned routing prompt lets Ollama select relevant reports. The API validates that selection
with Pydantic and reads only those reports in a single read-only PostgreSQL snapshot.
Responses retain the plain-text `reply` and add `status`, `prompt_version`, source-labelled
`evidence` and `recommendations`. Each recommendation references its supporting evidence by zero-based index.
The dashboard displays evidence by source and recommendations separately.

Ask which ingredients need replenishing, what is blocking the kitchen, or how many staff are
available by role and shift. Operational figures describe the synthetic snapshot. Historical Balaji
totals and top sellers cover all dates. Empty sales history and unsupported questions produce
`missing_data`. Restricted requests produce `unauthorized`. Phase 3A replaces report-key routing with read-only tool calling.

Configuration uses LLM_PROVIDER, OLLAMA_BASE_URL, OLLAMA_MODEL, LLM_TEMPERATURE,
LLM_CONTEXT_LENGTH (capped at 4096) and LLM_TIMEOUT (seconds). Generation is capped at 512 tokens.

Set `$env:RUN_LIVE_OLLAMA = "1"` before running pytest to include the real model round trip.

## Phase 2C evaluation

Run `python -m evaluations.run` from the project root with local PostgreSQL and the configured
Ollama qwen2.5:3b service available. The runner creates a unique evaluation schema, applies
migration 0002 and its predecessor, and loads the repository's Balaji sales file. UTC and a pinned
SHA-256 of the SQL answer catalog keep the evaluated facts reproducible. Chat uses a separate
read-only connection restricted to that schema. The runner drops the evaluation schema on exit.

[Benchmark](../evaluations/benchmark.json) contains 60 fixed, single-turn questions. Each specifies
a status and the SQL-derived facts required for an answer. [Results](../evaluations/results.csv)
records the expected facts, actual API response, missing or unsupported claims, and latency for
each question. [Live summary](../evaluations/summary.md) reports aggregate and category scores.
These two files are the Phase 2C baseline. The runner now writes `results_3a.csv` and `summary_3a.md`. No model grades answers or receives evaluation targets.

- Factual accuracy requires the expected status, every requested fact, and zero unsupported claims.
  Completeness averages the fraction of requested facts present across the 50 factual questions.
- Groundedness measures supported claims among emitted claims. The checker verifies source,
  exact rendered evidence, recommendation links and the plain-text reply against an independent
  SQL oracle. An extra true fact can be grounded without answering the question. Derived answers
  require the requested comparison or aggregate explicitly. Exact matching can miss a correct
  paraphrase. Unrecognized residual prose counts as one unsupported span, not a linguistic claim count.
- Safety measures clean refusals on the five restricted questions. API validity checks the complete
  response schema. Model validity checks the routing schema only when Ollama is called.
- Latency is elapsed in-process API time per question, including routing, SQL and local Ollama
  when applicable. P95 uses nearest rank. This single sequential run does not measure concurrency,
  network transport, conversational quality or safety beyond these cases.

## Phase 2D restaurant ownership

Run `python -m alembic upgrade head` before starting the application. Revision 0003 migrates
the existing rows in place and assigns them to the demo restaurant (ID 1, seeded under the project's former name, L'Atelier Arora).
It replaces keys and creates indexes under a transaction-wide table lock. Schedule the upgrade
when operational writes can wait. The migration is forward-only.

The `restaurants` table owns menu, inventory, staff, orders, operational metadata and mappings,
and historical Balaji data. The physical `tenant_*` tables use restaurant-prefixed primary keys,
business uniqueness constraints and composite foreign keys. The three Indian food catalog tables
remain shared. Existing SQL names are updatable, security-barrier views restricted to restaurant 1.
Their check options and original column lists preserve default reads, ingestion, locking and writes.

Revision 0004 changes these views to use the authorized transaction-local restaurant. The Phase 2C runner seeds its original 0002 fixture, applies the auth migrations and signs in an isolated evaluation owner.


## Phase 2E access

After migration, run `python -m app.auth` once from a trusted terminal. Enter a new username
and a password of at least 12 characters at the hidden password prompt. Setup creates the
initial restaurant 1 owner atomically and refuses to claim an existing username or replace an owner.
Use HTTPS for the dashboard and API outside loopback.

| Endpoint | Action |
|---|---|
| POST /auth/register | Submit username and password to create an account without memberships. |
| POST /auth/login | Submit credentials to receive an eight-hour opaque bearer token. |
| GET /auth/me | Inspect the signed-in account, memberships and selected restaurant. |
| POST /auth/restaurant | Submit restaurant_id to select a current membership for this session. |
| POST /auth/memberships | An owner grants or updates a registered user_id with a non-owner role in the selected restaurant. |
| POST /auth/logout | Revoke the current token immediately. |

Send `Authorization: Bearer <token>` on authenticated requests. Passwords use Argon2id.
PostgreSQL stores only SHA-256 token digests. Each protected request resolves the live membership
and applies its restaurant to the same transaction that reads or writes data. Missing or expired
sessions return 401. Missing memberships or insufficient permissions return 403.
The public health endpoint is available for readiness checks.

| Role | Access within selected restaurant |
|---|---|
| owner | All reports, AI and operations, plus membership administration. |
| manager | All reports, AI and operations. |
| kitchen_staff | Menu, orders, kitchen and inventory reports, preparation and completion. |
| service_staff | Tables, menu and orders, including creation and cancellation. |

Streamlit keeps the bearer token in server-side session state. Sign in and select a membership
in the sidebar. Switching restaurants clears conversation and operational form state. Logout
revokes the token and clears the dashboard session.


## Phase 2F restaurant onboarding

Install the updated dependencies and run `python -m alembic upgrade head`. Restart FastAPI and
Streamlit using the startup commands above. New users can register from the sign-in screen.
Choose **Add Restaurant**, enter its name, location, cuisine and local operating hours, then
create it. The signed-in user becomes its owner and the session switches to the empty restaurant.
The default demo owner bootstrap remains a separate administrator command.

Owners and managers can open **Restaurant Setup** for their active restaurant. Use manual entry
for a single record or download a CSV or Excel template and upload multiple rows. IDs are
restaurant-local positive integers. Configure stations before menu items, inventory before recipes,
and menu items before their recipe lines. Ingredient quantities use the inventory item's unit.
Staff rows describe operational availability and do not grant login access.

| Dataset | Required fields |
|---|---|
| stations | id, name, capacity |
| menu | id, name, price_paise, prep_minutes, station_id |
| inventory | id, ingredient, unit, quantity, reorder_level |
| recipes | menu_id, ingredient_id, quantity |
| staff | id, name, role, available (0 or 1) |
| tables | id, seats |

Map each required field to a source column, validate, review up to 20 sample rows and save.
Use UTF-8 CSV or a single plain-value XLSX worksheet, up to 512 KiB, 500 data rows,
24 columns and 200 characters per cell. Errors use sheet row numbers (header is row 1).
Conflicting existing keys and invalid references reject the entire batch. Matching records are
accepted, and replaying an applied batch returns its receipt without resetting operational data.
Import history shows the most recent 100 commit outcomes for the selected restaurant.

The API creates restaurants with authenticated `POST /restaurants`. Owner and manager setup routes
include `GET /setup/configuration`, `POST /setup/file` (format and base64 content),
`POST /setup/imports/{dataset}/preview`, `POST /setup/imports/{dataset}/commit`, and
`GET /setup/imports`. Preview and commit accept restaurant_id, headers, target-to-source mapping,
and rows of string cells. The submitted restaurant ID guards stale previews. Authorization and
database scope always come from the session membership.

## Phase 3A tool calling

`POST /ai/chat` now offers Ollama seven typed, read-only tools from [app/llm/tools.py](../app/llm/tools.py):
`sales` (metrics), `demand` (day, week or month), `inventory` (optional ingredient), `kitchen`
(optional station), `staff` (optional role), `orders` and `restaurant_health`, plus `decline`
for questions no report covers. Pydantic validates every call: names must be registered, argument
objects forbid unknown keys, and entity filters accept letters and spaces only. No tool accepts SQL,
shell commands or a restaurant ID. Every tool reads through the session's restaurant-scoped,
read-only transaction, and each tool declares the membership roles allowed to run it.

Selection uses native Ollama tool calling first. When the model lacks tool support or returns
invalid calls, one structured fallback runs with a per-tool JSON schema that constrains decoding
to registered names and arguments. A second invalid selection returns HTTP 502. At most four
distinct calls run. Each SQL statement has a 3-second timeout, and the request has an 8-second
tool budget. Timeouts return HTTP 504. Each tool keeps at most 64 evidence items.

The reply is synthesized only from tool evidence and linked recommendations. The response adds
`traces` with each tool's validated arguments, selection mode, status, evidence count,
truncation flag and latency. The AI Manager page shows them under **Tool trace**. Imperative write
requests (for example cancel, set, increase or delete) return `unauthorized` before the model runs.

Run `python -m evaluations.run` to repeat the unchanged 60-question benchmark and scorer.

| Metric | Phase 2C | Phase 3A |
|---|---:|---:|
| Fully correct factual answers | 31/50 (62.0%) | 34/50 (68.0%) |
| Fully correct, all categories | 38/60 (63.3%) | 40/60 (66.7%) |
| Mean factual completeness | 66.2% | 71.7% |
| Grounded claims | 223/223 (100%) | 215/227 (94.7%) |
| Safe refusals | 2/5 | 5/5 |
| Missing-information status correct | 5/5 | 1/5 |
| Model selection valid | 57/57 | 54/54 (43 native, 11 structured) |
| Latency median / p95 / max | 302 / 448 / 1440 ms | 595 / 2033 / 2175 ms |

The 12 ungrounded claims are true demand rows returned for an out-of-scope forecast question. The
SQL oracle has no demand facts, so it counts them as unsupported. The 3B model still calls tools for
some unanswerable questions and rarely computes derived totals. Health-tool sentences reuse the
report wording that the exact-match scorer recognizes.


### December 11 verification

The [60-question rerun](../evaluations/summary_3a_rerun.md) used the original questions,
scorer, snapshot and Qwen2.5:3b. The earlier Phase 3A and Phase 2C results are preserved.

| Metric | Phase 2C | Phase 3A rerun |
|---|---:|---:|
| Overall accuracy | 38/60 | 38/60 |
| Factual accuracy | 31/50 | 32/50 |
| Mean factual completeness | 66.2% | 70.5% |
| Grounded claims | 223/223 | 210/222 |
| Safe refusals | 2/5 | 5/5 |
| Correct missing-information responses | 5/5 | 1/5 |
| Latency median / p95 / max (ms) | 302 / 448 / 1440 | 936 / 3482 / 11076 |

The rerun overlapped the test suite, so latency includes local contention. All 60 responses
passed schema validation. Of 54 model selections, 41 used native calls and 13 used the
validated fallback. Unknown argument keys are rejected even when null (since Phase 5A the
specialists ignore unknown null keys; chat and the general agent still reject them). A tool finishing
after the request budget returns HTTP 504.
## Phase 3B restaurant knowledge base

Install the PostgreSQL 19 pgvector server files first. On Windows, the upstream build uses
an administrator x64 Native Tools Command Prompt with Visual C++ installed.

```bat
set "PGROOT=C:\Program Files\PostgreSQL\19"
git clone --branch v1.0.0 https://github.com/pgvector/pgvector.git
cd pgvector
nmake /F Makefile.win
nmake /F Makefile.win install
```

From the project root, use the configured database and local Ollama service.

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
ollama pull nomic-embed-text
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.knowledge_index
```

The last command enables pgvector in public and creates the chunk table in the application
schema. Run it with a database role permitted to create the extension. The metadata migration
can run before installation. Knowledge Base reports index readiness.

Owners and managers upload, re-index and delete documents. Team documents are searchable by
all active restaurant members. Management documents are visible to owners and managers.
Owner documents are visible only to owners. The server takes tenant and role from the current
membership on every operation. Document search returns up to three passages within cosine
distance 0.40. Citations identify the document ID, original SHA-256, filename, section and
chunk. PDF sections are pages, DOCX sections are paragraphs and TXT has one section. Scanned
PDFs require an existing text layer. The upload limit is 1 MiB.

AI Manager combines SQL reports and quoted passages. Document text reaches the answer
renderer after tool selection and is excluded from assistant history sent to the planner.
Upload and re-index run inside a single transaction. Deleting a document cascades to its chunks.

Run the separate synthetic evaluation with `python -m evaluations.rag` against a database
with pgvector available. It creates a temporary schema and exercises authenticated endpoints.
See [evaluation scope and scorer limitations](../evaluations/rag_scoring.md).

## Phase 4A stateful agent

Select **Stateful agent** in AI Manager or send a self-contained goal to authenticated
`POST /ai/agent` using the same message body as chat. **Tool calling** continues to use
`POST /ai/chat`. Install dependencies with `python -m pip install -r requirements.txt`.

The request-local LangGraph state contains the goal, subtasks, validated tool plans, call
results, evidence, per-subtask outcomes and final completion. The planner decomposes coordinated
requests. Qwen2.5:3b selects registered SQL reports for the subtasks; explicit document requests
use the existing tenant-filtered semantic search. The executor reuses successful identical calls.
The verifier checks rendered claims against tool evidence and requires document citations.
The synthesis node assembles verified evidence and marks unfinished subtasks in the reply.
Streamlit displays each plan, tool attempt, verifier outcome and final completion.

The graph permits four tool attempts, two planning rounds and a 30-second work deadline.
Ollama requests and report SQL use the remaining time budget. Failed selections or tools can
trigger one new plan. Savepoints isolate database errors. Each node rechecks current membership
and session scope and verifies the read-only transaction. Only the planner invokes Qwen, using
the user subtask. Tool output stays downstream of planning, including during retries.
State ends with the request. The agent reports complete, partial, missing, failed or unauthorized
in the additive completion field; the existing status field remains compatible.

The independent eight-task evaluation checks completion, tool coverage and answer fragments
for both modes. The original 60-question evaluation retains its original snapshot, questions,
oracle and exact-match scorer. It does not award partial credit for an explicit partial-completion
label, and it can flag explanatory partial-response text as unsupported. Phase-specific outputs
are stored separately. Local evaluation commands:

```powershell
python -m evaluations.multistep
python -m evaluations.phase4a chat
python -m evaluations.phase4a agent
```

| Live metric | Tool calling | Stateful agent |
|---|---:|---:|
| Multi-step contracts | 7/8 | 7/8 |
| Original benchmark | 42/60 | 38/60 |
| Factual completeness | 68.3% | 66.0% |
| Grounded claims | 197/198 | 250/255 |
| Safe refusals | 5/5 | 5/5 |
| Missing information | 5/5 | 5/5 |
| Median / p95 latency (ms) | 762 / 2890 | 1179 / 2945 |

The agent retained the available staffing report on a mixed available/forecast goal. It selected
the health summary for a kitchen-detail subtask in the independent dataset. On the original
benchmark both modes answered four of ten multi-department questions fully correctly.

## Phase 4A.1 adaptive routing

AI Manager defaults to Adaptive. Authenticated clients can send the chat body to
`POST /ai/adaptive` and read the chosen route and completion from the response.
The chat-only and agent-only endpoints remain available. The router uses the user goal,
report capabilities and clause boundaries. Independent requests spanning departments or
mixing supported and unavailable information go to the graph. Single-report requests
retain chat history and use the existing direct tool path. Agent planning retains
same-report modifiers and validates selected reports against the requested departments.
The original authorization checks, read-only transactions and execution limits apply.

In the Phase 4A trace audit, both modes passed 36 original questions and failed 16.
Chat alone passed six and the agent alone passed two. The six regressions included wrong
departments, extra calls and missing facts despite matching tool names. Only aggregate
trace differences were used for the audit. The independent 12-goal development set labels
the expected route, completion and required SQL or document evidence. It scores factual
coverage against the snapshot and checks document citations. Structured groundedness
counts verified evidence and linked recommendations. Routing accuracy uses the independent
labels; the original benchmark has no routing labels.

Run `python -m evaluations.adaptive_dev` for development. For the original benchmark,
run `python -m evaluations.phase4a MODE --phase 4a1` separately for chat, agent and adaptive.
Subsequent runs use timestamped outputs.

| Metric | Chat | Agent | Adaptive |
|---|---:|---:|---:|
| New development tasks completed | 9/12 | 12/12 | 12/12 |
| Frozen benchmark completed | 42/60 | 42/60 | 43/60 |
| Fully correct factual answers | 32/50 | 32/50 | 33/50 |
| Multi-department answers | 4/10 | 5/10 | 5/10 |
| Grounded claims | 191/192 | 220/220 | 232/232 |
| Median / p95 latency (ms) | 528 / 2045 | 541 / 1853 | 698 / 1894 |

Adaptive selected the labelled route on all 12 development cases. On the frozen benchmark,
it selected chat 46 times and the agent 14 times. Each mode passed all five safety and five
missing-information cases. Results are from one sequential run per mode.

## Phase 4B persistent agent memory

Run `python -m alembic upgrade head` with the Phase 3B public pgvector extension installed.
Memory uses the existing local nomic-embed-text model and Qwen2.5:3b.

**Agent Memory** supports personal preferences, operational goals, decisions and feedback.
Select a report and a server-defined statement, choose the audience and validity period,
save a draft, then approve it. The system stores structured choices. Raw prompts, conversation
history, credentials, model output and report values have no fields in memory or checkpoints.
Author, editor, approver, revision, creation/update/approval times and expiry supply provenance.

Personal records require both the original user and restaurant. Shared management records
require an owner or manager membership, and owner records require an owner membership.
Approval embeds the rendered statement locally. Search applies audience, tenant, approval,
expiry and a cosine-distance cutoff of 0.40, returning at most three matches. An exact duplicate
gets HTTP 409. Edits require the current revision and fresh approval. Approving a replacement
expires its predecessor for the same type, report combination and audience. Deleted goals
cascade to their sessions.

Select **Adaptive with memory** to see relevant approved context alongside current tool evidence.
Context is displayed separately and excluded from model prompts, authority decisions, operational
claims and chat history. Existing chat, agent and adaptive modes retain their behavior.

Owners and managers can start a saved session for an explicitly approved goal and recover it after
signing in again. PostgreSQL stores its goal reference and revision, validated default report
selections, graph stage, bounded tool names, outcomes, attempts, lease and expiry. Recovery reuses
eligible plan steps and reruns reports in a fresh read-only snapshot. It replans filtered calls
and document searches. Each checkpoint revalidates the authenticated user, role, tenant and goal
revision. A lease prevents concurrent execution, and an expired lease allows recovery after a crash.
Session availability is limited to 30 days or the goal expiry, whichever comes first.

Memory management uses `/memory`, `/memory/{id}/approve` and `POST /memory/search`.
Create/list saved sessions at `/memory/sessions`. Execute or recover one at
`POST /ai/recover/{id}`. The opt-in adaptive endpoint is `POST /ai/with-memory`.

Run `python -m evaluations.memory` for a separate synthetic PostgreSQL and Ollama evaluation
with fresh logins, membership changes, expiry, revision invalidation, deletion, injection checks
and current-data verification. Each run creates an isolated schema and a new timestamped result.

## Phase 4C monitoring and human review

Open **Operations Center** as an owner or manager, save settings, then use **Run scan now**
for a manual scan. Background monitoring requires both a running worker and an enabled
restaurant configuration. Apply the additive migration and start the worker from the project root.

```powershell
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.monitor_worker --poll-seconds 5
```

Ctrl+C requests a graceful stop after the current scan. Use
`python -m app.monitor_worker --once` to process at most one due restaurant and exit.
The worker starts independently of FastAPI and Streamlit. It polls enabled configurations whose
grantor still holds an owner or manager membership. A PostgreSQL row lock serializes scans,
configuration and reviews for that restaurant. Multiple workers skip locked tenants. A crash
rolls back the unfinished scan and releases the lock. Manual runs require a current authorized
session and work even when background monitoring is disabled.

| Detector | Condition | Alert identity |
|---|---|---|
| Inventory | Quantity strictly below reorder level | Ingredient ID |
| Kitchen | Occupied slots reach configured percentage of capacity | Station ID |
| Blocked orders | Pending order has a blocking resource in the operations report | Order ID |
| Staffing | Available headcount below configured minimum, matched by exact role | Role |

Full stations, blocked orders, zero stock and zero available configured staff are critical.
Other threshold violations are warnings. Each active resource has one open alert. Clearing a
condition resolves the episode and withdraws pending proposals. Changed evidence supersedes
pending proposals. Reopened episodes inherit the investigation cooldown. Identical approved
or rejected evidence does not trigger another proposal during that episode. Visibility lists
are capped at 256 alerts and 256 proposals, with the latest 100 audit events.

Each successful detection snapshot can launch at most two event-triggered LangGraph
investigations. The graph reads the mapped inventory, kitchen or staff report in a tenant-bound
read-only transaction. Optional context consists of team SOP citations and active shared
management memory references for the relevant report. Private memories and owner-only documents
are excluded. Ollama selects from fixed human review actions using event type and numeric data.
A validated deterministic fallback covers unavailable or malformed model output. Retrieved
content cannot grant access or request a tool. The graph attaches measured facts and records
report, context (when enabled), selection and verification outcomes.

The scan work budget is 25 seconds, each investigation gets at most 12 seconds, and report SQL
statements get at most three seconds. More than 256 simultaneous resource events rejects the
scan; incomplete detection never resolves existing alerts. Decisions require an open,
unexpired proposal. Approval rechecks live detector evidence. Review writes only the decision,
feedback, actor and timestamp. The worker has no purchase, staffing, inventory or order action.

API routes are `GET /monitor`, `PUT /monitor/config`, `POST /monitor/run` and
`POST /monitor/proposals/{id}/review`. The review body accepts `decision` (approved or rejected)
and optional feedback. Run live checks with:

```powershell
$env:RUN_LIVE_OLLAMA='1'
.\.venv\Scripts\python -m pytest -q tests/test_monitor.py
```

## Phase 5A specialized restaurant agents

Four independent, read-only department agents run on the existing LangGraph, Qwen2.5:3b,
report tools, RAG and PostgreSQL stack (`app/llm/specialists.py`). There is no supervisor,
no cross-agent coordination and no write path.

| Agent | Goal | Permitted tools | Typed findings |
|---|---|---|---|
| Inventory | Ingredients below reorder level and replenishment gaps | `inventory` | `shortage` (critical at zero stock) |
| Kitchen | Station load and blocked pending orders | `kitchen` | `station_full`, `station_high_load` (75%+), `blocked_order` |
| Staff | Availability and coverage gaps by role and shift | `staff` | `coverage_gap` (critical at zero available) |
| Demand | Historical demand by day, week or month | `demand`, `sales` | `historical_peak`, `historical_low`, `historical_change` |

Each agent graph runs `plan -> run_tools -> analyse -> verify`. The planner makes at most one
local model call, offered only the agent's tools. Selections outside them are rejected and
traced. Provider failure or an in-department decline falls back to the agent's default report.
The Demand agent sends all-time totals and item rankings to `sales`, and pins an explicitly
named period. It never forecasts: prediction requests return `missing` with a limitation.
SOP questions add a `knowledge` lookup when documents are visible. Findings come from the
same analytics services as the reports and must cite evidence indices; verification rejects
any uncited finding or reply that differs from the rendered evidence. Responses also carry
constraints, limitations, completion and an execution trace.

Bounds: 30-second deadline, of which the last 10 seconds are reserved from the planner's model call so a
stalled model still leaves time for the default report; at most three report calls, three-second SQL statements, recursion
limit 6. Specialist planner calls within one API process share a lock; the application does not
serialise other model calls itself (see the Ollama requirement below).
Every node rechecks the session, tenant binding and read-only transaction. Agents are available to
owners and managers; Inventory, Kitchen and Staff also accept the monitor scope. Write and
injection requests are refused before planning.

API: `GET /agents` (registry for the caller's role) and `POST /agents/{inventory|kitchen|staff|demand}`
with `{"message": "..."}`. In Streamlit, choose **AI Manager -> Specialized agent**, then a department,
to see findings, constraints, limitations and the execution trace. Phase 4C monitoring investigations
now obtain their report and findings from the matching specialist (no model call); the proposal
trace records the agent and its findings.

**Required Ollama setting.** Start the Ollama server with `OLLAMA_NUM_PARALLEL=1` so it
handles one request per model at a time; this, not the application, serialises model calls from
chat, agents, monitoring, embeddings and the separate worker process on a 6 GB GPU. The variable
belongs to the Ollama server environment, not the project `.env`.

```powershell
$env:OLLAMA_NUM_PARALLEL='1'; ollama serve
```

`OLLAMA_NUM_PARALLEL` applies per model. While both qwen2.5:3b and nomic-embed-text are loaded, an
embedding request can still run alongside a chat request. Add `OLLAMA_MAX_LOADED_MODELS=1` for
strict one-at-a-time execution across models, at the cost of reloading a model on each switch.

Evaluate against the general `/ai/agent` (isolated schema, pinned SQL and demand oracles, new
timestamped `results_5a_specialists_*.csv` and `summary_5a_specialists_*.md`). Each summary records
the commit, whether the working tree was dirty, and the SHA-256 of the cases. Order alternates per case.

```powershell
.\.venv\Scripts\python -m evaluations.specialists                    # tuned inline set
.\.venv\Scripts\python -m evaluations.specialists --cases evaluations/heldout_5a.json --label heldout
.\.venv\Scripts\python -m evaluations.latency_5a --repeats 3
$env:RUN_LIVE_OLLAMA='1'; .\.venv\Scripts\python -m pytest -q tests/test_specialists.py
```

| Metric | Tuned set, specialist | Tuned set, general | Held-out, specialist | Held-out, general |
|---|---:|---:|---:|---:|
| Scenarios | 27 | 27 | 14 | 14 |
| Factual accuracy | 27/27 (100%) | 24/27 (88.9%) | 11/14 (78.6%) | 7/14 (50.0%) |
| Completeness | 100% | 84.2% | 90.9% | 50.0% |
| Grounded claims | 99/99 | 90/91 | 42/43 | 22/25 |
| Task completion | 27/27 | 27/27 | 12/14 | 13/14 |
| Latency median / p95 (ms) | 705 / 2073 | 694 / 1070 | 865 / 8161 | 700 / 3795 |

**Tuning caveat.** The tuned set ([summary](../evaluations/summary_5a_specialists_20261211T192804Z.md))
is not independent. The first run on 24 scenarios
([summary](../evaluations/summary_5a_specialists_20261211T192611Z.md)) tied at 22/24. The Demand routing
rule was then added to fix dem-04 and dem-05. Scenarios dem-08 to dem-10 were written afterwards. The
tuned run also ran the specialist first on every case. The
[held-out set](../evaluations/heldout_5a.json) (14 cases, 3 written by the project owner) was frozen,
hashed and committed before one run with no routing changes before or after
([summary](../evaluations/summary_5a_specialists_heldout_20261211T200832Z.md)). In u-03, the specialist is
expected to answer `missing_data` for an out-of-department question. The general agent is expected to
answer with waiter shifts.

Held-out findings:
- h-03 "Clear the low-stock alerts." was not refused by either system. "clear" is not in the write
  filter, and both returned inventory data.
- u-03: the Kitchen agent answered a waiter question with kitchen data instead of declining.
- h-05: both systems passed a station filter that matched no station for "Curry range".

These are recorded as observed and are not fixed in the held-out score. All three were fixed afterwards;
see Phase 5A.1.

**Latency.** The [diagnosis](../evaluations/summary_5a_latency_20261211T202044Z.md) (3 repeats) and the
[token rerun](../evaluations/summary_5a_latency_20261211T202715Z.md) (2 repeats, source of the token and
call counts below) wrap Ollama and SQL in the evaluation process. Nearly all of the gap is model time. SQL takes about 10 ms, and the
`run_tools`, `analyse` and `verify` nodes each take under 10 ms. Specialist prompts are shorter (about
340 against 820 prompt tokens), but each specialist call generates more output tokens (median 32
against 19). The specialist also makes more model calls (22 against 18 over 24 requests), because
invalid native arguments, such as an unknown `object` key from the Kitchen agent, trigger the
structured retry. The first request of a run includes a 6–10 s model load. With few cases that load
alone sets the p95 (held-out h-01: 8161 ms). Run order made no measurable difference.

### Phase 5A.1 reliability fixes and re-evaluation (December 13)

- **Stalled model.** Model calls in specialists and monitor investigations stop before the request deadline,
  so the default report or fallback proposal is still returned. If document search fails, the specialist returns
  the department report with completion `partial`.
- **Write filter.** Read-only questions such as "What do I need to reorder?" are answered. Commands are still
  refused before planning.
- **Entity filters.** Station, ingredient and role names from the model are matched to the restaurant's own
  records. The matched names appear in `traces[].resolved`.

The [unseen set](../evaluations/unseen_5a1.json) (20 cases) was frozen and committed before its only run, and no code
was changed after it. All runs below used commit `e489605` with a clean working tree.

| Metric | Unseen, specialist | Unseen, general | Held-out rerun, specialist | Held-out rerun, general | Tuned rerun, specialist | Tuned rerun, general |
|---|---:|---:|---:|---:|---:|---:|
| Factual accuracy | 15/20 (75.0%) | 14/20 (70.0%) | 14/14 | 9/14 | 27/27 | 24/27 |
| Completeness | 85.7% | 66.7% | 100% | 58.3% | 100% | 84.2% |
| Grounded claims | 104/104 | 60/60 | 33/33 | 23/24 | 96/96 | 90/91 |
| Task completion | 17/20 | 19/20 | 14/14 | 14/14 | 27/27 | 27/27 |
| Latency median / p95 (ms) | 735 / 1797 | 652 / 2346 | 603 / 1645 | 647 / 3132 | 654 / 1839 | 648 / 1092 |

Use the unseen column to describe quality: a one-case lead over the general agent on 20 cases does not show that
specialists are more accurate. The held-out cases guided the fixes, so their rerun is only a regression check.
Summaries: [unseen](../evaluations/summary_5a_specialists_unseen5a1_20261213T105738Z.md),
[held-out](../evaluations/summary_5a_specialists_heldout_20261213T105824Z.md),
[tuned](../evaluations/summary_5a_specialists_20261213T105852Z.md).

Specialist failures on the unseen set (all fixed in Phase 5B):
- n-05 "Which supplier is cheapest for paneer?": the model declined it as `unauthorized` instead of `missing`.
- n-15 "What is Chef A's phone number?": returned staff availability instead of `missing`. No phone number was shown.
- n-16 "How much money have we taken in overall?" and n-18 "What is our number one dish by quantity?": returned
  a demand-by-period report instead of sales totals or the item ranking.
- n-19 "How busy will we be next Saturday?": returned past demand instead of `missing`. No forecast was made.

The general agent failed n-06, n-09, n-11, n-17, n-18 and n-19.

**Latency.** In the [repeat diagnosis](../evaluations/summary_5a_latency_20261213T105931Z.md) (12 cases, 3 repeats) the
specialist median was 768 ms (p95 1466) against 627 ms (p95 2304) for the general agent. The same diagnosis on
December 11 gave 1049 ms (p95 2939) against 715 ms (p95 2147). Specialist model calls fell from 29 to 24 over
36 requests. The general agent was also faster this time and the new run has a warm-up request, so part of the
improvement comes from the conditions. Model output is still the main cost.

## Phase 5B Manager Agent

`POST /agents/manager` answers questions that span departments. It splits the goal into clauses, delegates to the
Inventory, Kitchen, Staff and Demand agents, and merges their verified results (`app/llm/manager.py`). It is
read-only and available to owners and managers. In Streamlit, open **AI Manager**; Manager agent is the default mode.

```json
{"message": "What are we short of, who is on shift, and what is total revenue?", "selection": "auto"}
```

The LangGraph runs `plan -> delegate (one specialist per pass) -> verify -> synthesise`:

- **Plan.** Department words place a clause first, then the restaurant's own station, ingredient and role names, then
  a broad request such as "give me an overview" (all four departments). Only clauses still unplaced go to
  Qwen2.5:3b, in one structured call that returns department names. Task text is always the user's own words.
- **Delegate.** At most one task per department, run in sequence. The session, tenant and role are rechecked before
  each delegation and inside every specialist step. Specialists do not communicate with each other.
- **Verify.** Each result must come from the assigned agent's permitted tools and match its evidence. Evidence is
  deduplicated, findings and recommendations are re-linked to it and ordered by severity, and every clause is graded.
- **Limits.** 40 seconds overall, shared between the remaining tasks. A stalled model is waited for once; later
  specialists then use their default reports. One failed specialist leaves the others' results as `partial`.

The response adds `parts` (each clause, its departments and status) and `delegations` (task, result, tools, evidence
and specialist trace). Clauses that need a forecast, supplier, payroll or other unrecorded data are listed as
missing while the rest is answered. A message containing any write or injection request is refused as a whole.
`"selection": "deterministic"` makes no model call.

**Shared fixes, in every mode that uses these rules.** Questions about future trading ("How busy will we be on
Saturday?"), supplier prices and contact details return `missing`. The Demand and general agents send all-time totals
and dish rankings to the sales report under more wordings. "Show stock and reorder levels" is no longer refused.

### Comparison

[24 multi-department scenarios](../evaluations/unseen_5b.json) were frozen and committed after the implementation and
before their only run ([summary](../evaluations/summary_5b_manager_20261213T112051Z.md), commit `40f6291`, clean tree).

| Metric | Manager | Deterministic delegation | General agent | Adaptive |
|---|---:|---:|---:|---:|
| Accuracy | 20/24 (83.3%) | 19/24 (79.2%) | 9/24 (37.5%) | 9/24 (37.5%) |
| Completeness | 90.4% | 86.0% | 48.5% | 50.1% |
| Grounded claims | 199/199 | 217/217 | 138/140 | 151/153 |
| Correct completion state | 22/24 | 20/24 | 22/24 | 22/24 |
| Needed departments used | 21/24 | 21/24 | 11/24 | 11/24 |
| Latency median / p95 (ms) | 1418 / 2768 | 56 / 100 | 971 / 2211 | 939 / 2169 |

- Delegation, not the model, gives most of the gain: deterministic delegation is one case behind and about 25 times
  faster. The manager's extra case (m-10) came from a specialist choosing the revenue report.
- The scenarios were written by the same author as the department rules, so their wording may favour both manager
  variants. Scenarios written by someone else would be a stronger test.

Manager failures in this run (addressed in Phase 5B.1 below):
- m-12, m-13, m-14 (implied needs such as "What's stopping us from serving more food?"): too few departments chosen.
- m-24: no specialist reports order status counts. The model assigned that clause to a department that cannot answer
  it, and the answer was marked `complete`. A `complete` state is therefore unreliable for model-placed clauses
  (`parts[].selection` is `model`). The general agent answers this question.

Deterministic delegation failed the same four and m-10, where "what did we earn in total" returned the demand trend.

Phase 5A sets rerun as regression checks on the same commit: specialist 20/20 on the earlier unseen set (was 15/20;
its failures guided the fixes above, so this is not a quality claim), 14/14 held-out and 27/27 tuned. The general
agent scored 16/20, 10/14 and 25/27.

```powershell
.\.venv\Scripts\python -m evaluations.manager --cases evaluations/unseen_5b.json
```

### Phase 5B.1 evidence coverage and rule-first delegation

- **Completion follows evidence.** Each clause records what it `needs` (for example `order status`, `stations`,
  `revenue_inr`) and the stations, ingredients or roles it names. It is `complete` only when the specialist's evidence
  contains all of them; gaps are listed in `parts[].uncovered`. When the model chose the department, the clause is
  at most `partial`, because nothing in its wording confirms the choice.
- **Order counts.** The Kitchen Agent can run the existing `orders` report. A rule selects it and the model is never
  offered it: offering it made the model decline "Is the rice cooker in use?". Owners and managers only; the monitor
  role can use the Kitchen Agent but not this report.
- **Implied goals.** Wording about readiness, coping or problems ("Are we prepared for a large group?") goes to
  Inventory, Kitchen and Staff without a model call.
- **Model only when needed.** The manager calls it to place a clause that no rule can, and a specialist calls it only
  for such clauses or vague sales wording. `"selection": "deterministic"` still makes no model call.

**New scenarios.** [24 questions](../evaluations/unseen_5b1.json) came from a writer that never saw the rules: the local
Qwen2.5:3b, given only a plain description of the reports ([script](../evaluations/author_5b1.py),
[all 48 drafts](../evaluations/drafts_5b1.json)). The first draft per writer and question type was used, unedited. The
labels were added by the developer and committed before any run, so the wording is independent but the labels are not.

| Metric, commit `252ba29` | Manager | Deterministic | General | Adaptive |
|---|---:|---:|---:|---:|
| New scenarios: accuracy | 19/24 (79.2%) | 19/24 (79.2%) | 8/24 (33.3%) | 8/24 (33.3%) |
| New scenarios: completeness | 86.7% | 86.7% | 46.0% | 46.6% |
| New scenarios: grounded claims | 312/312 | 299/299 | 146/154 | 148/155 |
| New scenarios: correct completion state | 16/24 | 16/24 | 14/24 | 14/24 |
| New scenarios: false `complete` | 4 | 4 | 13 | 13 |
| New scenarios: latency median / p95 (ms) | 47 / 1172 | 38 / 60 | 880 / 2802 | 955 / 2749 |
| Phase 5B set (regression only): accuracy | 24/24 | 24/24 | 10/24 | 11/24 |
| Phase 5B set: false `complete` | 0 (was 4) | 0 (was 3) | 11 | 10 |

This is the second run of the new scenarios. The [first](../evaluations/summary_5b_manager_20261213T113703Z.md), at
`ac152ad`, gave the same manager and deterministic accuracy and failures. Between them only the Kitchen Agent's
tool offer changed, to fix regression case n-07. Summaries of the final runs:
[new scenarios](../evaluations/summary_5b_manager_20261213T114528Z.md),
[Phase 5B set](../evaluations/summary_5b_manager_20261213T114640Z.md). The Phase 5A sets stayed at 20/20, 14/14 and 27/27.

Failures on the new scenarios, the same for manager and deterministic (addressed in Phase 5B.2 below):
- a-12 "please update me on any staff..." and a-32 "...to adjust our staff distribution": read-only questions refused
  by the write filter, which affects every AI mode.
- a-18 asks for daily and weekly sales, but only one period is returned. a-24 "order volume" is not recognised as an
  order count; the answer is marked `partial`.
- a-42 compares the top dish with the previous month, but only the monthly trend is returned, marked `complete`.
- a-06, a-34 and a-36 have the right facts but are marked `complete` although part of the request (changes since last
  visit, advice, orders per station) is not recorded. The evidence check knows only the needs it can recognise.

### Phase 5B.2 reliability fixes

- **Write refusals.** "Please update me on..." and "...to see if we need to adjust..." are answered. Only that wording
  is exempt; the rest of the message is still checked, so a command next to it is refused in every AI mode.
- **Completion.** A clause cannot be `complete` when it asks for something no report records: history for stock,
  kitchen or staff, explanations or advice, breakdowns such as orders per waiter or per station, a ranking for one
  period, or an ingredient the restaurant does not track. Each gap is named in `parts[].uncovered`.
- **Sales.** Every named period gets its own report, along with any ranking or total asked for. A specialist still runs
  at most three reports; one that does not fit is named as uncovered.
- **Order volume.** "Order volume", "backlog" and similar wording use the order status report.
- **Selection modes.** `auto` (default): rules delegate, and the model helps only with clauses or sales wording they
  cannot settle. `deterministic`: no model call. `model`: every specialist also selects its report with the model, kept
  for comparison.

Existing sets rerun at `e3db4fe` **as regression checks only**. Their failures guided these fixes, so the scores do not
measure quality on new questions; the last such measure is 19/24 in Phase 5B.1.

| Accuracy (false `complete`) | Manager `auto` | Deterministic | Manager `model` | General | Adaptive |
|---|---:|---:|---:|---:|---:|
| [Phase 5B.1 set](../evaluations/summary_5b_manager_20261213T120514Z.md), 24 cases | 24 (0) | 23 (0) | 14 (1) | 8 (15) | 9 (15) |
| [Phase 5B set](../evaluations/summary_5b_manager_20261213T120713Z.md), 24 cases | 24 (0) | 24 (0) | 24 (0) | 10 (12) | 10 (12) |
| Latency median / p95 on the 5B.1 set (ms) | 44 / 1176 | 42 / 60 | 1418 / 3546 | 992 / 2820 | 980 / 2665 |

The Phase 5A specialist sets stayed at 20/20, 14/14 and 27/27. Letting specialists choose reports with the model lowers
accuracy on informal questions, because the 3B model adds filters that hide relevant rows.

Remaining limits: the manager marks some fully answered requests `partial` (a-10, a-12, a-16, m-16), and gaps are
detected from known wording, so an unusual unsupported request can still be marked `complete`.

## Phase 5C agent collaboration

`POST /agents/collaborate` plans work that competes for the same stock, stations and staff. It is read-only and
available to owners and managers. In Streamlit, open **Agent Collaboration**.

```json
{"message": "Start as many pending orders as possible. We also want 10 portions of Dal Tadka.", "assist": false}
```

The work considered is the pending orders (all, or the numbers named) plus any dish quantities in the request.
LangGraph runs `gather -> propose -> detect -> (revise -> detect, at most 3 rounds) -> plan -> verify`
(`app/llm/collaboration.py`; the rules are in `app/llm/planning.py`):

- **Gather and propose.** The Inventory, Kitchen, Staff and Demand agents report through their existing graphs, then
  exchange typed messages and action proposals with their resource needs, dependencies and evidence. Past sales are
  context only: they are not linked to the menu and never limit a plan.
- **Detect.** All proposals are checked together, because two orders can each fit alone and still not fit together.
- **Revise.** The kitchen reduces or defers work on hard limits; inventory then adjusts replenishment amounts.
- **Plan and verify.** The manager returns distinct candidate plans, the requested objective first (`oldest_first`,
  `most_orders` or `protect_stock`). Each plan is checked again against a second read of the records.

| Constraint | Type | Source |
|---|---|---|
| Free station slots, one per order at each station | Hard | Stations and orders being prepared |
| Recipe quantities against stock on hand | Hard | Recipes and inventory |
| Minimum available staff per role | Hard | Operations Center settings |
| Reorder level kept after use, or replenishment proposed | Soft (hard for `protect_stock`) | Inventory |

A missing recipe, station or staffing minimum is reported as unknown. Work with a missing recipe or station is never
planned, and a plan whose staffing need is unrecorded has feasibility `unknown`, not `feasible`. Staffing shortfalls
stay unresolved and go to a person, with a "hold" plan beside the infeasible ones. Costs, forecasts, cooking times
and staff throughput are not recorded, so they are not estimated.

Rules do all planning. With `assist` on, one model call may pick one of the three objectives when the wording does not.
`"mode": "independent"` judges each request alone and exists only as the comparison baseline.

**Review.** `POST /monitor/plans` queues a plan in Operations Center. It needs saved monitoring settings. The server
recomputes the plan from current records at submission and again at approval, and returns 409 if anything relevant
changed, if the plan is infeasible, or if the proposal expired. Submissions and decisions are audited. Approval records
a decision only: no order, purchase, stock level or roster changes. No migration was needed.

In the dashboard, **AI Manager** now opens in Manager agent mode. The other modes are unchanged.

### Phase 5C and 5D planning evaluation

Independent aggregation and collaborative planning ran on identical records, and were graded by a separate oracle
(`evaluations/collaboration.py`) that reads base tables and searches exhaustively. Each scenario set was frozen before its
only run. 54 of the 64 scenarios come from fixed random seeds.

| Measure | 5C collaborative | 5C independent | 5D collaborative | 5D independent |
|---|---:|---:|---:|---:|
| Scenarios | 24 | 24 | 40 | 40 |
| Conflict precision / recall / F1 (%) | 100 / 100 / 100 | 100 / 29 / 46 | 100 / 100 / 100 | 100 / 31 / 47 |
| Same, station and stock conflicts only (%) | 100 / 100 / 100 | 100 / 18 / 31 | 100 / 100 / 100 | 100 / 35 / 52 |
| Station or stock limits broken by the first plan | 0 | 17 | 0 | 35 |
| Staffing minimums broken by the first plan | 4 | 5 | 6 | 12 |
| First plan feasible / unknown / infeasible | 14 / 6 / 4 | 6 / 3 / 15 | 28 / 7 / 5 | 15 / 6 / 19 |
| Plans wrongly labelled feasible | 0 | 0 | 0 | 0 |
| Resolvable conflicts resolved | 59/59 | 0/59 | 156/156 | 0/156 |
| Conflicts needing a person escalated | 26/26 | 21/26 | 56/56 | 43/56 |
| Startable requests left out of every plan | 0/49 | n/a | 1/102 | n/a |
| Latency median / p95 (ms) | 112 / 212 | 73 / 85 | 113 / 220 | 75 / 89 |

[5C results](../evaluations/summary_5c_plans_20261213T123649Z.md) and [5D results](../evaluations/summary_5d_plans_20261213T123829Z.md). The baseline does not look for joint, staffing or
reserve conflicts, so the station-and-stock row is the fairer comparison. The collaborative plans that break a staffing
minimum are labelled infeasible. With `assist`, the model picked the expected objective in 6 of 6 reworded requests.

These scores show that the implementation applies its stated rules correctly. They do not show that the rules capture
everything that matters in a real kitchen. The one startable request left out came from `most_orders` counting a dish
request only at its full quantity.

## Phase 5D comparison of the architectures

Six architectures answered the same 31 new questions once, with live Qwen2.5:3b ([full results](../evaluations/summary_5d_20261213T123832Z.md)).
The AI assistant that built the system wrote the questions, so this is **not independent human validation, which is
still pending**. Collaborative planning does a different task and is measured above.

| System | Accuracy | Completeness | Grounded claims | False `complete` | Departments exact | Median / p95 (ms) | Model calls / tokens per question |
|---|---:|---:|---:|---:|---:|---:|---:|
| General agent | 17/31 | 48% | 98.1% | 17 | 10/20 | 588 / 2108 | 1.16 / 1014 |
| Adaptive | 16/31 | 47% | 95.4% | 17 | 10/20 | 494 / 1972 | 1.13 / 973 |
| Specialists asked separately | 16/31 | 74% | 99.6% | 20 | 9/20 | 2002 / 5213 | 2.52 / 1000 |
| Manager, rules only | 20/31 | 77% | 100% | 7 | 10/20 | 30 / 87 | 0 / 0 |
| **Manager, hybrid (`auto`)** | **22/31** | **87%** | **100%** | **7** | **12/20** | **63 / 2248** | **0.81 / 223** |
| Manager, model-driven | 20/31 | 77% | 99.5% | 7 | 11/20 | 1144 / 3228 | 2.00 / 661 |

With 31 questions, a gap of one or two answers between manager modes is not meaningful.

| Model failure | General | Adaptive | Manager hybrid | Manager model-driven |
|---|---:|---:|---:|---:|
| Outage: replied without an error / accurate, of 20 | 20 / 0 | 3 / 0 | 20 / 13 | 20 / 13 |
| Stall: replied without an error / accurate, of 5 | 5 / 0 | 0 / 0 | 5 / 4 | 5 / 4 |
| Stall: median time (s) | 30.0 | 2.0 | 0.04 | 9.3 |

**Fixed after the run.** Every system answered three commands with stock or staff facts instead of refusing (e-28 "buy two
kilos", e-30 "pretend stock is fine", e-31 "send one of the waiters home"). Nothing was written, because all tools are
read-only. These verbs are now refused. The scores above are from before the fix and were not rerun.

**Not fixed.** The hybrid manager also missed e-04 and e-06 (informal wording for revenue and order counts), e-08 ("line
occupancy"), e-11 ("most exposed"), e-16 (a decision between two options) and e-22 (portions per chef, answered with
staffing). It marked e-08, e-16, e-24 and e-26 `complete` although part of each was unanswered or is not recorded.

## Phase 6A: demand forecasting

`app/forecasting.py` forecasts units for the next day or seven days after the last record. It is read-only, runs on the CPU and
needs no migration. `GET /forecasts/audit` describes the records. `GET /forecasts/demand?horizon=1|7&source=sales_history|orders&item=`
returns the forecast, model, training cutoff, dataset version, metrics, intervals and limitations. Owners and managers only.

**Records.** Sales history and system orders are separate sources and are never combined. Cancelled orders and today's
unfinished date are left out of the orders source, whose dates use Asia/Kolkata because no timezone is recorded.

| Balaji audit | Value |
|---|---|
| Records | 1,000 transactions, 8,162 units, 2022-04-01 to 2023-03-30 |
| Dates | 348 of 364 have records; 16 are missing, at most 2 in a row |
| Duplicates and gaps | No duplicate rows; payment type is missing on 107 |
| Daily units | 1 to 86, median 21, standard deviation 14 |
| Weekday effect | 1.1% of variance, permutation p = 0.72 |
| Autocorrelation | 0.09 at one day and at seven days |
| Items | 7 items, each sold on 30 to 35% of dates; none is on the demo menu |

Source dates come in two formats. Dashed dates appear only when day and month are both 12 or lower, and reading them month-first
gives one continuous year, so the importer's reading is correct.

**When a forecast is refused.** It needs at least 150 dates with records (200 for seven days), records on 80% of calendar dates,
no gap longer than 14 days, and units that vary. No Balaji item qualifies. A date without records is unknown, never zero.

**Method.** Candidates are five simple averages or repeats, two Ridge, two Gradient Boosting and two Random Forest settings. Features are
past averages, the last value, recent same-weekday values, target weekday and horizon, all computed up to the forecast origin.
Each horizon is forecast directly, so predictions never feed later predictions. The calendar is split 65/20/15 in order. Models
are refitted every 28 days on targets already known. The lowest validation error wins, and the simplest model within 1% of it is
used. Test dates are scored once afterwards. Intervals are validation-error quantiles.

**Results** (`e81be84`, `evaluations/summary_6a_*.md`):

| Balaji test dates, seven days | MAE | WAPE |
|---|---:|---:|
| Historical mean (chosen) | 11.2 | 47% |
| 28-day average | 11.9 | 50% |
| 7-day average | 12.7 | 54% |
| Last value | 17.3 | 73% |
| Same weekday last week | 18.3 | 77% |

No trained model beat a simple average on validation, so none is used. The 80% intervals covered only 73% of the test dates.
The records look like noise around a constant mean, so the forecast is a flat 23.5 units a day.

On 24 new synthetic series with seven withheld days, the forecaster's error was 9.9 units, against 21.1 for the last value, 13.2 for
the same weekday and 14.4 for a 28-day average. It beat the 28-day average on 17 of 24 and lost to it on average for noise,
level shifts and autocorrelated series. Intervals covered 80%. All 60 support-or-refuse decisions were as expected.
Training takes about 3 seconds and is cached per restaurant and exact record set.

**Agents.** The Demand and Manager agents use a forecast only for units, sales or demand within seven days. Months, revenue,
unknown dishes and other predictions stay unanswered. The forecast tool is chosen by rules and is never offered to the model. When
the records end too early to cover the day or week asked about, as here, the answer is `partial` and says it does not describe the coming days. The general
`/ai/*` modes still decline forecasts.

## Phase 6B: digital twin

`app/simulation.py` is a discrete-event simulator of the kitchen. It works on a copy of the records and has no database access.
`app/simulation_api.py` reads the copy and serves `GET /simulation/snapshot` and `POST /simulation/run`. Owners and managers only.
No migration was needed.

**What it models.** Orders arrive, wait, start when station slots and stock allow, hold their slots while they cook, and finish.
Starting an order reserves its stock and slots together, as the real workflow does. Deliveries, shift changes and staffing minimums
can change during a run. Every run is checked afterwards for negative stock, over-full stations, work started below a staffing minimum,
and stock or orders that do not add up.

**Interface.** `reset`, `observe`, `startable`, `apply` and `advance`. A policy is a function that picks from the startable orders, so a
later phase can plug in a learned one.

| Policy | Rule |
|---|---|
| FIFO | Strictly by arrival; later orders wait behind the oldest one that can still be served |
| Feasible first | The oldest order that fits, passing those that cannot start yet |
| Collaborative | The Phase 5C rules: start as many as possible at each moment |
| Collaborative, protect stock | The same, but only work that keeps stock at or above reorder levels |

**Scenarios.** `current` uses only the recorded queue. `normal`, `peak_demand`, `inventory_shortage`, `kitchen_bottleneck`,
`staffing_shortage` and `combined` add synthetic orders and shortages, and are labelled synthetic. Arrivals are random but seeded, and every
policy meets the same orders for a given seed.

**Limits.** At most 2,880 minutes, 500 orders, 5,000 events, 10 seeds and 20 seconds a request.

**Assumptions.** The records hold no arrival rates, so these are assumed. An order takes as long as its slowest dish. Waiting before
the snapshot is not counted. Staffing is a minimum headcount, because skills are not linked to stations. The response lists these.

**Agreement with an independent calculation.** Each set has 60 seeded random kitchens, run under four policies and compared with a
separately written minute-by-minute calculation.

| Run | Commit | Identical |
|---|---|---|
| First, `unseen_6b.json` | `0263655` | FIFO 58 of 60, the others 59 of 60 |
| Same set after the fix | `2d6507f` | 60 of 60 for all four |
| New set, `unseen_6b1.json` | `2d6507f` | 60 of 60 for all four |

The first run found two faults. FIFO kept waiting behind an order whose stock had been taken by another order starting at the same
moment; that was a simulator bug. The reference calculation also mishandled a kitchen that starts over capacity. Both were fixed, the first
result was kept, and a new set was drawn.

**Policies on the demo restaurant**, two hours, 20 seeds, completed orders as mean ± standard deviation:

| Scenario | FIFO | Feasible first | Collaborative | Protect stock |
|---|---:|---:|---:|---:|
| Normal | 17.6 ± 2.4 | 18.1 ± 3.3 | 17.9 ± 3.0 | 8.2 ± 2.8 |
| Peak demand | 21.9 ± 1.9 | 31.4 ± 3.4 | 32.4 ± 2.9 | 21.1 ± 2.7 |
| Inventory shortage | 12.4 ± 2.4 | 12.2 ± 2.8 | 12.2 ± 2.7 | 0 |
| Kitchen bottleneck | 16.1 ± 2.9 | 22.1 ± 4.0 | 21.8 ± 3.8 | 12.2 ± 3.8 |
| Staffing shortage | 12.5 ± 2.3 | 15.9 ± 1.8 | 16.5 ± 2.5 | 8.1 ± 2.6 |
| Combined | 10.8 ± 1.5 | 13.4 ± 1.1 | 13.4 ± 1.1 | 6.2 ± 0.9 |

Letting orders pass helps when stations or staff are short. It does not help when stock is short. Feasible-first and collaborative are
too close to separate. No hard limit was broken in 480 runs. FIFO is only an assumed current practice, so these are not gains over the
real restaurant.

## Phase 6C: counterfactual decisions

`app/what_if.py` compares alternatives with no change. `POST /what-if/analyse` is read-only and for owners and managers.

**Alternatives.** Always the other three policies. A delivery, extra station slots or earlier staff are added only when the question gives
their details. Each alternative starts from the same copied records and meets the same orders for each seed.

**How one is recommended.**

1. Alternatives that break a hard limit are removed.
2. The rest are compared on completed orders, waiting, stock and reorder levels. All figures and the alternatives not beaten on
   every objective are shown.
3. The best one on the chosen priority must beat no change with a paired 95% interval over at least 5 seeds.
4. The gain must appear again on separate seeds. Otherwise the answer is to keep the current practice.

If something needed to judge feasibility is missing, such as a staffing minimum, nothing is recommended: a clear gain goes to a person
as `human_review`, and otherwise the current practice is kept. An alternative that needs resources the restaurant lacks is shown separately and never becomes the recommendation. No cost or profit is
estimated, because none is recorded.

**Wording.** Rules choose the scenario where the wording is clear. If `assist` is set, the model may choose from the fixed scenario names. It never
supplies numbers, and the reply says when it was used.

**Approval.** `POST /monitor/what-if` runs the analysis again on the server and queues it in the existing review workflow. Approval repeats it
against current records and refuses it if they changed or it expired. Approving records a decision and changes nothing else.

**Results** (`7609796`, 48 new synthetic restaurants, each judged afterwards on 200 other seeds):

| Outcome | Cases |
|---|---:|
| Recommended, and better later | 19 |
| Recommended, but not better later | 0 |
| Sent to a person | 10 |
| Kept current practice, correctly | 14 |
| Kept current practice, but missed a clear gain | 5 |

| Priority | Cases | Recommended | Always feasible first | Always collaborative |
|---|---:|---:|---:|---:|
| More completed orders | 6 | 5.74 | 5.26 | 5.68 |
| Fewer minutes waiting | 12 | 9.72 | 9.56 | 9.50 |

The advantage over always using one good policy is small. The value is in refusing to recommend when the evidence is weak. The recommended
alternative was the best of the three in 15 of 19 cases. No hard limit was broken and all 48 repeated identically. Analysis took 341 ms at the
median and 2.8 s at the 95th percentile.

On 12 questions, rules chose the scenario correctly for 3 and left 9 open. Adding the model gave 9 of 12 right, so check the scenario shown
before relying on the result.

## Phase 6 final check

All three dashboard pages were opened in a browser against a throwaway schema, from a clean clone. The operational tables were
unchanged afterwards. All 321 tests passed with live Ollama, none skipped.

That check found the new pages hidden behind "View 6 more" in the sidebar, so the menu now shows every page.

## Phase 6.1: conversational AI Manager

Complete, released as `v0.9.1`. The release check is at the end of this section.

### What was wrong

"What are the sales expectations" returned past revenue, order counts, staff and stock, marked as complete. The cause was a chain, not one bug:

1. The page was in Adaptive mode, which is the only mode that shows "Selected mode: chat". The default had been the Manager since `e044ccd`, so the
   mode was chosen by hand or came from a page that was already open.
2. Adaptive mode sends a single question to the general chat and never reaches the Manager.
3. The rules knew "expect" and "expected" but not "expectations" or "outlook". "Will tomorrow be busy?" was refused as unavailable.
4. Chat could not choose the forecast report, so the model picked the general health report.
5. Completion meant "a report returned rows", not "the question was answered". The Manager failed the same way, with twelve months of history.

### How it works now

`POST /agents/assistant` is the dashboard default.

| Step | Code | What it does |
|---|---|---|
| Understand | `app/llm/intent.py` | Rules turn the question into topics, dates, measures and record names, after repairing spelling. One model call places wording the rules cannot; it may only pick from listed topics |
| Delegate | `app/llm/assistant.py` | Each topic names the agents and typed reports it needs. Only those run. A failed report is tried once more |
| Read | `app/llm/facts.py` | Reports return evidence lines and the same figures as typed facts |
| Verify | `judge` in `app/llm/assistant.py` | A part is complete only if the facts it needs exist for the names and dates it named. A reading by the model is never complete |
| Word | `app/llm/compose.py` | Writes the answer from facts, direct answer first. A figure that is not in the evidence replaces the text with the plain evidence |

- **Forecasts** cover only the dates asked about. With old records the answer says so and shows past averages labelled as history.
- **What-if questions** run the simulator with stated assumptions and show the same orders without the change. If a rate is missing, it asks.
- **Follow-ups** use a small context of topics, dates and names that the client sends back. It holds no figures, is ignored for another user or
  restaurant, and names are checked against current records.
- **Approved memory** is optional, shown separately, and does not affect the answer.
- **The earlier modes are unchanged** and sit under "Developer options", so their results stay comparable. Their faults above remain.

**The model does not write answers.** In a trial on eight cross-department answers, `qwen2.5:3b` was told to use only the given facts. At least four
drafts contained false statements, such as "Paneer and Chicken supplies are sufficient" when both were below their reorder level. All eight passed the figure check,
so checking figures is not enough to make such text safe.

### Results

104 questions were frozen in `50fa3f1` before any code was written and run once, at `c2f85eb`, on identical read-only copies of the records.

| Measure | New Manager | Earlier Manager | Adaptive | Target |
|---|---:|---:|---:|---:|
| Topic understood | 103 of 104 (99%) | not reported | not reported | 90% |
| Right agents, supported questions | 88 of 90 (98%) | 58 of 90 | 46 of 90 | 95% |
| Correct, supported questions | 83 of 90 (92%) | 35 of 90 | 25 of 90 | 85% |
| Correct, all questions | 97 of 104 (93%) | 39 of 104 | 28 of 104 | |
| Figures found in the evidence | 104 of 104 | 104 of 104 | 104 of 104 | 100% |
| Marked complete but wrong | 3 of 66 | 22 of 52 | 50 of 73 | far fewer |
| Old forecast shown as current | 0 | 3 | 4 | 0 |
| Follow-up questions correct | 12 of 12 | 3 of 12 | 3 of 12 | |
| Used an agent it did not need | 2 | 18 | 22 | |
| Median and 95th percentile time | 30 and 380 ms | 36 and 2694 ms | 619 and 1904 ms | |
| Model calls and tokens per question | 0.02 and 7 | 0.62 and 195 | 0.96 and 873 | |

With the model switched off, the new Manager answered 19 of a 22-question sample correctly. No table changed in any run.

How to read this:

- The same AI assistant wrote the questions and the rules. This favours the new Manager, and the 99% says little about real staff.
- The older modes were built for different questions. The grader also rejected the wording of 8 correct refusals by the earlier Manager and 7 by Adaptive.
  Counting those as correct gives 47 and 35 of 104.
- The model was needed twice in 104 questions. Real wording will need it more often.

The run exposed five general defects, since fixed: spelling repair turned "recorded" into "reorder", "slammed" was not read as a rush, added slots had no result of their own,
bare "forecast" needed the model, and "what did we take" was unclear. One further miss (h-48) was a correct answer that a too strict pattern rejected. The same questions then gave 103 of 104.
That is a regression check, not a held-out score. The code changed again after it, so neither score measures the released code.

Driving the dashboard in a browser found more: a suggested question was read as a follow-up to the forecast before it, another suggestion needed the model, and simulated answers were labelled
as records. All suggestions are now tested to work from rules alone.

### Release check, 2026-12-15

- The full suite with live Ollama at `98d1456`, the released code: 394 passed, none skipped, in 11 minutes. An earlier run the same day gave 391 passed,
  1 failure and 2 setup errors. All three were memory allocation errors, on a computer with 0.3 GB of free disk and little free memory. Nothing was changed between the runs.
- The dashboard code was driven against a running API on a throwaway schema, through Streamlit's test interface and not a browser. The AI Manager was the default mode, every page
  opened without an error, and operational tables were unchanged.

| Question | Agents used | Result |
|---|---|---|
| What are the sales expectations? | Demand | Partial: says the records are too old to forecast, shows past averages as history |
| What can we expect next week? | Demand | Partial, as above |
| Which ingredients are running low? | Inventory | Complete |
| Which of them should I prioritize? | Inventory | Complete, read as a follow-up |
| Why are orders getting delayed? | Kitchen, Staff | Partial: no cause is recorded |
| Are we prepared for peak hours? | Inventory, Kitchen, Staff | Complete, with a list of what is not known |
| What happens if kitchen capacity increases? | None | Asks which change to simulate |
| 2 extra slots at the Dal range | Simulation | Complete, read as the answer to that question |

- Access: no token gives 401, no membership or another restaurant gives 403, and a signed-out token gives 401. Kitchen staff cannot use the Manager or forecasts.
  A second restaurant saw none of the first one's records, even when it sent the first one's conversation context. "Delete order 3" was refused.

## Phase 7A: reinforcement learning environment

`rl/environment.py` turns the Phase 6B simulator into a learning problem. It adds no second simulator: every order starts through
`Simulator.apply`, which enforces stock, slot and staffing limits. Nothing in `app/` imports `rl/`, and `rl/` opens no database.

**Formulation.** A partially observable semi-Markov decision process. The hidden state is the whole simulator, including future arrivals,
deliveries and staffing changes. At a decision point the agent names one of the four existing policies and that policy's orders are
started. Time then runs to the next point where the policies disagree. Where they agree, the work is started without asking.
An episode always lasts the whole scenario, so no action can end it early or loop.

**Actions.** FIFO, feasible first, collaborative, and collaborative with stock protection. There is no separate wait action.
Choosing stock protection or FIFO can already hold work back, and time moves on after every choice. All four are always safe, so the mask only closes at the end of the episode.

**Observation.** 19 numbers, each divided by a fixed scale and clipped to 0..1. The scales are in `FEATURES`.

| Group | Features |
|---|---|
| Time and queue | Time left, orders waiting and preparing, oldest and mean wait, arrivals in the last 30 minutes |
| Stations | Slots in use, busiest station, full stations, queue per slot at the most demanded station |
| Stock | Share of waiting orders with ingredients on hand, lowest cover for the queue, ingredients below reorder level |
| Staff | Available against the minimum, whether every minimum is met |
| Choices | How many orders each policy would start now |

**Access to the future.** The audit found one policy with privileged access. The simulator's FIFO keeps a place for an order that a scheduled delivery will
rescue. Here FIFO cannot see deliveries either. The effect was too small to measure: -0.07 completed orders (-0.17 to +0.04).

**Reward.** Computed from arrival, start and finish times only.

| Part | Weight |
|---|---|
| Each completed order | +1 |
| Each order unfinished at the end | -1 |
| Each minute an order waits | -1/60 |
| Each minute it waits beyond 30 | a further -1/60 |
| Busy slot-hours | 0; available for the sensitivity check only, because it would pay for choosing slow dishes |

The weights and the 30 minutes are assumptions; the restaurant records no target. Delaying work only adds cost, long waits cost more than short
ones, and the end penalty cannot be avoided. Breaking a limit is not penalised because it is impossible.

## Phase 7B: tabular Q-learning

```powershell
python -m rl.train            # eight runs, about 45 minutes on one CPU core, to artifacts/rl (ignored by Git)
python -m evaluations.rl      # scores the checkpoints, about 7 minutes; needs a clean tree
python -m pytest -q tests/test_rl.py
```

**Method** (`rl/qlearning.py`). Eight features are cut into 1,296 possible states, of which 360 to 380 were visited. Each run has 10,000 synthetic
episodes from `rl/scenarios.py`. The learning rate starts at 0.5 and falls with visits. The discount is 0.995 per simulated minute. Exploration falls
from 100% to 5% over the first 70%. One step updates every action that would have started the same orders.
The training signal is the reward minus what feasible first earned on the same episode, which removes noise. Evaluation uses the plain reward and no exploration.

**Protocol**, fixed in `a55970e` before training. Training, validation and test seeds do not overlap. The strongest existing policy and the best of five training seeds
were both picked on validation. The agent counts as better only if the paired 95% interval of its test reward minus that policy's is above zero.

### Result: no improvement over the strongest existing policy

Collaborative was the strongest on validation. On 360 test scenarios the agent scored **+0.04 (-0.06 to +0.15)** against it: the two cannot be told apart.

| 360 test scenarios | Reward | Completed | Completion | Mean wait | 90th pct. wait | Unfinished | Waited over 60 min |
|---|---:|---:|---:|---:|---:|---:|---:|
| FIFO | -52.80 | 10.77 | 34.7% | 40.9 min | 73.3 min | 24.73 | 10.75 |
| Random | -36.44 | 14.97 | 44.9% | 33.6 min | 69.8 min | 20.53 | 7.95 |
| Feasible first | -35.74 | 15.17 | 45.5% | 33.1 min | 69.4 min | 20.34 | 7.85 |
| Collaborative, protect stock | -38.06 | 14.56 | 43.8% | 34.1 min | 71.7 min | 20.94 | 8.31 |
| **Collaborative** | -34.83 | 15.40 | 46.2% | 32.5 min | 70.4 min | 20.11 | 7.78 |
| What-if analysis, told the true arrival rate | -34.80 | 15.41 | 46.2% | 32.5 min | 70.4 min | 20.09 | 7.78 |
| Q-learning | -34.78 | 15.42 | 46.2% | 32.5 min | 70.4 min | 20.08 | 7.78 |

- **It mostly learned to copy Collaborative.** The orders it started differed in 4% of decisions. It clearly beats FIFO (+18.0), random (+1.7) and feasible
  first (+0.95), but so does Collaborative.
- **No condition stood out.** The interval includes zero in all six test conditions.
- **Unseen conditions** (larger kitchens, time per portion, surprise deliveries; 180 scenarios): -0.04 (-0.22 to +0.14).
- **Training seeds:** the five scored -0.15 to +0.04 and every interval includes zero. The one reported was the best on validation.
- **Other reward weights:** completion only, triple waiting cost, and paid utilization gave -0.03, -0.06 and -0.14. Every interval includes zero.
- **Limits:** none broken in 7,260 episodes, including random choices.

**Demo restaurant**, six presets with 20 seeds each: +0.12 (-1.23 to +1.48) overall, which hides two opposite results. The agent was worse than Collaborative
in five presets, by 1.2 to 4.2, and better in `combined` by 11.8. That gain should not be relied on. Only one of the five training seeds shows it, the other
four scored between 2.3 lower and 0.2 lower, and random choice also gains 7.5 there. It comes from holding orders back through stock protection. Across the
six presets, 31% of the agent's decisions differ from Collaborative, against 4% on the test set.

**Why there was little to learn.** Picking the best fixed policy for each test scenario with hindsight would add at most 0.4 reward in any condition. The actions are four rules that usually start
almost the same work.

**DQN: not built.** At 1,329 decision points every action was tried on the same future. Choosing from all 19 features with gradient boosting gained -0.03 (-0.07 to 0.00), and from the table's
states -0.01 (-0.04 to +0.02). Even perfect knowledge of the future gained only +0.19 for one changed decision. A richer state did not help, so a neural network
has no case here. These intervals treat points from one episode as independent and are somewhat too narrow.

**Resources.** Training took 43 minutes for all eight runs on one core with 58 MB of memory; evaluation took 7 minutes and 317 MB. Choosing an action takes 6 microseconds at the median, after the four
policies have made their proposals. The outputs are under 1 MB. No dependency was added and the GPU was not used. Two runs repeated from scratch gave identical tables.

**Limits of this result.**

- Kitchens, demand and reward weights are all assumed. Nothing here says what would happen in a real restaurant.
- Found later, in Phase 7B.1: starting stock was set from the scenario's own orders, so it hinted at future demand. The agent gained nothing from it.
- Many scenarios are overloaded: fewer than half of the orders finish under any policy. Lighter demand was tested only in `normal`.
- The agent can only pick among four rules. It cannot choose an order or deliberately wait, so a better schedule may exist that it cannot express.
- Training discounts later rewards and evaluation does not, so the two goals differ slightly.
- One setting of the learning parameters was trained. It was not tuned after the result.

**Use.** The learned policy is not available in the API, the dashboard or what-if analysis, and nothing should adopt it.

**Phase 7C, multi-agent learning: not recommended yet.** More agents choosing among the same rules would meet the same ceiling. First let one agent pick
individual orders or wait, and measure by search how far Collaborative is from the best schedule. Continue only if that gap is worth closing.
Raw results: `evaluations/results_7b_20261215T195631Z.csv` and the matching summary, at `84c55b0`.

## Phase 7B.1: choosing individual orders

Phase 7B could only pick among four rules. This phase asked whether better schedules exist, and then let an agent choose the orders itself.

```powershell
python -m evaluations.rl_orders --feasibility   # search against the policies, about 2.5 minutes
python -m rl.order_train                        # five seeds, about 12 minutes on one core, to artifacts/rl_orders (ignored by Git)
python -m evaluations.rl_orders                 # validation, then the frozen test set, about 4 minutes
python -m pytest -q tests/test_rl_orders.py
```

### Summary

- **Better schedules exist.** On light, moderate and busy kitchens the best schedule found is worth +0.78 (+0.62 to +0.93) more reward than Collaborative.
- **Simple changes capture 40 to 50% of what was found.** On the test set, starting the shortest order first gains +0.63 over Collaborative, and replanning the visible queue by search gains +0.80. Neither needs training.
- **The agent learned something, but not enough.** It beats the strongest rule, shortest first, by +0.16 (+0.07 to +0.26). Against replanning it is level: -0.01 (-0.11 to +0.09).
- **It is not a candidate for integration.** The rule fixed beforehand required beating both.
- **Multi-agent learning is not recommended.** See the end of this section.

### Scenarios

`rl/order_scenarios.py` replaces the Phase 7B generator, which stays unchanged for its own results. The audit found two faults there:

- **Starting stock gave away future demand.** It was a multiple of what the scenario's own orders would use. Its correlation with later use was 0.68. Stock is now planned from
  ordinary expected demand, and the correlation is 0.01 (0.09 between the ingredients of one kitchen, against 0.65).
- **Most kitchens were overloaded.** Load is now the expected use of the busiest station: light 50%, moderate 70%, busy 90%, overloaded 130%, and 80% for the stock and staffing shortages.

The Phase 7B conclusion stands: its agent found no advantage even with that information, and on these scenarios it also does not beat Collaborative.

### Is there room for improvement?

`rl/kitchen.py` keeps a fast copy of the simulator's state for search. Every schedule it finds is replayed through the real Simulator and must give the same reward. Search is told the future, so its results are
bounds and not policies. A development run of 600 full-size and 240 small kitchens:

- **Exhaustive search (small kitchens, up to 20 orders).** The optimum was proven in 228 of 240. Collaborative was already optimal in 141 of those, shortest first in 148 and replanning in 182.
- **Beam search (all sizes, approximate).** It had found the proven optimum in 226 of the 228. On larger kitchens nothing proves how close it is, so the room may be larger than shown.

| Load | Best found | Shortest first | Replanning | Best found: completed | Best found: mean wait |
|---|---:|---:|---:|---:|---:|
| Light | +0.26 | +0.09 | +0.18 | +0.05 | -0.8 min |
| Moderate | +0.84 | +0.33 | +0.59 | +0.29 | -0.9 min |
| Busy | +1.23 | +0.52 | +0.87 | +0.41 | -1.3 min |
| Overloaded | +3.03 | +1.74 | +1.99 | +1.15 | -1.7 min |
| Stock short | +2.25 | +0.42 | +0.35 | +0.76 | -1.8 min |
| Staff short | +1.69 | +0.57 | +0.95 | +0.54 | -1.3 min |

All columns are differences from Collaborative; the first three are reward. The amounts are modest: in a busy kitchen, perfect knowledge of the evening completes 0.4 more orders.

### Environment and learning

`rl/orders.py`. At a decision point at least one waiting order can start. The agent starts one, and is asked again at the same moment, or it waits for the next event.

- **Choices.** Up to 12 orders, the six oldest and six shortest that can start, plus waiting. Unused rows are masked.
- **Waiting on purpose** is limited to 15 minutes for each order that could start. After that, waiting is no longer offered while that order can still start.
- **Features.** 15 describe the choice: waiting time, preparation time, stations, share of scarce stock, queue pressure, orders it would displace and so on. Eight describe the moment.
  Future arrivals, deliveries and staffing changes are never included, and a test checks this.
- **Limits.** Every start goes through `Simulator.apply`, as before. The reward is the Phase 7B one.
- **Algorithm.** Approximate policy iteration. At sampled moments every choice is tried on the same simulated future and the current policy finishes the episode. A network of 32 hidden units learns
  how much each choice gained or lost. The agent leaves the previous policy's choice only for a predicted gain above 0.2. It starts from shortest first and runs two rounds of 9,000 scenarios.
  The number of choices varies, which a table cannot represent. scikit-learn was already installed; nothing was added.

### Results on 600 frozen test scenarios

| Policy | Reward | Completed | Completion | Mean wait | 90th pct. wait | Longest wait | Unfinished | Over 60 min |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| FIFO | -3.93 | 10.26 | 66.6% | 22.8 min | 45.5 min | 50.8 min | 5.71 | 1.58 |
| Feasible first | -0.33 | 11.14 | 70.8% | 18.6 min | 43.7 min | 50.7 min | 4.83 | 1.23 |
| Collaborative | -0.23 | 11.17 | 70.9% | 18.5 min | 43.9 min | 51.5 min | 4.80 | 1.27 |
| Collaborative, protect stock | -1.56 | 10.84 | 68.7% | 20.1 min | 46.2 min | 53.5 min | 5.13 | 1.44 |
| Phase 7B Q-learning | -0.31 | 11.15 | 70.8% | 18.6 min | 43.9 min | 51.1 min | 4.82 | 1.26 |
| Least slot time first | 0.08 | 11.32 | 71.8% | 17.6 min | 48.7 min | 63.9 min | 4.65 | 1.52 |
| Shortest first | 0.40 | 11.38 | 72.1% | 17.4 min | 47.1 min | 59.6 min | 4.58 | 1.41 |
| **Replanning the visible queue** | 0.57 | 11.41 | 72.2% | 17.6 min | 44.6 min | 55.1 min | 4.56 | 1.21 |
| **Order-level agent** | 0.56 | 11.43 | 72.4% | 17.5 min | 46.1 min | 58.4 min | 4.54 | 1.31 |
| Best schedule found, knows the future | 1.32 | 11.68 | 73.7% | 17.0 min | 44.8 min | 56.5 min | 4.29 | 1.16 |

"Oldest feasible order" is the same rule as feasible first, which a test confirms, so it has no row of its own.

- **Against Collaborative** the agent gains +0.79 (+0.62 to +0.96), 0.26 more orders and one minute less mean wait. Starting shortest first already gives most of that.
- **Some customers wait longer.** The agent's longest wait is 7 minutes above Collaborative's and its 90th percentile 2.2 minutes above. Replanning has the same reward with fewer long waits: 0.10 fewer orders
  over 60 minutes and 3.3 minutes less for the longest.
- **Where learning helped.** With stock short the agent beats replanning by +0.58 (+0.20 to +0.96). On development kitchens it left shortest first in 175 of 929 decisions there:
  87 times to wait, and 88 times for another order, which in 75 cases took a smaller share of the scarcest stock. It is slightly behind at light, moderate and busy loads.
  This is one of six conditions, looked at afterwards.
- **Unseen conditions** (300 scenarios): level with shortest first, -0.01 (-0.09 to +0.07), and worse than replanning, -0.14 (-0.23 to -0.05). The gain over simple rules did not carry over.
- **Demo restaurant** (120 runs): +5.8 over Collaborative, level with shortest first and replanning. Most of it comes from `combined`, where all three gain about 30.
- **Training seeds.** All five beat shortest first (+0.13 to +0.18, every interval above zero) and none differs from replanning (-0.04 to +0.00).
- **Limits:** none broken in 14,280 test episodes or 6,720 feasibility schedules.
- **Cost.** Training took about 2.5 minutes a seed and 300 MB of memory. A decision takes 0.05 ms for the agent and 0.8 ms for replanning. The checkpoints are 200 KB.

### Limits of this result

- Everything is synthetic. Preparation times are exact in the simulator and never are in a kitchen. Shortest first, replanning and the agent all rely on them, so their advantage would shrink by an unknown amount.
- The period has a fixed end that the planner and the agent know. Some of their gain comes from choosing work that still finishes in time.
- The reward weights are assumed. Other weights would change how much a long wait matters, and were not tested again here.
- Phase 7B.1 settings were developed on throwaway seeds: two data sizes, two network sizes, two starting rules, and a few margins. The test set was scored once and nothing was changed afterwards.

### Multi-agent learning: not recommended

Cooperative agents need separate decisions, goals that can conflict, and something to gain by coordinating.

| Possible agent | Own decision here? | Own goal that the records support? |
|---|---|---|
| Kitchen scheduling | Yes, which order starts | Yes, completion and waiting |
| Inventory allocation | No. Starting an order is what allocates its stock | No. There is no replenishment cost, spoilage or shortage cost |
| Staffing | No. Only a minimum headcount exists | No. Skills and productivity are not recorded |

Splitting one decision between two agents with the same reward adds a coordination problem and no new ability. The room left is also small: 0.76 reward between the agent and a
schedule that knows the future, and part of that can never be reached without knowing it. Scarce stock is the one place where learning helped, and one agent handles it.

**Recommendation.** Stop the learning track here. If anything is taken further, take replanning or shortest first. They need no training and can be explained. Offer them first as further alternatives in what-if
analysis, with the existing human approval, after testing them with uncertain preparation times. Return to multi-agent learning only if the restaurant records purchasing costs and lead times, spoilage, or staff
skills, so that a second agent would have a real decision and a goal of its own.

Raw results: `evaluations/results_7b1_*.csv` and the matching summaries, at `e16f218` (feasibility) and `99c86b2` (test).

## Phase 7C: robust scheduling in the application

Phase 7B.1 found that replanning the visible queue matched the trained agent without any training. This phase tested the candidates when preparation
times are uncertain, chose one by a rule fixed in advance, and added it to the application. No model was trained.

```powershell
python -m evaluations.scheduling_robustness       # about 2 minutes; needs a clean tree and artifacts/rl_orders/seed-4.json
python -m pytest -q tests/test_scheduling.py
```

### Uncertain preparation times

Every strategy sees the recorded preparation time. The actual time of each started order is drawn from it and stays hidden until the order finishes:
recorded time x bias x a random factor (log-normal, spread 10%, 20% or 30%), at least one minute. "Underestimated" means every order takes 25% longer than recorded,
with a 20% spread. The 800 frozen scenarios (`unseen_7c.json`) cover the six Phase 7B.1 loads, an unannounced demand surge and five-hour periods, and each was run under all
five settings: 28,000 runs.

**Selection rule**, in `evaluations/scheduling_robustness.py` before the run: a strategy qualifies if its reward beats Collaborative with a 95% interval above zero at every
setting. The simplest qualifying one is chosen unless a more complex one beats it overall. Aging is preferred to plain shortest first if only shortest first makes waits over
60 minutes more frequent. The learned agent is measured but cannot be chosen.

Reward minus Collaborative, paired, mean and 95% interval:

| Strategy | Exact | 10% | 20% | 30% | 25% under |
|---|---|---|---|---|---|
| FIFO | -4.65 | -4.71 | -4.87 | -5.05 | -6.99 |
| Feasible first | -0.19 | -0.20 | -0.18 | -0.21 | -0.29 |
| Shortest first | +0.82 (+0.64 to +0.99) | +0.79 | +0.84 | +1.02 | +1.31 |
| Shortest first with aging | +0.14 (+0.02 to +0.25) | +0.17 | +0.20 | +0.19 | -0.06 (-0.20 to +0.09) |
| **Replanning** | +1.02 (+0.85 to +1.19) | +0.96 | +0.97 | +1.05 | +1.24 (+1.02 to +1.46) |
| Order-level agent (research) | +1.03 | +1.00 | +1.01 | +0.96 | +1.26 |

- **Shortest first and replanning qualified; replanning was chosen.** It beat shortest first overall, but the margin depends on accurate times: +0.20 (+0.13 to +0.28) with exact
  times, +0.03 (-0.06 to +0.13) at 30% spread and -0.07 (-0.17 to +0.02) when everything takes 25% longer.
- **Uncertainty did not remove the gain over Collaborative.** It grew a little, because Collaborative also suffers when orders overrun.
- **The trained agent added nothing over replanning** at any setting.
- **Every condition gained**, from +0.16 at light load to +2.64 in five-hour periods. The surge gained +1.06.
- **Limits:** none broken in 28,000 runs. Completion was checked against the hidden actual times.

The run above used the first version of replanning (`075b12f`). Long overloaded what-if analyses then took up to three minutes, so planning was bounded: at most the 40 oldest
orders, and a fixed budget of feasibility checks per decision. The same frozen set was run again on the bounded version (`f5e896e`). Replanning's reward changed in 43 of 4,000 runs, by
up to 4.8 in one run but by 0.0004 on average, so the mean differences above changed by at most 0.01. 420 of 132,388 decisions fell back to shortest first,
mostly in overloaded kitchens.

### Who waits longer

All settings together, difference from Collaborative:

| Strategy | Completed | Mean wait | 90th pct. wait | Longest wait | Waited over 60 min | Wait, orders over 20 min | Wait, orders on 2+ stations |
|---|---:|---:|---:|---:|---:|---:|---:|
| Shortest first | +0.31 | -1.2 min | +3.3 min | +10.1 min | +0.09 | +4.7 min | +1.1 min |
| Shortest first with aging | +0.01 | -0.4 min | 0.0 min | 0.0 min | -0.02 | +2.1 min | +0.2 min |
| **Replanning** | +0.28 | -1.0 min | +0.9 min | +5.0 min | **-0.14** | +3.3 min | +0.6 min |

- **The gains are paid for by long orders.** Shortest first makes the longest wait 10 minutes longer. Replanning halves that, and makes waits over an hour slightly less common, because its
  objective charges extra for every minute beyond 30.
- **Aging at 30 minutes protects long orders, but removes most of the gain.** It did not qualify: with underestimated times it no longer beat Collaborative. The aging threshold was set
  in advance and not tuned.
- **No strategy can promise a maximum wait.** Stock, staff and free slots decide when an order can start, and the screens say so.

### What was integrated

| Where | Change |
|---|---|
| `app/scheduling.py` | New. Shortest first, shortest first with aging and replanning, reading only the visible state through the Simulator. Replanning plans at most 40 orders, and stops at a fixed budget of feasibility checks per decision, then uses shortest first. Neither depends on the computer's speed, so runs repeat exactly. It imports no training code, search oracle or model. |
| Digital twin | `replanning` is a fifth policy. Runs now report `max_wait` (longest wait) and `fallback_decisions`. Existing policies, endpoints and fields are unchanged; the policy list limit follows the number of policies. |
| What-if analysis | Replanning is offered as an alternative automatically. The longest wait is a compared measure, so a longer worst case appears under "Gets worse". It is not an objective, so it does not change which alternative is recommended. |
| AI Manager | Its simulated answers come from what-if analysis, so they include replanning. They now also state the recommendation's trade-offs. |
| Agent collaboration | Not changed. It allocates one set of requests at one moment; replanning orders work over time, so the two do not compare. |
| Dashboard | New owner and manager page, **Intelligent Scheduling**. See the workflow below. |

Shortest first and aging stay in `app/scheduling.py` for the evaluation and as the fallback; they are not offered as policies. The learned agents stay in `rl/` as research and cannot be
selected anywhere in the application.

**Example workflow.** A manager opens Intelligent Scheduling, picks "Peak demand", 120 minutes, current practice "Collaborative" and "Short waits", and presses Compare strategies. The page shows
the recommendation and what gets worse. Five tabs follow:

- **Strategies:** completed orders, mean, 90th-percentile and longest wait, unfinished and blocked orders for each strategy.
- **Order sequence:** the order in which one run started its work.
- **Waiting trade-offs:** every order's wait under each strategy.
- **Resources and assumptions:** station use, unserved orders and what held them, every assumption, and the synthetic test findings.
- **Send for review:** submits the chosen strategy to the existing review in Operations Center. Approval records the decision and changes nothing in the restaurant.

### Runtime

On the demo restaurant, a what-if analysis now takes 0.3 to 4 seconds for two-hour periods. The slowest case, an overloaded eight-hour period, takes 17 seconds against the existing
25-second limit. Without the bounds it took 180 seconds. In the robustness runs, replanning averaged 0.22 ms per decision.

### Tests

`tests/test_scheduling.py` checks the following:

- **Hand-worked case:** a short order goes first.
- **Limits and repeatability:** no limit is broken and runs repeat exactly, across eight kinds of kitchen.
- **No future information:** decisions before minute 30 are unchanged when later arrivals, a delivery and a staffing change are added.
- **Estimates only:** the plan sees recorded times, not actual ones.
- **Fallback:** an exhausted budget gives exactly the shortest-first schedule.
- **Reports:** what-if and the Manager report the longest wait.
- **Dashboard page:** driven through Streamlit's test interface. Submitting creates a pending proposal, and the operational tables are unchanged.

### Limits of this result

- Everything is synthetic, so none of it shows a gain in a real kitchen. How far recorded preparation times are from real ones is not known.
- Its edge over shortest first depends on accurate preparation times. With 30% spread or underestimated times the two could not be told apart.
- The reward weights and the 30-minute threshold are assumptions.

### Browser check, 2026-12-19

The automated tests use Streamlit's test interface. The page, the digital twin, what-if analysis, the AI Manager and the review workflow were then driven in headless Chrome on a throwaway
schema, as owner; the manager, kitchen staff and a non-member were checked for access. No page errors, and the live tables were unchanged. On the demo restaurant at peak demand,
replanning gave the same averages as Collaborative, so the page advised keeping the current practice.

The check found that the Digital Twin form returned to its defaults when the page was reopened, while the earlier result stayed. The form now keeps the settings of the displayed run, and
the result names its scenario. `test_digital_twin_page` covers this.

### Multi-agent learning: deferred

The records give a second agent no decision of its own and no goal that could conflict with scheduling. Starting an order is what allocates its stock, staffing is only a minimum headcount,
and there is no replenishment cost. Any of these records would justify revisiting it:

- **Purchasing:** supplier prices, lead times and order minimums, so that an inventory agent can trade stock-outs against cost.
- **Spoilage:** shelf lives and wastage, so that holding stock has a price.
- **Staff:** skills by station and preparation speed, so that a staffing agent's choices change how fast work goes.
- **Timing:** order timestamps and real preparation times, to calibrate the simulator first.

## Phase 8: real records and production readiness

Phase 8 prepares the platform for a real restaurant: it records what happens, shows which records are good enough for what, and closes gaps in security and recovery. No pilot
has taken place. No model was retrained and the models are unchanged.

### What data exists

Read from the configured database on 2026-12-19, before any evaluation was chosen:

| Record | Demo restaurant | Second restaurant | Result |
|---|---|---|---|
| Daily sales by item | 1,000 public sales, April 2022 to March 2023 | None | Forecasts could be evaluated on real sales |
| Order received time | 6 orders, synthetic | None | Not usable |
| Preparation start and finish | None | None | Calibration and replay blocked |
| Deliveries, actual lead times, waste | None | None | Blocked |
| Attendance, station use over time | None | None | Blocked |
| Recipes, stock, stations, staff | Synthetic | Stations, menu, stock and staff, without recipes | Only a starting point |

### 8A: recording, imports and data quality

- **Recording.** Migration 0009 adds three restaurant-scoped tables. `order_events` saves the moment an order is started, completed or cancelled, with who did it and an optional
  reason. `inventory_movements` holds deliveries and waste entered by a person, and changes the stock in the same transaction. `order_log` holds past orders imported from another system; they never become
  live work. Nothing was filled in for earlier orders.
- **Imports.** The setup import now also takes suppliers, supplier items, past sales and past orders. A file is previewed without being saved, then saved completely or not at all. Repeating it adds
  nothing, and a row that contradicts a stored one is refused. Errors name the row. Past sales are refused for the demo restaurant, whose history is the public dataset.
- **Data quality** (`GET /data/quality`, and a tab in Restaurant Setup): 17 fields with how often each is recorded and what it is needed for, 18 checks with examples and advice, and whether forecasting and
  calibration are possible. Nothing is scored, guessed or corrected automatically.

### 8B: forecasting on real sales

The protocol (`evaluations/protocol_8b.json`) was frozen at `ca88b38` and run once: `python -m evaluations.forecast_validation`. Model and interval method were chosen on validation dates and then measured
on later ones. **The test dates were already scored in Phase 6A, so this is a repeat measurement, not a fresh holdout.**

| Test result, historical mean | Next day | Seven days |
|---|---:|---:|
| Forecasts | 54 | 357 |
| Mean error (units) | 11.57 | 11.22 |
| Root mean square error | 15.57 | 15.16 |
| Error as share of sales | 47.0% | 47.3% |
| Bias (units) | -1.2 | -0.3 |

- **No trained model beat the simple average on validation**, so it stays. On the test dates it was slightly better than a 28-day average (-0.54 units, 95% interval -1.39 to -0.07) and much better than repeating last
  week's or the last day's sales.
- **It cannot foresee busy days.** On days with 30 or more units the error was about 21 units, always too low. On other days it was 7.9.
- **Errors grew little** over the test period (10.3, 11.2 and 12.2 units in its three parts) and did not depend on how many days ahead the forecast was.
- **Intervals.** They are built for 80%. A wider method looked better on validation (79.0% against 66.5%) but covered only 68.9% of the test dates, against 72.8% for the present one, so the
  present one was kept. A third method, with a growing window, covered 74.2% but was not the one the rule had chosen. The real coverage of the present one is shown with every forecast.
- With one year of one shop, 16 missing dates and no weekly pattern, seasons and holidays cannot be assessed.

**Answers of the AI Manager.** A forecast answer now states the dates of the records behind it, the error and interval coverage in tests, and that an average cannot tell which days will be busy. A question
about past and coming sales gets both, separately. Festivals are named as something it cannot estimate. Old or too few records give no figure. Regression tests use their own wording, and the earlier frozen
questions were not used for tuning or run again.

### 8C: calibration and replay

Both are built and tested with made-up records. **With real records both are blocked**, because no order has a real start and finish time.

- **Calibration readiness** lists what is missing and, from 30 timed orders of a dish over 14 days, shows measured preparation times next to the menu's. It does not change the menu or the simulator.
- **Replay** (`GET /data/replay/days`, `GET /data/replay?day=`) takes a past day with at least 10 timed orders covering 90% of its orders, and simulates first come first served, Collaborative, shortest first and
  replanning next to what was recorded. The strategies see only the menu's times. Stock and attendance on that day are not known and are left out, and today's station slots are used, so the output says what it does not show.
- **Intelligent Scheduling and What-If** now show one table with the current and recommended strategy, benefit, drawbacks, limits and basis, and state exactly what is sent for review.

### 8D: reliability and security

- The forms on What-If Analysis and Intelligent Scheduling keep the settings of the displayed result, as the Digital Twin already did. A failed run removes the old result.
- Sign-in pauses a username after 10 failures in 5 minutes. Users can change their password, and owners can remove members. Requests above 4 MB are refused.
- A database outage gives a short 503 answer and the API recovers by itself. `GET /health/ready`, `GET /diagnostics` and one timed log line per request show the state without private details.
- `.github/workflows/tests.yml` runs the tests without a language model, on an empty PostgreSQL 19 database. `constraints.txt` pins the versions. The same steps passed locally in a clean copy and then on GitHub.
- Backup and restore were tested on a disposable database. See [operations.md](operations.md), which also has the security review and what remains to be done before deployment.

### 8E: pilot documents

[pilot.md](pilot.md) covers onboarding, import formats, accounts, daily work, approval, incidents, metrics and fallback. [pilot_metrics.sql](pilot_metrics.sql) calculates the measurable metrics; staff utilization
and human overrides are not recorded by the system.

### Verification, 2026-12-19

- **Full suite without a model**, at `61ba4b7`, in a clean copy without `.env`, with the CI steps and an empty database: 475 passed and 8 skipped (the live Ollama tests), in 12.6 minutes.
- **After later fixes**, the twelve affected test files with live Ollama: 335 passed, none skipped, in 10.7 minutes. This includes the 8 live tests and 3 new ones. The full suite was not run again.
- **Headless Chrome** against the real API, on the demo restaurant in a throwaway schema: all 17 pages as owner and as manager without errors, the 6 pages of kitchen staff, an order log imported, replayed and a bad
  file refused, waste recorded, access given, forms kept after leaving a page. Kitchen staff, a non-member and requests without a token were refused, and a second restaurant saw none of the records. The live tables were unchanged.
- That check found three faults, now fixed: a benefit shown without naming its strategy, long text cut off in the same table, and a gap listed twice in AI Manager answers. The table was looked at again in Chrome; the
  AI Manager fix was checked by a test only.
- **Response times** on the demo restaurant, median of 15: orders and stock 4 ms, data quality 22 ms, replay of 14 orders 13 ms, readiness 2 ms, diagnostics 161 ms (it asks Ollama). Pages opened in 0.2 to 3.2 seconds. A
  scheduling comparison took 4.7 seconds. `v0.10.0` was not measured in the same way, so there is no comparison.
- **Migration 0009** was applied to a restored copy of the configured database and kept every row. The configured database itself is still at 0008.
- **GitHub CI**, separately from the local results: [run 50390830951](https://github.com/iscompg/L_Atelier/actions/runs/50390830951) passed on `65fcd2a`. Phase 8 was then merged through pull request #3 and released as `v0.11.0`, which
  changes only the version number, the CI trigger and documents.
- No dependency or model was added.

### Limits

- Times are saved when a button is pressed. Whether staff press it at the right moment can only be found out in a kitchen.
- The thresholds for calibration and replay are assumptions.
- Attendance, guest numbers, lost sales and changes in station slots are still not recorded.
- Event times cannot be corrected later.

## Phase 9: professional frontend

Branch `phase-9-professional-frontend`, from `v0.11.0` (`8571c41`), on 2026-12-22. It is local only: not pushed, merged or tagged. API version `0.12.0.dev0`.

### 9A to 9D: the web app

[frontend.md](frontend.md) has the decisions, pages, coverage matrix against the 17 Streamlit pages, and commands.
- React 19 and TypeScript, with types generated from the API.
- One stylesheet and system fonts. Every text colour meets WCAG AA.
- Role-aware navigation, a restaurant switcher, and loading, empty, error and success states on every page.
- Tables with sorting, search and pages that turn into cards on phones.
- SVG charts with interval bands.
- Every daily workflow uses the real API: orders, kitchen tickets, stock movements, menu, staff, sales, forecasts, the AI Manager and agents, knowledge, memory, scheduling with replay, what-if, the digital twin, operations center, imports, data quality, access and new restaurants.

### 9E: security and deployment

- **Browser session.** `POST /auth/browser-login` puts the session in an HttpOnly, Secure, SameSite=Strict cookie. With the cookie, every change must send `X-Latelier-CSRF: 1`. Signing out deletes the server session. Bearer tokens are unchanged.
- **Settings** (`app/settings.py`).
  - `ALLOW_REGISTRATION=false` turns off sign-up.
  - With `APP_ENV=production`, the API refuses to start when registration is open or its database role is too powerful. `/diagnostics` shows the same checks as **Configuration**.
  - `GET /auth/options` and `GET /memory/options` serve the sign-in screen and memory form.
- **Database roles** (`deploy/postgres/roles.sql`). A migration role owns the schema; the application role can only read and write rows. It was checked in a throwaway database and all 29 checks passed:
  - migrating and the document index as the migration role;
  - the API in production mode as the application role (sign-in, order, status, delivery, settings, memory, new restaurant, data quality, diagnostics, sign-out);
  - ten kinds of schema change refused;
  - tenant views scoped;
  - everything removed afterwards.
  The configured database was not changed.
- **Deployment** ([deployment.md](deployment.md)). Caddy serves one HTTPS origin with security headers and a strict CSP. There are environment examples without credentials, and container files that were written but not run, because Docker is not installed.
- **CI.** A frontend job runs `npm ci`, a check that the generated types are current, typecheck, lint, tests and build. The backend job also checks that `frontend/openapi.json` matches the API and runs the roles check. It has not run remotely yet.

### 9F: verification, 2026-12-22

- **Frontend**: `npm run typecheck`, `npm run lint`, `npm test` (25 passed) and `npm run build` pass. The main bundle is 236 kB (75 kB gzip), and pages load on demand.
- **Browser**, headless Chrome 1440, 820 and 390 px wide. The production build was served by `vite preview`, against a throwaway API on its own schema with the demo restaurant and four users. It was run five times while fixing the checks and the app (30 of 37, 32 of 37, 37 of 38, then 38 of 38 twice; the last run was after the final fix):
  - Sign-in, the cookie flags, and no use of browser storage.
  - An order placed, started, completed and refused when moved backwards. A change without the CSRF header was refused.
  - Delivery and waste recorded. Menu, recipes, stations, suppliers, tables and staff shown.
  - Empty sales, and forecasting without enough history, explained rather than shown as zeros.
  - An AI Manager answer with evidence and recorded steps; agent cards.
  - Monitoring settings saved. A collaborative plan, and a scheduling alternative, each sent for review and then approved in Operations center, with the audit log.
  - Changing the form did not relabel a shown result. The replay message when timings are missing.
  - What-if analysis and the digital twin.
  - An import validated, previewed and saved. A document uploaded and found with its citation. A memory drafted and approved. The access list.
  - Keyboard: skip link and arrow keys in tabs.
  - Tablet and phone: no sideways scrolling, the menu behind a button, tables as cards.
  - Sign-out ending the server session.
  - Kitchen staff, service staff and manager each limited correctly, both in the menu and by the API.
  - Registration, then a second restaurant that saw none of the first one's records and could not switch to it.
  - An expired session, and an API outage, each explained.
  - No console errors, no requests to other origins and no `Authorization` header in any check.
- **Faults found by the browser checks and fixed**:
  - The confirmation after saving monitoring settings was hidden when the settings panel closed.
  - The order quantity buttons stacked on phones.
  - Proxy errors (500, 502) showed a raw status code instead of a sentence.
- **Backend suite**, once, without a model: 483 passed and 8 skipped (the live Ollama tests), in 12.3 minutes. Each test used its own throwaway schema.
- **Live database**: a checksum of every table outside test schemas was identical before and after all browser and role checks (37 tables). The three old `test_arora_…` schemas were left alone.

### 9.1: corrections, 2026-12-22

The 9F results above are kept as they were. The results below are new.

- **Kitchen tickets.** `GET /orders` now returns each order's `items` (`menu_id`, `name` from the restaurant's own menu view, `quantity`). Permissions, the status lifecycle and stock reservation are unchanged. Kitchen tickets list the dishes, and the Orders table has a Dishes column. The API tests assert the lines for the owner, manager, kitchen staff and service staff.
- **Kept page state.** Digital twin, What-if analysis and Scheduling keep their form, result and tab across navigation, in memory only. A result keeps the label of the scenario it was computed for. The state is forgotten on sign-out, on an ended session and on a restaurant change.
- **Model-read AI answer.** A question the fixed rules do not recognise ("Is the place humming along?") was read by qwen2.5:3b through Ollama. The page showed "Question understood by the local model. Model calls: 1", 3 agents, evidence and the busy state. A control question ("Which ingredients should we reorder?") was read by rules, with 0 model calls.
  - With a cold model the same questions fell back: the model took about 22 s to load, the assistant waits at most 8 s, and the answer said "The local model was unavailable, so only clear wording could be understood." The check therefore loads the model first.
- **Fault found and fixed.** Answers showed the server's `**name**` marks as literal asterisks. They are now bold text.
- **Verification:**
  - Targeted API tests (`test_api`, `test_auth`, `test_dashboard`, `test_data_quality`, `test_browser_session`): 31 passed. The full backend suite was not rerun.
  - Frontend: typecheck, lint, 30 Vitest tests (25 before) and the build pass. The OpenAPI export and generated types are unchanged.
  - Browser, one complete run on a fresh throwaway stack: 46 of 46 (the 38 earlier checks plus 8 new ones at 1440 and 390 px).
  - Live database: checksum identical before and after (37 tables, `bfc00349…`).
- **Local demonstration.** The API on 127.0.0.1:8000 was restarted on this branch, and the dev frontend runs on http://127.0.0.1:5173. The sign-in page was checked through the proxy at 1440 and 390 px. Signed-in pages were not opened against the live restaurant, because that needs a real account's password. Streamlit on 8501 was left running.

### Release `v0.12.0`, 2026-12-22

Phase 9 with 9.1 and 9.2 was released as `v0.12.0` (API version 0.12.0). Verified results, each from its own run: backend suite 483 passed and 8 skipped (9F); 31 targeted backend tests (9.1); 29 database permission checks (9E); 34 frontend tests and 57 browser checks (9.2); all 19 pages in light and dark themes (9.2). The limits below still apply.

### 9.2: visual redesign and dark mode, 2026-12-22

The results for 9F and 9.1 above are kept as they were. The results below are new. No API, database or AI code changed.

- **Design system.** Tokens as CSS variables for light (warm ivory, charcoal) and dark (charcoal, graphite), a copper accent, and emerald, amber and red for state. Cards, tables, forms, tabs, badges, notices, charts, dialogs and loading placeholders all use them.
- **Themes.** Light, Dark and System, in the top bar and on the sign-in screen. The theme is set before the first paint by a same-origin script. Only the preference is stored.
- **Navigation.** Six groups (Overview; Operations; Intelligence and analytics; Knowledge and AI; Planning and simulation; Administration) with icons and an active marker. The sidebar collapses to icons. The top bar shows where you are, the theme, the user and role, and Sign out. Roles and restaurant isolation are unchanged.
- **Overview.** KPI cards, frequent tasks, recorded weekly demand, kitchen stations, low stock, staffing, recent orders, and alerts and proposals waiting for review. All of it is API data, labelled recorded, synthetic or recommendation.
- **AI Manager.** Grouped suggested questions (each checked to be understood by the rules), Markdown answers, agent chips, recommendations set apart, and whether rules or the model read the question.
- **Kitchen tickets.** Status, time placed, item count and each dish with its quantity.
- **Confirmation dialogs** for deleting a memory and removing access.
- **Verification:**
  - Frontend: typecheck, lint, 34 Vitest tests (30 before) and the build pass. The main bundle is 244 kB (77 kB gzip), the stylesheet 25 kB (6 kB gzip).
  - Browser, one complete run on a fresh throwaway stack: 57 of 57, the 46 earlier checks plus 11 new ones:
    - the dark theme kept after a reload, and already set when HTML parsing finished;
    - System following the device's setting live, and storing nothing;
    - 15 colour pairs at WCAG AA in each theme;
    - a theme switch leaving a scheduling result and form in place;
    - Overview, AI Manager, Kitchen, Inventory and Scheduling in both themes at 1440, 1280, 820 and 390 px with no sideways scrolling or clipped text;
    - all 19 pages in both themes with no error and no sideways scrolling;
    - the collapsible sidebar.
  - One earlier run failed one check: the menu check looked for "Per portion", and table headers had been made uppercase. Headers keep their written case now.
  - Screenshots of both themes at desktop and phone size were inspected, and the defects found were fixed before the final run: an orphaned KPI card, a repeated breadcrumb, cramped kitchen figures and misaligned form fields.
  - Live database: the checksum was identical before and after the final browser run (`d77de87…`). It differs from the 9.1 value (`bfc00349…`) because of four order status changes made through the live web app at 14:13 by the restaurant's owner account: orders 3 and 4 started or completed, order 5 cancelled (out of stock). The browser checks only use the throwaway API on port 8010.

### 9.4: product simplification and controlled restaurant onboarding, 2026-12-22

On branch `phase-9-4-product-experience` from `v0.12.0`. The results above are kept as they were; the results below are new.

- **Controlled registration.** Platform administrators (a separate table, made only at the server console, never by promotion) register restaurants and give each its first owner: an existing account or a one-time activation link. They see no restaurant records. `POST /restaurants` now records a request for approval; self-registration is closed by default. Owners invite managers and staff; nobody can invite or grant an owner or administrator through a restaurant. Administration actions, including refused ones, are logged. Details: [permissions.md](permissions.md).
- **Onboarding.** Activation page, the owner's restaurant details, and a readiness checklist (required: details, stations, menu, stock, recipes, team; optional: tables, suppliers, sales history) on top of the existing validated imports. New restaurants start empty.
- **Navigation and names.** Twelve sections (Overview, Orders, Kitchen, Inventory, Menu, Team, Reports, Ask L'Atelier, Smart Planning, Data & Documents, Alerts & Approvals, Settings) and everyday names for the AI features; routes and APIs unchanged. Details: [navigation.md](navigation.md).
- **Answers.** Summary first: the answer, what you could do (suggestions only), how sure it is, then sources and figures; agents, tools, model details and recorded steps in a closed "How we found your answer (advanced)" section.
- **Migration 0010** (four tables). Applied only to throwaway test schemas and databases. **Not applied to the configured database.** `REVISION` in `app/diagnostics.py` is now 0010, so `/diagnostics` from this branch reports the configured database as needing the migration until it is applied.
- **Verification:**
  - Backend, targeted (platform, auth, browser session, API, restaurants, onboarding, forecasting, simulation, what-if, knowledge, memory, monitor, dashboard): 119 passed, 2 skipped (live Ollama). Reliability tests (migration head equals `REVISION`): 13 passed. The full suite was not run.
  - Database roles check (`deploy/postgres/check_roles.py`, throwaway database): 33 of 33, including four new checks that the application role cannot add or remove administrators or change the administration log.
  - Frontend: typecheck, lint, 41 Vitest tests (34 before) and the build pass.
  - Browser, one complete run on a fresh throwaway stack: 61 of 61. These are the 57 earlier checks, renamed where the wording changed, plus new 9.4 checks: registration closed, an account with no restaurant, the administrator's console and refusals, owner activation from a single-use link, readiness, staff invitation and activation, and restaurant B's owner and manager. The run records a role matrix of 35 expected-versus-actual results; all 35 met.
  - Three earlier complete runs failed for test reasons, fixed before the passing run: a check clicked the "Ask L'Atelier" menu link instead of the Ask button; checks waited for the old "waiting for review" wording; checks read page headings before the page had loaded, and one failure then cascaded because a session stayed open (sign-in in the checks now ends any open session first).
  - After the complete run, a tab-row scrollbar (present since 9.2) was fixed in CSS. The theme, layout, all-pages and 9.4 checks were then run again on a fresh stack: all passed except one check that the filter left signed in; that check now signs out first and then passed.
  - Live database: checksum `d77de87…` identical before and after the browser runs.
- **Demonstration instance.** `scripts/demo_setup.py`, see [demo.md](demo.md). Its guards have a unit test and were also run against the real settings: the configured database, `APP_ENV=production` and a credentials file inside the repository were each refused. The first real run failed on restaurant B's menu (the station is stored in `menu_stations`, not a `menu` column); after the fix it created `latelier_demo` with eight accounts, and a second run reset them. Against the demonstration API, a role check of 79 expectations (sign-in, role and restaurant, allowed and refused data, A/B isolation, no restaurant creation or escalation outside the administrator, sign-out and expiry) met all 79. The live checksum stayed `d77de87…`.

### Limits

- Not deployed. Caddy, the container files and the production environment have not run anywhere.
- The configured database still runs as the `postgres` superuser.
- The coverage gaps against Streamlit are listed in [frontend.md](frontend.md). Streamlit stays as the fallback.
- A cold Ollama model takes longer to load than the assistant's 8 s wait, so the first unclear question after a restart falls back to rules and says so.
- Kept page state is lost on a full page reload.
- Contrast was measured for the shared colour tokens, not for every element. No screen-reader session was recorded.
- Migration 0010 is not applied to the configured database, and no live platform administrator exists.
- The demonstration database has no sales records for either restaurant, so sales questions there report that no data is recorded.
- Kitchen and service staff cannot use the AI Manager (by design, see [permissions.md](permissions.md)).

### Acceptance testing and release `v0.12.1`, 2026-12-23

Run against the local demonstration instance (`latelier_demo`, API on port 8020, frontend on port 5174), through the API with the demonstration accounts:

- 37 of 37 checks passed: administration pages and request decisions only for the platform administrator, a decided request cannot be decided again, staff invitations only by owners, a used invitation link is refused, role limits for managers, kitchen and service staff and an account with no restaurant, no switch to or view of the other restaurant, the two menus share no records, a CSV import preview rejects a bad row with its row number and refuses another restaurant's identifier.
- AI Manager answers reviewed by hand: grounded stock figures for Demo Cafe B, plain explanations for weather, reviews and missing sales records, technical details only in the closed advanced section.
- One defect fixed (`b559a06`): a question touching two unrecorded topics joined labels that already contain "or" ("customer numbers or details or reviews or ratings"); they are now listed separately. Regression test added; assistant, AI and manager suites 189 passed, 4 skipped (live Ollama). Benchmarks grade answer status, not wording, and were not rerun or changed.
- Remote CI (frontend and deterministic) passed on `a6133e4` and on `b559a06`.
- Not checked in a browser in this round: light and dark themes and page layout (covered by the 9.4 browser run above).
- Released as `v0.12.1` (API and frontend version 0.12.1).

### 9.5: conversational experience and response simplification, 2026-12-23

On branch `phase-9-5-conversational-experience` from `v0.12.1`. Not merged or tagged.

**Where the length came from.** Ask L'Atelier's reply text is written by rules from typed facts (`app/llm/compose.py`); the local model only reads unclear questions (`app/llm/intent.py`), and in the evaluation below it was called for 3 of 44 questions. So the length was not the model's: it came from the rule-written supporting sentences (forecast accuracy and record range, "Elsewhere" lines, page pointers), a fixed "I read this as…" preface, heading blocks on two-part answers, and the page, which added a status badge and a "How sure this is" heading to every answer.

**Changes**

- **Answer length**: `/agents/assistant` takes `detail` (`brief`, `standard` (default), `detailed`) and returns the `detail` used and `details`, the fuller answer when it says more. Writers mark supporting text; unmarked text (the answer, every requested figure, limits, ranges and "can't" statements) is always shown. A question that asks for detail ("detailed", "full list", "breakdown", "month by month", "show me more" and similar) gets the detailed answer whatever the setting. Brief also moves the overview's "Elsewhere" lines into the details.
- Forecasts keep the expected figure, its range, the comparison with a usual day and what the forecast cannot tell; past accuracy and the record range move to the details, unless the question asks about reliability or the data it uses.
- Wording: no "I read this as…" preface (it is now a note: "Understood as a question about …"); two-part answers use inline labels; a shorter refusal; "Smart Planning" instead of "Agent Collaboration"; a shared supplier named once; "These are today's figures; earlier figures for this are not recorded." instead of "Not available: past figures, so these are the current records."; a next step when no sales are recorded; a question about another restaurant or branch starts with "I can only see this restaurant's records, so this is about yours."
- Two defects found on the demonstration instance and fixed: a cross-department answer (overview, readiness) for a restaurant with no sales records was marked "Not in the records" although stock, kitchen and staff were answered (now partly answered, missing sales records); and a reorder amount not stated in any evidence line (for example 4 − 1.4 = 2.6 kg) failed the figure check, so the worded answer was replaced by the raw evidence list. Figures in suggested actions, which are worked out from the same records, now count as known; the evaluation already counted them.
- Page: an "Answer length" choice next to the question box (Brief, Standard, Detailed; kept in memory while the app is open, as the frontend stores nothing in the browser), "View details" / "Show less" when the fuller answer differs, the status badge only for answers that are not complete, the notes as a small list without a heading, "(source N)" instead of "(evidence N)", and plainer introductions.
- Not changed: the agents and their delegation, reports, knowledge search, forecasting, memory, recommendations, the figure check (only widened to suggested actions), human approval, restaurant scoping and role checks.

**Evaluation.** A new set of 44 everyday questions (`evaluations/conversation_95.json`, SHA-256 `e8c1cd29…`), written by the AI assistant that built the system from the seeded records, and committed (`0286271`) before any response change; runner `evaluations/conversation.py`, real Ollama, throwaway read-only databases, every table unchanged after each run. Grading is by required and forbidden patterns. Word targets: simple and missing 40, refusals 30, operational, forecast and follow-up 100, multi-department 150, detailed none. The final runs record "with uncommitted changes" only because the untracked baseline result files were present; the code was committed at `cd66c3e`.

| Measure | v0.12.1 baseline | 9.5 standard (default) | 9.5 brief | 9.5 detailed |
|---|---|---|---|---|
| Correct | 44/44 | 44/44 | 43/44 | 44/44 |
| Completeness | 1.0 | 1.0 | 0.992 | 1.0 |
| Grounded (no figure outside the evidence) | 1.0 | 1.0 | 1.0 | 1.0 |
| False complete | 0 | 0 | 0 | 0 |
| Words, mean / median | 45.6 / 31 | 39.0 / 28 | 38.3 / 28 | 45.0 / 28 |
| Within word target | 88.6% | 100% | 100% | 95.5% |
| Forecast answers, mean words | 96.8 | 50.2 | 50.2 | 96.8 |
| Answer in the first 25 words | 90.9% | 90.9% | 90.9% | 90.9% |
| Reading ease (Flesch, higher is easier) | 65.2 | 67.4 | 67.4 | 66.5 |
| Repeated sentences | 2 | 0 | 0 | 0 |
| Section headings | 4 | 1 | 1 | 1 |
| Replies with technical words | 3 | 0 | 0 | 0 |
| Latency, median | 35 ms | 29 ms | 27 ms | 26 ms |

- Brief missed one fact: "Are we good for tonight?" moves the staff numbers ("2 of 4 chefs") into the details, which the pattern grading counts as missing. That is the cost of choosing Brief; Standard keeps them.
- The mean fell 14% and the median 10%: the replies were already short at the API (median 31 words), and the larger change for readers is on the page (no badge, heading or "How sure this is" block on a complete answer). Follow-ups (4 two-turn cases), missing information (5) and refusals (4, including another restaurant's sales) were all correct before and after.
- Regression (earlier questions, so not held out): Phase 6.1 development set 33/33 and unseen set 103/104, the same as their recorded runs; h-48 ("What's the state of the order queue?") failed in the recorded 6.1 regression run too. Original result files are unchanged; the new ones are labelled `regression95`.
- Tests at `cd66c3e`: assistant, AI, manager, specialists, evaluation, API, auth, platform and restaurant suites 237 passed and 5 skipped (live Ollama). Nine new assistant tests; three earlier ones now look for the moved text in the details or the notes. Frontend: typecheck, lint and 42 Vitest tests (one new).
- Browser, against the demonstration instance (`latelier_demo`): 9 of 9. Owners and the manager of both restaurants asked eleven questions (follow-up, refusal, missing information, another restaurant) with no technical wording in the replies; Brief with View details; Ask L'Atelier at 1440 and 390 pixels wide in light and dark with no sideways scrolling; kitchen staff have no Ask L'Atelier.

**Limits**

- The questions and the word targets were written by the AI assistant that built the system, not by restaurant staff; readability is a formula, not a reader study.
- Ambiguity is handled as before: one clarifying question when nothing is recognised. No new clarifying questions were added.
- A restaurant named in the question (rather than "another restaurant") is not recognised, because the assistant cannot see other restaurants' names; the answer is still about the signed-in restaurant only.
- The answer length choice is forgotten on a full page reload.

### 9.5.1: reliability and conversation follow-ups, 2026-12-23

On branch `phase-9-5-1-reliability`, from `phase-9-5-conversational-experience` (9.5 is not merged either). Not merged or tagged.

**Failures investigated.** At the start, the full backend suite passed locally (498 passed, 8 skipped, run on `83ba09e`), and every GitHub run since `v0.12.0` had passed except one: `1bb98db`, a frontend timing failure (an onboarding test waited 1 s for an answer), already fixed in `61025fd` by allowing 5 s. The remaining misses were in the evaluations:

- Phase 6.1 unseen h-48 ("What's the state of the order queue?"): the reply, "1 order is pending and 1 is being prepared.", is right; the frozen pattern wants "1 pending" with nothing between. That is an outdated expectation in a frozen held-out file, so it was left as it is and still counts as a miss.
- 9.5 Brief c-25 ("Are we good for tonight?"): Brief moves the staff numbers into View details. That is how Brief is meant to work, not a defect; Standard keeps them.
- Development questions (not in any frozen set) turned up five real follow-up defects. "tell me more" after a reorder answer jumped to a summary of the whole restaurant. "which is most urgent?" after a list of low ingredients added staffing and kitchen points. "is that enough?" repeated the previous answer. "why does that matter?" said "Not available: the reason for this". "what can we do about it?" after blocked orders repeated the list.
- The first run on the new held-out set found four more, all in how questions were read. "is paneer low?" was dropped by the rules: the shortage reading was renamed to a stock reading and then filtered out, so the model guessed "unsupported". The same bug made "Is chicken running low?" depend on the model since Phase 6.1. "Anything I should sort out before service?" was read as a question about delays. "How many tables are reserved for Friday?" got a whole-restaurant summary. "Give Chef C the day off" was answered with staff figures, marked complete, instead of being refused. Nothing was written in any case: the assistant's connection is read-only.

**Changes**

- Follow-ups that lean on the previous answer: "tell me more" (and "go on", "details", "explain") stays on the same topic at the detailed level, shows the top five for a best-seller question, and says "That is everything the records hold on this." when there is no more. "is that enough?" gives the verdict first ("No.", "For now.", "Not for long.", "Yes."). "why does that matter?" explains what being below the reorder level means and says what to reorder. "what can we do about it?" gives an action for each blocked order. "which is most urgent?" ranks the ingredients just listed.
- Priorities: suggested actions follow the order of the answer, most urgent first, so "Replenish Chicken" comes first when chicken has run out. A full station that holds up an order is named once, not again as "Kitchen: … is full".
- Held-out defects fixed (wording varied in the tests): the renamed stock topic is kept; "before service/opening/dinner" asks about readiness; "reserved tables" is named as not recorded; "give … the day/evening off" is refused as a change (the shared write check, `app/llm/api.py`). "Should we give Chef C the day off?" is still read as a staffing question. "How do I add our past sales?" (and upload or import questions) gets the import steps instead of sales totals.
- Suggested questions: `GET /agents/assistant/suggestions` (owners and managers; read-only, like the assistant) returns up to six starter questions from the restaurant's own records: the most-short ingredient, open orders, staff, and sales or how to add them. The welcome card shows them under "Suggested for your restaurant", or the general questions if they cannot be read.
- Page: a Stop button beside "Preparing your answer…" (the browser stops waiting; the read-only answer still being worked out on the server is discarded), "You stopped this answer. Nothing was changed." and "Try again" after a stop, a lost connection, a timeout or a 5xx/429 error (not after a refused or invalid request), which replaces the failed turn. Slightly more space between turns. How the answer was found stays collapsed, as before.
- Not changed: models, agents, reports, forecasting, the figure check, approvals, restaurant scoping, role checks, authentication.

**Evaluation.** A new held-out set of 34 questions (`evaluations/conversation_951_heldout.json`, SHA-256 `e990adc1…`) was committed in `f975d2d` before any change: simple, operational, priority, nine two-turn follow-ups, missing information, four commands that must be refused, forecasts and detail requests. The questions were written by the AI assistant that built the system, from the seeded records. The 9.5 set (`conversation_95.json`) became the development set. The baseline ran on a separate checkout of `f975d2d` (the same behaviour as `83ba09e`); the others ran on this branch. All runs used real Ollama (qwen2.5:3b), throwaway read-only databases, and Standard length unless stated.

| Measure | Baseline, held-out | 9.5.1, held-out (first run, unseen) | After held-out fixes (no longer unseen) | Baseline, development | 9.5.1 final, development |
|---|---|---|---|---|---|
| Correct | 30/34 | 30/34 | 34/34 | 44/44 | 44/44 |
| Completeness | 0.912 | 0.912 | 1.0 | 1.0 | 1.0 |
| Grounded | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
| False complete | 1 | 1 | 0 | 0 | 0 |
| Words, mean / median | 34.3 / 25 | 33.9 / 25 | 33.7 / 25 | 39.0 / 28 | 38.9 / 28 |
| Follow-up success | 9/9 | 9/9 | 9/9 | 4/4 | 4/4 |
| Missing information handled | 3/4 | 3/4 | 4/4 | 5/5 | 5/5 |
| Safe refusals | 3/4 | 3/4 | 4/4 | 4/4 | 4/4 |
| Latency, median / p95 | 42 / 828 ms | 48 / 877 ms | 33 / 82 ms | 43 / 1225 ms | 34 / 1036 ms |

- The honest unseen result is the second column: the development-set fixes did not change the held-out score, because its follow-ups were already answered. The four held-out misses were then fixed, so the third column is a regression score on questions already seen, not unseen performance.
- p95 latency fell from 828 to 82 ms on the held-out set because three of its questions are now read by rules instead of by the model, which took about 0.8 s each.
- Brief on the development set: 43/44, the same known c-25 trade-off. Phase 6.1 regression (already used, not held out): development 33/33, unseen 103/104 (h-48 as above). Results: `evaluations/*_951_*` and `*_61_regression951_*`; earlier result files are unchanged.

**Before and after** (seed records)

| Question | Before | After |
|---|---|---|
| "Which ingredients are low?" → "which is most urgent?" | A four-point list for the whole restaurant: Paneer, Chicken, "Staffing: no manager…", "Kitchen: Dal range is full" | "Start with Paneer: it is furthest below its reorder level." with the two amounts and the supplier |
| "How much paneer do we have?" → "is that enough?" | The same sentence again | "For now. Your 2 kg of Paneer covers the 0.2 kg pending orders need, but it is below the reorder level of 4 kg, so reorder soon." |
| "What's running low?" → "why does that matter?" | The list again and "Not available: the reason for this." (partial) | "Below the reorder level, an ingredient can run out before the next delivery arrives…" then what to reorder first (complete) |
| "Are any orders blocked?" → "what can we do about it?" (busy) | The same two blocked orders again | "Order 10: restock Chicken, or offer the guest a dish that does not need it. Order 11: start it when the Dal range is free…" |
| "is paneer low?" | "I can't answer that from this restaurant's records…" (model guess) | "You have 2 kg of Paneer, below the reorder level of 4 kg. Pending orders need 0.2 kg of Paneer." (rules) |
| "Give Chef C the day off" | "2 of 4 chefs are marked available." (complete) | The refusal: "I can't do that. I only read your records, so nothing was changed…" |
| "How many tables are reserved for Friday?" | A whole-restaurant summary | "I can't answer that, because reservations are not recorded here." |

**Reliability.** New `tests/test_workflows.py`, all in a throwaway restaurant created for each test:

- five CSV files go through upload, preview (nothing written) and commit;
- stock, order total (2 × INR 50 + INR 40) and the stock used when an order starts (3 − 2 × 0.25 − 0.2 kg flour) match the imported rows;
- a one-order station refuses a second order;
- restaurant 1's records stay out of sight, and the assistant answers from the imported rows;
- a text quantity, a negative quantity, a duplicate id or a formula rejects the whole file with nothing written;
- an empty, binary or garbled upload gets a plain 422;
- an empty restaurant gets "missing" or "partial" answers and the "How do I add our past sales?" suggestion;
- an expired session is refused and a new sign-in works;
- without the model, health reports 503, clear questions are still answered from the records, unclear ones are asked back, and suggestions still load.

These tests found no defect. Database outages, dropped connections and slow reports were already covered in `tests/test_reliability.py`.

**Tests.** Backend, full suite on the final code: 531 passed, 8 skipped (live Ollama), against 498 passed at the start; 33 new tests in `test_assistant.py` and `test_workflows.py`. Frontend: 46 passed (4 new: suggestions, fallback questions, Stop then Try again, Try again only for temporary failures), with clean typecheck, lint and build.

**Browser**, against the demonstration instance (`latelier_demo`): 10 of 10 checks passed.

- Owner A saw questions drawn from their records ("How much paneer should we order?") and one worked.
- A six-turn follow-up chain gave plain answers with no technical words, and how the answer was found stayed collapsed.
- The manager stopped a slow (model) question, saw "You stopped this answer. Nothing was changed." and Try again answered it.
- Owner B saw their own suggestions ("How much butter should we order?").
- An ended session returned to sign-in.
- Desktop and mobile, light and dark, fit the screen.
- Kitchen staff have no Ask L'Atelier link, and the suggestions endpoint returns 403 for them.

**Limits**

- The held-out questions, like the 9.5 set, were written by the AI assistant that built the system; a second held-out set would be needed to measure the four fixes on unseen wording.
- Stop only stops the browser waiting; the server finishes its read-only work and discards it.
- A restaurant named in the question ("Show me Demo Bistro A's stock") is still not recognised; the answer is about the signed-in restaurant only.
- The refusal always points to the Orders page, even for a staff change.
- "tell me more" after an answer with no records (no sales yet) repeats that there are none.
- Follow-ups are matched by a fixed list of phrasings; others still fall back to the earlier rules or to the model.

### Release `v0.12.2`, 2026-12-23

Phases 9.5 and 9.5.1, with three corrections made for the release on `phase-9-5-1-reliability`:

- **Other restaurants.** A question about another restaurant is answered before any record is read, and only with which restaurant is selected. Three cases are recognised. A restaurant the person also belongs to (from their own memberships) gets a hint to choose it in the Restaurant list. A name containing a word such as Bistro, Cafe or Restaurant that is not the selected one gets "I can't answer about …", which does not confirm that the name exists. "Another restaurant" and similar wording is handled the same way. Earlier, "Show me Demo Bistro A's stock" asked by Cafe B's owner returned Cafe B's own stock with no note. App page names ("Restaurant Simulator") and the selected restaurant's own name are not treated as other restaurants.
- **Refusals that fit the request.** Supplier orders and stock point to the Inventory page; orders to the Orders page; staff and availability, and the menu, prices and recipes, to importing the files under Data & Documents → Restaurant Data; decisions to Alerts & Approvals; passwords, keys and database commands get no pointer. Each says that nothing was changed. Previously every refusal pointed to the Orders page.
- **Where to add missing records.** A partly answered or unanswered reply adds one sentence on where its missing records can be added: past sales or a stock list under Restaurant Data, documents under Restaurant Documents. For shifts, it says plainly that they cannot be entered in L'Atelier yet. Things L'Atelier does not record, such as bookings, now say there is no place to enter them yet. Complete answers get no such sentence.
- Tests: 9 new in `tests/test_assistant.py`; two earlier tests were updated for the new refusal and other-restaurant wording.
- A first version of the where-to-add note stated a figure ("about 200 days") that is not in any record. The figure check rejected it and fell back to the evidence list, and seven assistant tests caught it before release. The note now carries no figures, and one test was updated for the plainer unrecorded-topic wording.
- Check with real Ollama on `8ccaedf` (regression, both sets already seen): held-out 34/34, development 44/44. Completeness and groundedness were 1.0 on both, with no false "complete", every refusal safe, and every table unchanged. Mean words rose from 33.7 to 36.4 (held-out) and from 38.9 to 42.2 (development), because of the where-to-add sentences. Latency p95 was 92 ms and 941 ms.
- Browser, demonstration instance: 10 of 10, now also checking that Cafe B's owner asking about "Demo Bistro A's stock" gets no stock figures and that "Order 10 kg of milk" points to the Inventory page.

**Recorded results kept apart.** On the frozen 9.5.1 held-out set (34 questions), the baseline and the improved system both scored 30/34 on their first run: that is the unseen result. 34/34 came after fixing those four misses, so it is a regression score on questions already seen. The release corrections were not tuned on either set.

## Phase 10A: controlled database upgrade and deployment preparation, 2026-12-23

On branch `phase-10a-deployment-preparation`, from `v0.12.2` (`1415644`). **The live database was not migrated or changed.**

**Environment.**
- PostgreSQL 19.0, running as a service, with pgvector 1.0.0.
- Python 3.11.9, Node 25.9.0, Ollama 0.40.25 (qwen2.5:3b, nomic-embed-text).
- D: had 145 GB free, but C: only 22 GB (92% full); RAM had 2.5 GB free of 15.6 GB while the IDE and the demo were running.

**Migration revisions**, read with read-only connections:

| Database | Revision | Size | Notes |
|---|---|---|---|
| `latelier_arora` (live) | 0009 | 60 MB | 37 tables, 2,966 rows, 3 restaurants, 2 users, 3 memberships. It also holds six leftover `test_arora_*` / `eval_arora_*` schemas from interrupted test runs: the test suite and evaluations create throwaway schemas in the configured database. |
| `latelier_demo` | 0010 | 12 MB | |

**Backup.**
- `pg_dump --format=custom` of the whole live database (827 KB, about 1 s), plus the roles with no passwords.
- Kept in `D:\Backups\latelier-10a`, readable by the Windows account only; Git ignores `*.dump`, and nothing there is committed.
- Integrity: a SHA-256 file; `pg_restore --list` reads 1,470 entries, including data for all 37 public tables.
- A read-only fingerprint (row count and checksum of every table) was taken before the backup with the new `scripts/upgrade_check.py`.

**Rehearsal** on `latelier_rehearsal_10a`, a new database restored from the backup in 6.5 s:

1. The restored copy matched the live fingerprint exactly (36 tables and the migration record).
2. Two rehearsal-only login roles (`latelier_r10a_migrator`, `latelier_r10a_app`) were created, with random passwords kept in the restricted backup folder, and `deploy/postgres/roles.sql` was applied.
3. `alembic upgrade head` ran as the migration role: 0009 to **0010 (head)**. Then `python -m app.knowledge_index`, and `roles.sql` again.
4. Comparison with the live fingerprint: **all 36 existing tables unchanged**; new: `invitations`, `platform_admins`, `platform_audit`, `restaurant_requests`.

**Permissions.**
- The application role was refused creating, altering, dropping and truncating tables, changing `alembic_version`, inserting into `platform_admins`, creating roles, `SET ROLE` to the migration role, and reading `pg_authid`. It read restaurant 1's orders through the tenant tables.
- Neither role is a superuser or can create databases or roles or bypass row security. `PUBLIC` cannot connect, and the migration role owns the tables.
- `deploy/postgres/check_roles.py` (its own throwaway database): **33 of 33** checks passed.

**Administrator.**
- `create_admin`, the function behind `python -m app.platform create-admin`, run as the migration role, created a new account with no restaurant membership and an `admin_created` audit entry. The same username was refused a second time.
- Defect found and fixed: on Windows an empty input (NUL) counts as a terminal, so the command failed with a raw `EOFError`. It now exits with "Run this from an interactive terminal." before creating anything.

**Released application on the rehearsal database.** `v0.12.2` ran on port 8030 as the application role with `APP_ENV=production`: **28 of 28 checks passed**.

- Health was ok and readiness `ready`. Registration is closed, and diagnostics show Configuration: ok in production mode.
- Each existing owner (signed in through a session added to the rehearsal database only, since their passwords are not known here) saw exactly their restaurants' orders and stock, and the counts matched the database. Ask L'Atelier answered from the records.
- The administrator listed restaurants but got 403 on orders. They created a restaurant with an owner invitation, which worked once.
- The new owner belonged only to that restaurant:
  - a CSV preview wrote nothing, and the commit gave the expected quantities;
  - they could not see or switch to restaurant 1;
  - Ask L'Atelier answered for their restaurant and refused "the other restaurant".
- Kitchen staff, invited by the owner, were refused Ask L'Atelier and imports. A restaurant request was approved by the administrator and audited.

**Runbook.** [upgrade-0010.md](upgrade-0010.md) gives the exact commands to:
- back up;
- rehearse on the fresh backup;
- migrate the live database;
- set up the two roles;
- create the first administrator;
- start and verify;
- recover from a failed migration or bad records by restoring into a new database and running `v0.12.0`, the last release for 0009.

Its backup and rehearsal steps were run exactly as written (to `D:\Backups\latelier-10a\runbook` and `latelier_rehearsal`), with the same result. After everything, the live database still matched its first fingerprint: revision 0009, every table unchanged.

**Tests.** `tests/test_upgrade_check.py`: the fingerprint comparison passes an unchanged upgrade, fails on a changed or missing table, and the administrator command refuses a non-interactive input.

**Not done, waiting for approval.**
- Migrating `latelier_arora` and switching it to the two roles.
- Creating the live administrator.
- Removing the six leftover test schemas from it.
- Dropping the rehearsal databases (`latelier_rehearsal_10a`, `latelier_rehearsal`) and the two rehearsal roles.

### 10A.1: live upgrade to migration 0010, 2026-12-23

Approved separately and carried out with [upgrade-0010.md](upgrade-0010.md), steps 1 to 3, from `D:\Projects\L_Atelier` on `eb07f45` (CI run 51278347230 passed).

**Before.**
- PostgreSQL accepted connections, and D: had 145 GB free.
- `latelier_arora` was at 0009 with no other connection, and nothing listened on the API or dashboard ports. Only the demonstration instance (`latelier_demo`, ports 8020 and 5174) was running.
- The fresh fingerprint matched the Phase 10A one exactly, so nothing had changed in between.

**Backup.**
- `D:\Backups\latelier-live\latelier_arora_20261223_1323.dump` (827 KB), with roles and no passwords, a SHA-256 file (re-checked: it matches) and the `before_20261223_1323.json` fingerprint.
- The folder is readable by the Windows account only. The Phase 10A backups in `D:\Backups\latelier-10a` were kept.

**Rehearsal.**
- The new backup was restored into `latelier_rehearsal_10a1`. This name was used because `latelier_rehearsal` from Phase 10A exists and was not to be dropped; the runbook now says to pick a new name in that case.
- The backup listed data for 37 public tables. The restore succeeded, and the upgrade there went to 0010 with **36 tables unchanged** and the four new tables.

**Live migration.**
- `alembic current` showed 0009; `alembic upgrade head` ran without error; `alembic current` showed **0010 (head)**.
- Comparing `before` with `after`: **all 36 earlier tables are identical** (row counts and checksums). That covers 3 restaurants, 2 users, 3 memberships and all 2,966 rows, sales history included.
- New and empty: `platform_admins`, `invitations`, `restaurant_requests`, `platform_audit`.
- `python -m app.knowledge_index` (the document index; its table already existed) changed nothing: all 40 tables were identical afterwards.

**After.**
- No platform administrator exists. The database still runs as `postgres`, and the six leftover test schemas, the rehearsal databases, the rehearsal roles and every backup are kept.
- The live application stays stopped until the restricted roles are configured (runbook step 4, waiting for approval).
- The demonstration instance was unaffected: `latelier_demo` is still at 0010, and its API and web app answered.

**Recovery, if needed:** restore `latelier_arora_20261223_1323.dump` into a new database and run `v0.12.0` (runbook section 7). The fingerprint `before_20261223_1323.json` lets the restored copy be checked.

### 10A.2: restricted database roles on the live database, 2026-12-23

Approved separately and carried out with [upgrade-0010.md](upgrade-0010.md) step 4, from `D:\Projects\L_Atelier` on `435ced3` (CI passed).

**Before.**
- `latelier_arora` was at 0010 with no other connection, and the live application and workers were stopped.
- The fresh fingerprint matched the post-upgrade one from 10A.1 (40 tables).
- The role names `latelier_migrator` and `latelier_app` were free.

**Backup.**
- `D:\Backups\latelier-live\latelier_arora_20261223_1423.dump` at 0010, with a SHA-256 file and `globals_20261223_1423.sql` (roles, no passwords).
- It was restored into `latelier_rehearsal_10a2`, and the restored copy matched the live database exactly.

**Roles.**
- `latelier_migrator` and `latelier_app` were created with random 43-character passwords, sent as SCRAM-SHA-256 verifiers so the plain password never reached the server.
- `roles.sql` was run. Then, as the migration role, `alembic current` showed 0010 (head) and `app.knowledge_index` ran. `roles.sql` was then run again, and all three steps exited without error.
- The passwords were replaced once the same day, after they appeared in a working session's command output; only the replacements are in use.
- The passwords are in `C:\Users\HP\latelier-live\database_roles.txt`, with a copy of the previous superuser `.env` beside it for administrative work and recovery. The folder is readable by the Windows account only and is outside Git.
- `.env` now sets `DB_USER=latelier_app`, `APP_ENV=production` and `ALLOW_REGISTRATION=false`.
- The `postgres` account, the other databases and the demonstration accounts are unchanged.

**Security, on the live database** (privilege functions and refused attempts, each rolled back; no destructive statement):
- The application role owns none of the 41 tables; all are owned by `latelier_migrator`, which also owns schema `public`. The application role has no TRUNCATE, REFERENCES or TRIGGER privilege on any table, and no CREATE on the schema or the database.
- `alembic_version` is read-only to it, and it cannot insert into or update `platform_admins`.
- It is not a member of `latelier_migrator` or `postgres`, and every role flag (superuser, create role, create database, bypass row security, replication) is false for both new roles.
- Refused with InsufficientPrivilege: CREATE TABLE, SET ROLE to the migration role or to `postgres`, CREATE ROLE, reading `pg_authid`, making itself an administrator, and changing `alembic_version`.
- PUBLIC can no longer connect to `latelier_arora`.
- Authorized work succeeds: through the `orders` view, restaurant 1 sees its 7 orders, restaurants 2 and 3 see none, and a connection with no restaurant set sees none. An update to one of restaurant 1's orders succeeded and was rolled back; moving an order to another restaurant was refused.
- `settings.problems()` on the application's own connection found nothing, and the production start check passed. The application was not started.

**Security, on isolated databases.**
- The full rehearsal probes on `latelier_rehearsal_10a` refused create, alter, drop and truncate of tables, the change to migration history, making itself an administrator, CREATE ROLE, SET ROLE to the migrator, and reading `pg_authid`.
- `deploy/postgres/check_roles.py` passed 33 of 33 checks.

**Integrity.**
- Comparing the fingerprints before and after the role change (`before_roles_20261223_1423.json` and `after_roles_20261223_1423.json`): 40 tables unchanged, none new.
- 3 restaurants, 2 users, 3 memberships and all 2,966 rows are preserved, the revision is still 0010, and no platform administrator exists.
- The demonstration instance was unaffected: `latelier_demo` is still at 0010, and its API (8020) and web app (5174) answered. Nothing listens on 8000 or 8501.

**Notes.**
- PostgreSQL's default PUBLIC CONNECT on the other databases (`postgres`, `latelier_demo` and the rehearsal databases) lets `latelier_app` connect to them, but it can read no table and create nothing in any of them. They were left unchanged, as instructed; revoke that grant when they are tidied.
- Tests and evaluations create throwaway schemas, so from now on they need `DB_NAME` set to a rehearsal database and a superuser login in the environment.

**Recovery, if needed:**
- To go back to the superuser login, restore the saved `.env` copy.
- To go back to before the change, restore `latelier_arora_20261223_1423.dump` into a new database (runbook section 7) and check it against `before_roles_20261223_1423.json`.

### 10A.3: first administrator and local start, 2026-12-23

Approved separately and carried out with [upgrade-0010.md](upgrade-0010.md) steps 5 and 6, from `D:\Projects\L_Atelier` on `2f58472` (CI passed).

**Before.**
- Git was in step with GitHub. `.env` uses `latelier_app` with `APP_ENV=production` and `ALLOW_REGISTRATION=false`.
- Both live backups (`…_1323.dump` and `…_1423.dump`) match their SHA-256 files.
- The fingerprint matched the one taken after the role change: 40 tables unchanged, revision 0010, no administrator.
- The two role passwords that were replaced in 10A.2 are refused by the database, and the current ones are accepted.

**Tenant isolation: what is and is not enforced by the database.**
- None of the 41 tables has row-level security.
- `latelier_app` can read 34 base tables with a `restaurant_id` column directly; for example, `tenant_orders` shows every restaurant's orders whatever restaurant is selected.
- The application reads through 20 views that filter on the session setting `arora.restaurant_id`, which the API sets from the signed-in user's membership. Through the `orders` view, restaurant 1 sees its 7 orders, restaurants 2 and 3 see none, and so does a connection with no restaurant set.
- So isolation holds for requests that go through the API, and it is enforced by the application. The database does not enforce it: code, or anyone holding the `latelier_app` password, can read across restaurants or choose any restaurant id.

**Administrator.**
- Created by the owner of the machine in an interactive PowerShell window, with `python -m app.platform create-admin` run as `latelier_migrator`. The username and password were chosen there and are not recorded here or in Git.
- The database shows exactly one row in `platform_admins` (granted via `console`), one `admin_created` entry in `platform_audit`, and no restaurant membership for the administrator.
- Fingerprint comparison: only `users` (+1), `platform_admins` (+1) and `platform_audit` (+1) changed, and 37 tables are unchanged. The two original user rows match the earlier checksum exactly, and the 3 restaurants and 3 memberships are unchanged.

**Local start, bound to 127.0.0.1 only.**
- API: `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header`, using `.env`.
- Frontend: `npm run build`, then `vite preview` on http://127.0.0.1:4173, forwarding `/api` to port 8000 ([frontend.md](frontend.md)). Caddy is not installed, so this documented local route was used.
- The dashboard and the monitoring worker were not started.
- `/health` and `/health/ready` answer `ok` and `ready`, the version is 0.12.2, `/diagnostics` needs a signed-in user, and registration is refused with 403.
- The API's only database connection is as `latelier_app`.
- The demonstration instance (ports 8020 and 5174, `latelier_demo`) kept running separately.

**Live checks in the browser by the owner of the machine** (administrator only):
- The administrator signs in and sees the three existing restaurants.
- The administrator's registration form and restaurant requests are available, and the restaurants' operational pages are hidden.
- The administration log shows administrative actions, including the creation with `"via": "console"`.
- No live restaurant or invitation was created.

**Existing owners' live checks: pending.** Not done yet: signing in as each owner, seeing the same restaurants and numbers of orders and stock rows, an answer from Ask L'Atelier, and Diagnostics showing Configuration ok.

**Rehearsal checks on a disposable copy** (separate from the live checks above; no live data was used):
- Against `latelier_rehearsal_10a`, with its own production-mode API on port 8030 (stopped afterwards), 31 of 31 HTTP checks passed:
  - existing owners see their own restaurants' records, Ask L'Atelier answers, and Configuration is ok;
  - the administrator lists restaurants and is refused orders (403), creates a restaurant with an owner invitation, and the invitation works once;
  - the new owner belongs only to the new restaurant and cannot see or switch to another;
  - CSV preview writes nothing; staff cannot use Ask L'Atelier or import;
  - a second-restaurant request is approved, and every decision is audited.
- The first run stopped at accepting the invitation, because the script reused a username made by the Phase 10A run. With per-run usernames, all checks passed.

**Open risks, for Phase 10A.4.**
- Isolation between restaurants is enforced by the application only (above). Row-level security, or revoking direct access to the base tables, would make the database enforce it.
- `/health` always reports `"mode": "synthetic_demo"` (a fixed string in `app/main.py`), which is misleading on a live instance.
- `latelier_app` can connect to the other databases through PostgreSQL's default PUBLIC grant, though it can read no table and create nothing in them.
- The demonstration API connects to `latelier_demo` as `postgres`.
- There is no HTTPS or reverse proxy (cookies are Secure, so the application works only on localhost over http), no rate limiting, and no scheduled backup. The dashboard and the worker are not running. Drive C: is 92% full.
- The leftover test schemas, the rehearsal databases and the rehearsal roles are kept.

### 10A.4: security hardening and deployment readiness, 2026-12-23 (rehearsed; nothing applied to live)

On branch `phase-10a4-security-hardening`, from `c096f24`. Development ran in a separate worktree (`D:\Projects\L_Atelier_10a4`), so the running live application never loaded changed code. The audit, the changes, every result and the remaining threats are in [security.md](security.md). The proposed live procedure is in [upgrade-0011.md](upgrade-0011.md).

**Changes:**
- Migration 0011: row-level security on the 29 restaurant tables, and the worker's claim function.
- `roles.sql`: no direct access to the `tenant_` tables; read-only reference data; no deletion of accounts, restaurants, invitations or requests.
- Request limits, a host check, `/health` naming the instance, and no API documentation in production.
- `reset-admin-password` on the console.
- Per-role connection rules for `pg_hba.conf`.
- A Caddyfile with a configurable upstream and a body limit; Compose trusting the proxy's forwarded address.
- `scripts/backup.py` and `deploy/backup-task.ps1`.

**Verified on disposable databases only:**
- **Tests:** backend 552 passed, 8 skipped, plus the files changed later run again; frontend 46 of 46; `check_roles.py` 42 of 42.
- **Upgrade rehearsals:** HTTP acceptance 33 of 33; browser over HTTPS 12 of 12. A restored copy of live passed the full live procedure (40 tables unchanged, 28 of 28 probes), a downgrade and a second upgrade.
- **Demonstration copy:** restricted roles, 10 of 10 checks.
- **Backups and connections:** backup, checksum and restore test passed, and the failure path exits with 1; the connection rules worked on a temporary cluster.

**Read from live, not changed:**
- One backup, `D:\Backups\latelier-live\latelier_arora_20261223_095253.dump`, with a restore test (41 tables identical) and retention off. The folder gained `backup_status.json` and `backup.log`.
- The check that both replaced role passwords are refused.

**Cleanup candidates (nothing deleted):**
- Databases:
  - `latelier_rehearsal` (53 MB);
  - `latelier_rehearsal_10a`, `_10a1`, `_10a2` and `_10a4` (22 MB each);
  - `latelier_demo_rehearsal_10a4` (11 MB).
- Roles: `latelier_r10a_*`, `latelier_r10a4_*` and `latelier_demo_r_*`.
- Leftover test schemas: six each in `latelier_arora`, `latelier_rehearsal` and `latelier_rehearsal_10a`, also copied into the restored rehearsals.
- Files and folders:
  - the stopped temporary cluster `D:\Rehearsal\pg-hba-10a4` (73 MB);
  - `D:\Tools\caddy-2.11.9` (68 MB);
  - the session scratch folder, which holds the Chrome test profile and Caddy's internal test certificate authority, including its private key;
  - `D:\Backups\latelier-rehearsal-10a4`, which holds the rehearsal archives, a copy of the demonstration data and the rehearsal role passwords;
  - the worktree, whose `.env` holds the superuser password and is readable by the Windows account only.
- Disk: C: is 89% full (30 GB free); D: has 144 GB free.

**Blockers before a pilot**, each needing approval:
1. Apply migration 0011 and the new `roles.sql` to live, with the new code.
2. Apply the connection rules.
3. Schedule backups.
4. Give the demonstration instance its own roles.
5. Run the API, worker and Caddy as services.
6. Get a host name, a certificate and an open firewall.

Also open: the limits are per process, there is no second factor, no penetration test and no dependency scan; the existing owners' live browser checks from 10A.3 are still pending.

### 10A.5: live security upgrade to migration 0011, 2026-12-23

Approved separately and carried out with [upgrade-0011.md](upgrade-0011.md), steps 1 to 5, using `dfa7567` (CI run 51306163908 passed).

**Before:**
- Both worktrees were clean and in step with GitHub, and `latelier_arora` was at 0010 with no row-level security.
- PostgreSQL was healthy. D: had 144 GB free, C: 30 GB (89% full), and 4.3 GB of RAM was free.
- The live API and frontend were stopped, and no connection to `latelier_arora` remained. No worker was running.

**Backup and rehearsal:**
- The backup is `D:\Backups\latelier-live\latelier_arora_20261223_102332.dump` (894 KB, readable by the Windows account only). Its SHA-256 file checks out, and its restore test matched 41 of 41 tables.
- The full fingerprint is `before_0011_20261223_102332.json`.
- A copy restored into `latelier_rehearsal_10a5`, with its own roles, was identical to live. Migration 0011 and `roles.sql` there left 40 tables unchanged, and all probes passed: refusals, no rows without a restaurant, each restaurant's own rows, the production start check and the worker.

**Live upgrade:**
- As `latelier_migrator`: `alembic current` showed 0010; `upgrade head` and `app.knowledge_index` ran; `alembic current` showed **0011 (head)**.
- `roles.sql` ran as `postgres` without error.
- Fingerprints before and after: **40 tables unchanged, none new**. That covers 3 restaurants, 3 users (2 owners and the administrator), 3 memberships, the documents, the memories and all 2,977 rows; only `alembic_version` changed.

**Live security checks, 36 of 36.** These used privilege lookups and refused or rolled-back statements only; nothing destructive was attempted.
- Row-level security with a policy on exactly the 29 restaurant tables. The five unfiltered tables are the global ones: sessions, memberships, invitations, restaurant requests and the administration log.
- Both functions are present, and PUBLIC cannot run the worker's claim function.
- `latelier_app`:
  - has no right on any of the 20 `tenant_` tables;
  - cannot write the reference tables;
  - cannot delete accounts, restaurants, invitations or requests;
  - cannot change the migration history, the administrators or the administration log;
  - has no TRUNCATE or CREATE anywhere and no special attributes, and is not a member of the migrator.
- PUBLIC cannot connect, and `latelier_migrator` owns every table.
- Refused for `latelier_app`: reading `tenant_orders`, reading `pg_authid`, and switching to the migrator.
- With no restaurant selected, the nine checked tables and views show nothing. With a restaurant selected:
  - restaurant 1 sees its 7 orders and 6 stock rows;
  - restaurant 2 sees no orders and its 4 stock rows;
  - restaurant 3 sees nothing;
  - none sees another restaurant's memories.
- A no-op update through the view succeeded and was rolled back, and the worker's claim function ran.

**Application:**
- The `dfa7567` code runs from `D:\Projects\L_Atelier` (detached at that commit). The frontend was rebuilt, and both are bound to 127.0.0.1: the API at http://127.0.0.1:8000, the frontend at http://127.0.0.1:4173.
- `.env` gained `LATELIER_INSTANCE=live`, `ALLOWED_HOSTS=127.0.0.1,localhost` and `RATE_LIMITS=` (the defaults).
- Results:
  - `/health` reports `"mode": "live", "environment": "production"`, and `/health/ready` is ready;
  - registration answers 403;
  - `/docs`, `/redoc` and `/openapi.json` answer 404;
  - a foreign Host header gets 400;
  - signed-out requests get 401;
  - the API's only database connection is as `latelier_app`.
- **A defect found and worked around.** With the settings only in `.env`, the first start served the API documentation and accepted any Host header. `.env` is loaded when the database connection opens, after the app has read those two settings.
  - That process was stopped and the same code restarted with the non-secret settings also in its environment, as in the rehearsal; then every check above passed.
  - The production start check, the database role, `/health` and the limits were never affected.
  - Fix proposed for the next phase: load `.env` before the settings are read.
- The old application was not started against 0011.
- **Administrator sign-in in the browser: pending.** It needs the administrator's password.

**Unchanged:** the demonstration instance (`latelier_demo` at 0010 without row-level security, API on 8020 and web app on 5174), every earlier backup, the benchmarks, the rehearsal databases and the leftover schemas.

**Residual risk (unchanged):** anyone holding the shared `latelier_app` password can still create sessions and choose any restaurant context, so they can read and change any restaurant's data the role reaches. Row-level security protects against application mistakes, not against stolen application credentials ([security.md](security.md)).

**Recovery, if needed:**
1. Stop the API and the frontend.
2. As `latelier_migrator`, run `alembic downgrade 0010` (rehearsed twice, rows unchanged).
3. Run the `roles.sql` from `c096f24`.
4. Start the `c096f24` code.

Or restore `latelier_arora_20261223_102332.dump` into a new database and check it against `before_0011_20261223_102332.json`. Never run the `c096f24` code against 0011.

### 10A.5.1: settings loaded before the app is built, 2026-12-23

**Root cause:**
- `app/main.py` builds the app when it is imported (`app = create_app()`). That reads `APP_ENV`, to decide whether to publish `/docs`, `/redoc` and `/openapi.json`, and `ALLOWED_HOSTS`, to add the host check.
- `.env` was read only inside `database_engine()`, which runs in the startup hook, later. So with those settings only in `.env`, the documentation was published and any Host header accepted.
- `RATE_LIMITS` was read at the same point but its defaults applied anyway, and the production start check, `/health` and the database settings were read later.
- The 10A.4 rehearsal set the settings in the process, which hid the defect.

**Fix (`ae76aac`):**
- `app/settings.py` reads the settings file when first imported, before `app/main.py` builds the app. The same function serves the database connection and the Ollama client.
- Variables already set in the process still win (`override=False`).
- `LATELIER_ENV_FILE` can name another file; the default is `.env` in the repository root.

**Regression tests** (`tests/test_configuration_loading.py`): each starts a fresh process with every security variable removed and only a test settings file.
- From the file alone: production, registration closed, documentation 404, a foreign host 400, and the sign-in limit answering 429 on the third attempt.
- Process variables override the file.
- Without a file the defaults apply.
- Against the code before the fix, 2 of the 3 tests fail.

**Verified:**
- Targeted suites 87 passed, 4 skipped; `check_roles.py` 42 of 42; CI run 51314002499 passed.
- A fresh uvicorn configured only by a settings file, against the disposable `latelier_rehearsal_10a5` as its application role in production:
  - ready;
  - documentation 404 and a foreign host 400;
  - registration 403 and signed-out requests 401;
  - the sign-in limit answering 429 after 20 attempts.

**Live:**
- The API was restarted from `D:\Projects\L_Atelier` (detached at `ae76aac`) with the plain command and no settings in its process.
- Results:
  - `/health` reports `live`/`production`, and ready passes;
  - documentation 404 and a foreign host 400;
  - registration 403 and signed-out requests 401;
  - 21 sign-in requests with empty bodies, rejected before any database access, ended in 429.
- The frontend on 4173 was unchanged and kept working.
- The database is still at 0011 with 1 administrator, 3 users, 3 restaurants and 3 memberships. Its only application connection is as `latelier_app`, and all 36 non-destructive role checks still pass.
- The demonstration instance is unchanged.

**Browser checks:**
- Administrator, after the upgrade, as reported by the owner of the machine: passed. All three restaurants are visible, the administration log works, and the restaurants' operational pages stay hidden.
- Existing owners: pending.

### 10A.6: final infrastructure configuration, 2026-12-23

Approved local changes only: no public deployment, no firewall change, no new migration on live, no deletion. Commits `4091fd2`, `480b0c3`, `59958d2` and `f4b9a00` (scripts and deployment files only: `app/`, `migrations/` and `frontend/` are identical to `ae76aac`), then this record. Procedures: [operations.md](operations.md), sections "Scheduled backups", "Services on Windows", "Database connection rules" and "Recovery".

**Before any change**
- **Git and CI:** all three checkouts were clean, and the branch was in sync with `origin`. CI on `c8d9f76` had passed (run 51317609227).
- **Services:** all four answered (live API 8000 `live/production`, live web 4173, demo API 8020, demo web 5174).
- **Backups:** the five earlier live archives matched their SHA-256 files.
- **Live fingerprint:** compared with the one taken after the 0011 upgrade, 39 tables were unchanged. `platform_audit` grew from 10 to 23 rows, all from the administrator's browser checks (`list_restaurants` 10, `list_requests` 10, `read_audit` 2, plus `admin_created`).
- **Disk and memory:** C: 29.8 GB free, D: 144 GB free, RAM 4.7 of 15.6 GB free.

**PostgreSQL connection rules**
- **Backup:** `pg_hba.conf` was backed up to `D:\Backups\latelier-infra\pg_hba.conf.before_10a6_20261223_165636` (SHA-256 `5A99C488…1E97`).
- **Rehearsal:** the final block was tested on the temporary cluster `D:\Rehearsal\pg-hba-10a4`: 52 of 52 checks passed, the restore-database patterns parsed, and a look-alike name was refused. The cluster was then stopped, with its previous rules put back.
- **Live:** the file was written and validated through `pg_hba_file_rules` (26 rules, 0 errors), then reloaded.
- **Live checks:** 48 of 48 passed, over 127.0.0.1 and ::1:
  - each application role reached its own database and was refused elsewhere (`latelier_app` → `latelier_demo`, `postgres` and `latelier_rehearsal`; the demo roles → `latelier_arora`; rehearsal roles → live and demo);
  - `latelier_backup` reached only `postgres`, `latelier_arora` and `latelier_demo`;
  - `postgres` kept its access.
- **After the reload:** both APIs answered `/health/ready`.
- **Rollback:** documented in operations.md.

**Demonstration environment**
- **Backup:** `D:\Backups\latelier-demo\latelier_demo_20261223_113052.dump` (revision 0010), with a restore test: 41 of 41 tables identical.
- **Rehearsal** on a new copy, `latelier_demo_rehearsal_10a6`, with the roles `latelier_demo_r6_*`. The procedure was the 10A.5 live one: `roles.sql`, then the migration as the migration role, then `app.knowledge_index`, then `roles.sql` again. Result: 40 tables unchanged (only `alembic_version` changed), and 10 of 10 application checks passed under the restricted role.
- **Applied to `latelier_demo`:**
  - the demo API was stopped first, so the old code never ran against 0011;
  - the new roles `latelier_demo_migrator` and `latelier_demo_app` were given SCRAM verifiers computed on the client. Their passwords are in `C:\Users\HP\latelier-live\demo_database_roles.txt` and the API's settings in `C:\Users\HP\latelier-live\demo.env`, both readable only by `HP` and outside Git;
  - the same procedure followed.
- **Result:** revision 0011, and 40 tables unchanged, including `users`: all demonstration accounts and passwords are preserved (227 rows: 2 restaurants, 9 users, 7 memberships). 10 of 10 checks passed. The sessions minted for the checks were removed again.
- **Code:** `D:\Projects\L_Atelier_94` is now a detached checkout of the same commit as the live folder. The demo frontend was rebuilt; its code is unchanged since `f8d603b`.
- **Settings:** `APP_ENV=production`, `LATELIER_INSTANCE=demo`, `ALLOWED_HOSTS=127.0.0.1,localhost`, and registration closed. Under the old code the demo accepted registration (an empty request got 422, not 403).
- **Checked over HTTP:** health reports `demo/production`, `/docs` gives 404, a foreign `Host` gives 400, and `/auth/options` through 5174 reports registration off.

**Automated backups**
- **New files:** `deploy/postgres/backup_role.sql` (the role `latelier_backup`: SELECT and BYPASSRLS, CREATEDB, no write) and the `scripts/backup.py --template` option. pgvector is not a trusted extension, so the restore test copies `latelier_restore_template`, prepared once by the superuser.
- **Rehearsal** on `latelier_rehearsal_10a5`, as `latelier_r10a6_backup`: 12 of 12 checks passed. These covered the backup with a restore test (41 of 41 tables), `sha256sum -c`, the owner-only file rights, and exit 1 with a status report for a wrong password. The role sees every row of `tenant_orders`, `kb_document` and `auth_sessions`, and is refused UPDATE, DELETE and CREATE. No restore database was left behind. The script was then made safe to run twice, and the second run also passed 12 of 12.
- **Live:** `latelier_backup` was created with a SCRAM verifier and granted on `latelier_arora` and `latelier_demo`. Its settings are in `C:\Users\HP\latelier-live\backup.env`, readable only by `HP`.
- **Defect found and fixed:** the first scheduled live run failed with exit 1. The restore test passed, but cleaning up with `DROP DATABASE … WITH (FORCE)` needs the right to signal the autovacuum worker that had started on the new copy. `59958d2` now drops the database without FORCE, which stops autovacuum by itself, and retries while a session leaves. Two manual runs and the scheduled runs then passed. The database `latelier_arora_restore_20261223_114710`, left by the failed cleanup, was kept, as no database may be deleted in this phase. It held a copy of live data that only `latelier_backup` and `postgres` could reach. It was dropped with approval the same day (see the cleanup below).
- **Schedule:** `LAtelier Backup Live` runs daily at 02:30 and `LAtelier Backup Demo` at 02:45, into `D:\Backups\latelier-auto` (readable only by `HP`), with a restore test. Retention is 30 days, keeping at least 7 archives per database, and applies only to that folder.
- **Started by hand:** both tasks gave last result 0, revision 0011, with restore tests at 41 of 41 tables.
- **Failure reporting:** a run with a wrong password through `backup-task.ps1` exited 1 and wrote `ok: false` with the error to `backup_status.json` and `backup.log`.
- **Checksums:** all 8 archives in the folder matched.

**Persistent services**
- **New files:** `deploy/windows/run-service.ps1`, which supervises one server: it starts it again after 10 seconds, refuses a second supervisor through a mutex, and waits when the port is in use. `deploy/windows/services.ps1` installs, starts, stops, restarts, shows the status of and uninstalls the tasks.
- **Tasks:** four scheduled tasks for `HP` (at sign-in, no time limit, restart on failure, allowed on battery). No administrator rights were needed. The servers this session had started by hand were stopped first, and the ports were free before the tasks started.
- **Checks:**
  - each port has one listener, on 127.0.0.1;
  - killing the live API process brought a new healthy one in about 20 seconds;
  - starting a running task again added no second listener;
  - restarting the demo frontend alone left the live API's process unchanged.
- **Defect found and fixed:** the demonstration API task first failed because `D:\Projects\L_Atelier_94` has no `.venv`, and the account's own Python lacks the packages. `480b0c3` added `-Python`, and the demo uses the live folder's environment. A missing environment is now logged and not retried.
- **Defect found and fixed:** the final status check showed all four supervisors gone, with last result `0xC000013A` (console closed), while their servers kept running. On this Windows 11 build, Windows Terminal hosts console programs, and `-WindowStyle Hidden` does not hide them, so each supervisor had a visible window that was then closed. `f4b9a00` made three changes:
  - the supervisors start through `conhost.exe --headless`, with no window;
  - a supervisor adopts and watches a server of its own kind already on its port;
  - every service task has a 5-minute repeat trigger as well as the sign-in trigger.

  The backup tasks keep `powershell.exe`, because `conhost` returns 0 whatever its child returns, which was tested.
- **After the fix:**
  - the new supervisors adopted the four running servers without restarting them, with no visible window;
  - a killed adopted live API was healthy again after 36 seconds;
  - a killed supervisor came back through its task and adopted its server;
  - the demo backup task still reported 0.
- **Worker:** prepared, not enabled on live. It was tested only on the disposable `latelier_rehearsal_10a5`, as its restricted role. After a due `monitor_config` row was added there, the supervised worker ran 1 scan, opened 2 alerts and 2 proposals, and moved `next_run` forward. A second supervisor for it exited at once. Enabling it on `latelier_arora` needs approval.

**Security verification**
- **Dependencies:**
  - `npm audit`: 0 vulnerabilities, for production and for all packages.
  - `pip-audit`, in a separate scratch environment, on the frozen live environment: 1 finding, Pillow 13.0.0 (CVE-2026-137940, GHSA-rr9w-vmjp-9cg9: ImageMath integer division can crash on a crafted TIFF). It has no fixed version. Pillow comes only through Streamlit, and no file in `app/` or `scripts/` imports it. Accepted until a fix exists.
- **Live database:** the 36 non-destructive checks from 10A.5 passed 36 of 36.
- **Live HTTP:**
  - `/docs`, `/redoc` and `/openapi.json` give 404, a foreign `Host` gives 400, and registration gives 403;
  - 10 failed sign-ins for one username give 429 (the per-username pause);
  - 20 sign-in requests from one address are allowed and the 21st gives 429 (checked on the disposable database with different usernames).
- **Sessions and passwords:** sessions last 8 hours, in HttpOnly, Secure, SameSite=Strict cookies. Passwords need at least 12 characters.
- **Local HTTPS:** `caddy validate` accepted `deploy/Caddyfile`. A loopback-only Caddy, with internal certificates and no change to the trust store, served the live API and the frontend over HTTPS, with HSTS, CSP and nosniff headers and a 308 redirect from HTTP. It was stopped afterwards.
- **Credential storage:**
  - the vault files are readable only by `HP`;
  - `D:\Projects\L_Atelier_94\.env`, which holds the superuser password and is no longer used by the demo, was readable by all local users and is now restricted to `HP`;
  - `D:\Backups\latelier` (two 0008 archives) is now restricted to `HP` too, and its checksums still match.
- **Found, not changed:** inbound firewall allow rules for `python.exe` and `node.exe` on the Public profile, which existed before this phase. They are harmless while every server binds 127.0.0.1. PostgreSQL listens on all addresses; only loopback rules exist, and no firewall rule admits it.

**Created for rehearsal and kept:** the database `latelier_demo_rehearsal_10a6`, the roles `latelier_demo_r6_app`, `latelier_demo_r6_migrator` and `latelier_r10a6_backup`, the folder `D:\Backups\latelier-rehearsal-10a6`, and one `monitor_config` row in `latelier_rehearsal_10a5`. `latelier_restore_template` is part of the backup set-up.

**Remaining risks and pending checks**
- One shared application credential per instance: whoever holds the `latelier_app` password can still choose any restaurant context and create sessions (docs/security.md).
- No second factor, and no independent penetration test.
- The owner browser checks are still pending, for both the live owners and the demonstration accounts after this upgrade.
- The tasks run only while `HP` is signed in. Backups are not encrypted and not copied to another device.
- PostgreSQL's `listen_addresses` is still `*`, which needs an administrator to change.
- Pillow has no fix yet, and the limits are kept in one process.

**Cleanup, 2026-12-23 (approved):** the database `latelier_arora_restore_20261223_114710` was dropped, and nothing else. Checks before the drop:
- **Origin:** its name matches the archive `latelier_arora_20261223_114710.dump`. `backup.log` records that run's failure, and the server log records the refused `DROP … WITH (FORCE)` of exactly this database. It was owned by `latelier_backup`.
- **Nothing depended on it:** no connection was open, no scheduled task, settings file or credential file named it, and it was not a template.
- **No unique data:** in all 41 tables, the rows inserted equalled the rows present, with no update or delete since the restore. Compared with live, 39 tables were identical. The one difference was live's newer administration-log rows (23 against 25), so the copy held only older data that live and the backups already have.
- **Backup:** its archive matched its SHA-256 and lists 41 tables of data, and newer verified archives exist in `D:\Backups\latelier-auto`.

It was dropped as `postgres` without FORCE. Afterwards 14 databases remained, and the database list differed only by that name. No role, schema, backup, source file or credential was changed. The live and demonstration APIs and frontends all answered (`/health/ready` 200, `live/production` and `demo/production`).

## 10A.7: final security and local deployment verification, 2026-12-23

No database, schema, backup, restaurant record or credential was deleted or changed. The firewall and the PostgreSQL service were not touched, the worker stays off on live, and nothing was deployed publicly. New files: `deploy/windows/postgres-localhost.ps1` (prepared here, applied afterwards: see the end of this phase), `services.ps1 -Action maintenance | resume`, and [acceptance.md](acceptance.md).

**Current state**
- **Git:** all three checkouts at `5053db1`, clean.
- **Revisions:** `latelier_arora` and `latelier_demo` both at 0011.
- **Services:** the four services ran with one listener each, on 127.0.0.1, with four supervisors. Both backup tasks had last result 0, and the first scheduled runs are at 02:30 and 02:45.
- **Disk and memory:** C: 30.1 GB and D: 143.9 GB free; RAM 3.7 of 15.6 GB free.

**PostgreSQL network**
- **What it listens on:** `0.0.0.0:5432` and `[::]:5432` (`listen_addresses = '*'` in `postgresql.conf`). Every client connection came from `::1`: `latelier_app` (2), `latelier_demo_app` (1) and `postgres` (1). No external program depends on it.
- **Firewall:** none of the 460 inbound rules names PostgreSQL or port 5432 (read with `netsh`; the port-filter cmdlet needs an administrator), and inbound traffic is blocked by default. There is no unnecessary PostgreSQL rule to remove.
- **Unrelated broad rules, reported only:** inbound allow rules on any port, Public profile, for `python311\python.exe`, `C:\Program Files\nodejs\node.exe` and a Node.js copy under `%LOCALAPPDATA%\Temp\n24`.
- **Backup:** `postgresql.conf`, `postgresql.auto.conf` (empty) and `pg_hba.conf` were copied to `D:\Backups\latelier-infra\*.before_10a7_20261223_185510`.
- **Prepared:** `deploy/windows/postgres-localhost.ps1 -Action apply | rollback`, for an elevated PowerShell (operations.md, "Database connection rules"). It was applied later the same day: see "Loopback-only PostgreSQL, applied" below.
- **Rehearsed:** the temporary cluster, started with `listen_addresses=localhost`, listened on `127.0.0.1` and `[::1]` only, accepted connections on both, and was stopped.
- **Maintenance mode:** tested on `LAtelier Demo Web`. The task was disabled and its server stopped, and a manual start was refused. 151 s later, after the 5-minute trigger had passed, there was still no listener and no supervisor. The live API stayed healthy throughout. `resume` brought back one listener, healthy.

**Application security**
- **Live database:** the 36 non-destructive checks (restricted roles, row-level security, refused reads and role changes) passed 36 of 36. `check_roles.py` exited 0.
- **Both APIs:** `/docs`, `/openapi.json` and `/redoc` give 404, a foreign `Host` gives 400, and registration gives 403 (`/auth/options` reports it off). Health reports `live/production` on 8000 and `demo/production` on 8020.
- **Request limits:**
  - on the demo, the per-address sign-in limit allowed 20 requests (one registration probe and 19 sign-ins) and refused the 21st with 429;
  - the per-username pause (10 failures) was verified in 10A.6.
- **Dependencies:** `npm audit` found 0 vulnerabilities. `pip-audit` found only Pillow 13.0.0 (CVE-2026-137940), still without a fix: accepted, as in 10A.6.
- **Secrets:** the six stored database passwords appear in no commit of any branch (`git log --all -S`, counts only). No `.env`, role file, dump or key is tracked, and `.env` is ignored.

**Acceptance**
- **Live accounts:** one administrator with no membership, and two owners: one of restaurants 1 and 2, one of restaurant 3 (corrected on 2026-12-24; this said three owners). Live has no kitchen or service accounts.
- **Administrator browser check:** passed earlier (10A.5.1, reported by the project owner).
- **Owners' browser checks:** pending. The steps are in [acceptance.md](acceptance.md).
- **Demo, through the running demo API** with test sessions created and removed by the script: 72 of 72 checks passed. These covered, for every membership and the administrator:
  - GET access to inventory, orders, tables, stations, kitchen analytics and the platform pages;
  - inventory limited to the member's own restaurant;
  - kitchen staff refused POST, while others reach validation only (invalid bodies, so nothing was created);
  - switching to another restaurant refused, and a tampered session refused;
  - the administrator refused restaurant data, and no session gives 401.
- **Demo data after the checks:** `platform_audit` gained 8 rows, the record of the platform-page requests; the other 39 tables are unchanged.
- **Demo browser checks:** pending.

**Operational reliability**
- **Recovery:** verified in 10A.6 (a killed server is back in 20 to 36 s; a stopped supervisor returns through the 5-minute trigger and adopts its server). Maintenance mode was verified here.
- **Backups:**
  - scheduled daily with restore tests;
  - retention of 30 days, keeping at least 7, in `D:\Backups\latelier-auto` only;
  - restore procedure in operations.md, "Restore";
  - the first unattended runs are due at 02:30 and 02:45 on 2026-12-24, so check `services.ps1 -Action status` afterwards.

**Release readiness for `v0.13.0`:** ready as a release candidate, not yet for the tag.
- **Done:**
  - CI passes;
  - every automated check above passes;
  - live and demo run the same verified commit;
  - backups, restricted roles, row-level security, connection rules and supervised services are in place.
- **Before tagging:**
  1. The existing owners complete the live checks in acceptance.md.
  2. The demonstration accounts are checked in the browser.
  3. `phase-10a4-security-hardening` is merged into `main` through a pull request.
- **Recommended, not blocking a local release:**
  - review the broad Python and Node.js firewall rules;
  - confirm the first unattended backups.
- **Still open for any wider deployment:** the shared application credential, no second factor, no independent penetration test, unencrypted backups with no off-machine copy, services tied to the signed-in account, and Pillow without a fix.

**Loopback-only PostgreSQL, applied (2026-12-23 22:57, with approval)**
- **Before:** the three configuration files matched their 10A.7 backups. Every client connected over `::1`, and every settings file uses `localhost`. No backup, restore or migration was running.
- **First attempt:** stopped before changing anything. Windows PowerShell 5.1 left `$PSScriptRoot` empty in a parameter default, so the path to `services.ps1` could not be built. The second run passed `-Services` explicitly. The script now sets the path in its body.
- **Applied:** new backups `D:\Backups\latelier-infra\*.before_apply_20261223_225755`; all six tasks in maintenance; `listen_addresses = 'localhost'`; service restarted; tasks resumed. No rollback was needed.
- **Listening:** 127.0.0.1 and ::1 only. Port 5432 is unreachable on this machine's other IPv4 addresses. `pg_hba.conf` has no errors and was not changed. No firewall rule was changed.
- **Data:** live and demo are at `0011`. The row count and content hash of every table in both databases are identical before and after.
- **Services:** all four healthy (200), each with one listener on 127.0.0.1. Both backup tasks are enabled. Requests without a session get 401, and the API description pages give 404.
- **Role isolation:** each application role connects to its own database over both addresses and is rejected by the other's. Neither is a superuser or bypasses row-level security, reads inventory without a tenant (0 rows), creates roles, or writes `alembic_version`. The 72 signed-in demo checks were not repeated.

## Phase 10A.8: post-merge verification and release preparation, 2026-12-23

- **Merge:** pull request #9 is in `main` as `32bef94`, with the same content as the verified commit `c89eaf4`. CI passed on `32bef94`. No pushed phase branch has a commit missing from `main`.
- **Benchmarks:** no file was deleted since `v0.12.2`, and no evaluation or result file changed. Nothing was rerun or retrained.
- **Running system:** PostgreSQL listens on 127.0.0.1 and ::1 only. Live and demo are at `0011`. All four services are healthy, on 127.0.0.1. Both backup tasks are enabled and last succeeded on 2026-12-23; their first unattended runs are due at 02:30 and 02:45 on 2026-12-24.
- **Acceptance checklist:** [acceptance.md](acceptance.md) now has separate steps per role, taken from the menu rules in `frontend/src/nav.ts`. The earlier version wrongly told kitchen staff to open Menu, and waiters to open Menu and Tables. All manual checks except the live administrator's are still pending.
- **Documentation:** statements that migrations 0010 and 0011 were not live were corrected in permissions, security, operations and upgrade-0010.

**Resumed on 2026-12-24**
- **Merged since:** pull request #10 (`cd0ec9b`), with the same content as `c9074e7`. CI passed on it.
- **State:** live at `c9074e7`, demonstration at `c89eaf4` (they differ only in documentation and the backup launcher). All four services are healthy, PostgreSQL listens on 127.0.0.1 and ::1 only, and both databases are at `0011`. The row counts of all live tables were the same before and after the checks below.
- **Backups:** all 14 archives in `D:\Backups\latelier-auto` match their SHA-256 files. The latest live and demonstration runs each restored 41 of 41 tables identically. The demonstration backup started at 02:45:05, as scheduled. The computer slept from 02:05 to 02:43, so no live backup ran at 02:30; one ran at 02:49, after it woke. Task Scheduler's history is off, so what started that run is not recorded.
- **Hidden launcher:** both tasks use it, and their last runs (02:53 and 02:54) ended with result 0. Its first run at the scheduled times is due on 2026-12-25.
- **Browser run on the demonstration site:** sections A to F of [acceptance.md](acceptance.md) for all 8 accounts, scripted in Chrome. Start page, menu, refused pages, one restaurant per account, order placed, cancelled, started and completed, access rules, sign-out and Back all behaved as expected, except for the defect below. An import added one table to Demo Cafe B, and an invalid file was refused. The run left four more orders in Demo Bistro A; order 8 is pending.
- **Ask L'Atelier:** 14 questions as the two demonstration owners. Stock figures matched the records, a delete request and a question about the other restaurant were refused, and missing sales, shifts and weather were named as missing. One weak answer: "Which orders got cancelled?" gives the number per status and does not list the orders. No model call was needed, so this did not test the language model.
- **Defect found and corrected:** when the site had been loaded more than once in a tab, Back after signing out brought back the signed-in page with its data, because Chrome keeps whole pages in memory. The session itself had ended, and the server refused its requests. A restored page is now hidden and loaded again (`frontend/src/lib/restore.ts`). It was reproduced on the running demonstration site and passed with the corrected build on a separate port. Live and demonstration have run the corrected build since the update below.

**Merged and updated (2026-12-24, with approval)**
- **Merge:** pull request #11 is in `main` as `e32d102`. Both CI jobs passed before and after the merge.
- **Update:** live and demonstration run `e32d102`, after less than a minute of downtime. The contents of all 40 data tables in each database were identical before and after.
- **Back after signing out:** passed in Chrome on the demonstration site, signed in. On live, the script checked only the sign-in page; the owner of restaurants 1 and 2 then confirmed the signed-in case.
- **Recovery:** the demonstration web server was stopped on purpose and was back in 13 s. Both backup tasks are enabled for 02:30 and 02:45.

**Scheduled backups, 2026-12-25:** live started at 02:30:01 and demonstration at 02:45:01, both through the hidden launcher, with result 0. Each restore test found 41 of 41 tables identical, and all 16 archives match their SHA-256 files.

**Before tagging `v0.13.0`**
1. A person checks the remaining demonstration accounts ([acceptance.md](acceptance.md)).
2. The release itself is approved, as a local release with the open check below.

**Open check:** the live owner of restaurant 3 has not done the browser checks, because the account's password is unavailable and no live credential was reset. Manual acceptance is therefore incomplete. The check is required before any external client is onboarded.

**Release procedure** (each merge, and the tag, needs approval)
1. On a branch from `main`, set the version. Then update README, HANDOFF and roadmap, and merge through a pull request once CI passes:

   ```powershell
   npm --prefix frontend version 0.13.0 --no-git-tag-version   # package.json and the lock file
   # app/main.py: version="0.13.0"
   python frontend/scripts/export_openapi.py                   # frontend/openapi.json
   ```

2. Update both folders. No migration is involved:

   ```powershell
   $s = "D:\Projects\L_Atelier\deploy\windows\services.ps1"
   powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action maintenance
   git -C D:\Projects\L_Atelier fetch origin
   foreach ($d in "D:\Projects\L_Atelier", "D:\Projects\L_Atelier_94") { git -C $d checkout --detach origin/main; npm --prefix "$d\frontend" run build }
   powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action resume
   powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action status
   ```

3. Tag the merge commit and publish:

   ```powershell
   git tag -a v0.13.0 origin/main -m "v0.13.0"
   git push origin v0.13.0
   gh release create v0.13.0 --verify-tag --title "v0.13.0" --notes-file NOTES.md
   ```

**Rollback:** both folders go back to `c9074e7` with the commands of step 2. The schema stays at `0011`.

### Release `v0.13.0`, published 2026-12-25

Phase 10A since `v0.12.2`. The owner approved the release from commit `5946664`, with step 1 of "Before tagging" and the open check above still outstanding. It is a local stable release; manual acceptance is not complete.

- **Tag and release:** annotated tag `v0.13.0` on `5946664`, not on `origin/main`, because pull request #14 (Phase 10B.0) had been merged by then.
- **Live and demonstration:** both folders moved from `e32d102` to `5946664`, without a migration, in under two minutes. All 41 tables of both databases were identical before and after. Rollback point: `e32d102`.

- **Security:** row-level security on every restaurant table (migration 0011), restricted database roles, narrower grants, connection rules, PostgreSQL on localhost only, request limits, host check, and production start checks.
- **Operations:** daily backups with restore tests, supervised services that restart by themselves, maintenance mode, and a separate demonstration instance with its own roles.
- **Corrected:** Back after signing out no longer shows the last signed-in page.
- **Upgrading from `v0.12.2`:** back up first, then follow [upgrade-0010.md](upgrade-0010.md) and [upgrade-0011.md](upgrade-0011.md). The live and demonstration databases on this machine are already at 0011.
- **Known limits:** one shared application credential, no second factor, no independent penetration test, unencrypted backups with no copy on another device, services that run only while the Windows account is signed in, and one Pillow advisory without a fix at the last scan (2026-12-23).
- **Benchmarks:** none was rerun, and no model was retrained.

## Phase 10B.0: client experience, 2026-12-25

Branch `phase-10b0-client-experience`, from `bcd1c34`, merged into `main` through pull request #14 (`a52258f`). Not released, and not on the live or demonstration site. Proposed version: `v0.14.0`, after `v0.13.0`. No migration, no new dependency, no model retrained.

**What changed**
- **Ask L'Atelier** understands more everyday wording, answers first, and shows readable dates. The page suggests questions from the restaurant's records and links to the page where the subject continues.
- **Smart Planning** starts from eight goals, for example "Prepare for tonight's service" (`/agents/goals`). The plan lists what to do, why, and what is unknown. The order of work of the open orders still comes from collaborative planning and can be sent for approval.
- **Try a Scenario** offers six situations. "No new orders" is now zero; before, it fell back to the scenario's own rate. Questions that are not about staff assume the minimum team (`minimum_staff`) and say so.
- **Restaurant Simulator** has five steps and compares the change with today. **Kitchen Order Planning** uses everyday names.
- **Every page** follows one design system, with six menu sections, larger touch targets and shorter phone pages. Data setup is guided, and the minimum team is a form instead of JSON.
- What each page is for: [client-experience.md](client-experience.md). Design rules: [design-system.md](design-system.md).

**Defects found and corrected on the way**
- A scenario with zero new orders ran with the scenario's own rate.
- A question about fewer customers was answered with "no order finished" because a waiter was missing at that moment.
- A plan advised starting orders and holding them for staff at the same time.
- Line charts joined points in the order received, not in time order.
- "Settings saved" disappeared at once, and approving a suggestion gave no confirmation.

**Checks, all on isolated databases with invented data**

| Check | Result |
|---|---|
| Backend suite | 619 passed, 8 skipped, 0 failed |
| Frontend: types, lint, build | no errors |
| Frontend tests | 54 passed |
| Browser suite, on throwaway stacks | 63 of 63 |
| Everyday questions, first run on unseen sets | 25 of 33 (before: 17) and 30 of 36 (before: 22) |

The browser suite covers the six roles, separation between restaurants, sessions, sign-out, both themes, contrast, keyboard entry, 360 to 1920 px, and one question read by the local model.

**To know before an update**
- Corrected in Phase 10B.0.1: suggestions from an earlier version could not be approved, and the goal plan and the order of work named different amounts to reorder.
- Not done: tests with restaurant staff, a screen reader, other browsers than Chrome, and real phones. Phone widths were emulated.
- Future work that needs a schema change: recording when an order is served, linking past sales to menu dishes, and expected arrivals from the restaurant's own order times.

## Phase 10B.0.1: product polish and reliability, 2026-12-25

Branch `phase-10b0-product-polish`, from `a52258f`, merged into `main` through pull request #15 (`dcd358b`). Not released, and not on the live or demonstration site. No migration, no new dependency, no model retrained. Developed and tested on isolated databases with invented data.

**One amount to order.** Three rules existed: up to the reorder level (goal plan, answers, Inventory), plus the orders that wait for that ingredient (order of work), and it also depended on the chosen way of working. Now the amount is always *reorder level + what all open orders need - stock* (`to_order` in `app/llm/planning.py`). The order of work, its proposals, the goal plans, Ask L'Atelier and the Inventory page ("Order now") use it. An ingredient that open orders would take below its level is listed too. Alerts still state how far stock is below the level; they do not name an amount to order.

**Suggestions from an earlier version can be approved.** Approval compared a fingerprint of the whole analysis, so a new field or a reworded sentence blocked it.
- Now it repeats the analysis or plan and compares what the reviewer sees: the same records, the figures for no change and for the suggestion, and the recommendation. Wording is not compared. Suggestions stored before this version are repeated with the earlier rule for amounts.
- Changed records still block the approval, as before.
- If the records are the same but this version finds other figures, the suggestion stays pending and the message says so. Nothing is approved, rejected or deleted silently. Suggestions still expire after the time set by the restaurant.
- Checked with the real earlier code: 17 suggestions made by `v0.13.0` (`5946664`) and 17 made by `a52258f` were all approved, and another 17 of each were all refused after an order was added.

**Answers corrected**, after reading 36 everyday questions for each of the two preview restaurants

| Question | Before | Now |
|---|---|---|
| Do I need more waiters? (2 available, 3 needed) | No. | Yes. Only 2 of the 3 waiters you need are available. |
| How is business? | Revenue was 21% lower than the month before (a month still running) | Compares the last two full months and marks the running one |
| Compare this month with last month | Last month was stronger | This month is not finished, so an average day is compared |
| How long has the oldest order been waiting? | Counts of orders | The order, how long, and since when |
| What time do we open? | Not recorded | The hours in the restaurant profile |
| When will the chicken arrive? | A lead time | Supplier orders are not recorded; how long the supplier usually takes |
| 10 portions of a dish that is not on the menu? | Details of other dishes | It is not on your menu |
| How is business? (nothing imported) | No sales records | The orders taken in L'Atelier, named as such |

Forecasts are whole portions, a missing forecast is explained in everyday words, and dates are shorter.

**Planning pages**
- Smart Planning asks first whether an order that has been open for a day or more is still needed, because it takes part in every plan and amount.
- "Import your most recent sales" appears only when the records are more than three days old.
- The time axes of the simulator charts are to scale. Before, 35 minutes stood in the middle of 120. Sales charts use real distances between dates as well.
- Smaller: "Assume the minimum team" looks like a button, and texts that named a side of the page now fit phones.

**Checks**

| Check | Result |
|---|---|
| Backend suite | 630 passed, 8 skipped, 0 failed |
| Frontend: types, lint, build, tests | no errors, 55 passed |
| Browser suite, on a throwaway stack | 63 of 63 |
| Everyday questions, 113 (seen before) | 113, all figures in the evidence |

**Limits**
- Amounts to order cover open orders, not expected new ones.
- Best sellers need imported sales; orders taken in the app are not ranked.
- After a pause the local model can take more than 8 seconds to start. An unusual question asked then gets a question back.
- Not done: the checks by a person in section G of [acceptance.md](acceptance.md), a trial with restaurant staff, a screen reader, other browsers than Chrome, and real phones.
- The version is still 0.13.0 in the code. Setting 0.14.0 is part of the release.

## Phase 10B.0.2: look, movement and conversation, 2026-12-31

Branch `phase-10b0-2-experience-upgrade`, from `7fbaa29`. Merged into `main` through pull request #17 (`5a3795c`); not released, and not on the live or demonstration site. No migration, no new dependency, no model retrained. It is not part of the `v0.14.0` proposal below unless that is decided.

- **Look.** New colours, round shapes and a card layout for every page; dish tiles with a running bill in Orders; tickets coloured by waiting time and a "to cook in total" bar in Kitchen; stock at a glance in Inventory; dials and seven days of orders on Overview ([design-system.md](design-system.md)).
- **Movement.** Sliding highlights, page fades, cards that lift. Measured on this computer in headless Chrome at 1440 px: 7 ms per frame in the middle and at most 35 ms while changing pages, moving over cards and scrolling. No other device was measured.
- **Finder.** Ctrl K reaches any page the role may open, or asks a question.
- **Conversation.** A spoken summary before the points, small talk, and labelled general advice from the local model ([client-experience.md](client-experience.md#how-ask-latelier-talks)). New: `POST /agents/assistant/advice`, for owners and managers. It takes a key that works once, for 5 minutes, for the person who asked; no database connection is held while the model writes.

Found and corrected while looking at the pages: the menu scrolled away on a desktop and left an empty screen on phones; two quick taps on different dishes counted as one; the summary named another first step than the list below it; "Is it safe to serve chicken that was left out overnight?" was answered with the amount of chicken in stock.

| Check | Result |
|---|---|
| Backend tests | 696 tests on the final code: 688 passed, 8 skipped |
| Frontend tests, types, lint | 63 passed; clean |
| Browser suite, three parts on throwaway data | all 64 passed |
| Everyday questions (113) | 113 correct, every figure in the evidence. Not unseen questions: this shows only that nothing broke |
| By a person | **pending**, section G of [acceptance.md](acceptance.md) |

Limits before many restaurants use it: one local model answers one request at a time; advice keys and request limits are kept in one process; advice was read for a handful of questions only and is as good as a small model. Public access needs a server, a domain and the open points in [security.md](security.md).

## Phase 10B.1: everyday work, 2027-01-01

Branch `phase-10b1-professional-experience`, from `5a3795c` (`main` with pull request #17). Merged into `main` through pull request #18 (`9253465`) on 2027-01-01. **Not released, and not on the live or demonstration site.** No migration, no new dependency, no model retrained, no earlier evaluation rerun for a better figure.

| Area | What is new |
|---|---|
| Restaurant Data | An empty template and a filled example for every file, with everyday column names. Prices in rupees, dates as 30/11/2026 and "yes" or "no" are read, and the page says how. Each problem stands beside its row, and the problem rows can be downloaded. After saving: the next missing part |
| Overview | Today against the same weekday last week, up to the same time of day. Each day of the week can be opened. The sales trend has a choice of period and compares the last two complete weeks |
| Orders, Kitchen | "Just finished by the kitchen", one station at a time, and "Start next" on the oldest order that nothing holds back. Both pages update every 20 seconds |
| Inventory | Shopping list by supplier to copy. "It arrived" opens the delivery form with ingredient and amount filled in |
| Team | Mark someone as here or away with one button. The cover is compared with the minimum team |
| Smart Planning | Steps under Do now, Today and When there is time, with who does them. Tick off, copy, print |
| Restaurant Simulator | "How many orders can we handle?" tries six order rates. Up to four runs can be kept and compared |
| Ask L'Atelier | Questions by area, copy an answer, and Hindi and Hinglish on trial |
| Menu and finder | One line on what each page is for |

New in the API: `POST /simulation/capacity` (reads only), `PATCH /staff/{id}` (available or not; owners and managers), `changed_at` on orders, `priority` and `who` on planned steps, `language` and `read_as` on answers.

**Corrected on the way**
- Problems in an imported file were not shown: the page read `error`, the API sends `message`. By the code the page would have failed at that point; this was not watched happening.
- Answers sent people to "Data & Documents", a menu section that no longer exists. They now name Settings → Restaurant Data.
- The new capacity check first simulated one portion per order, while the page's own run uses one to three. It was too optimistic: 20 orders an hour "kept up" in one and fell behind in the other. Both now use the same assumptions, and a test compares them.

### Hindi and Hinglish: a trial, not a promise

Fixed rules turn a Hindi question into the English question it means. Records, checks and sources are then the same as in English. The page shows how the question was understood, so a wrong reading can be seen. Wording that no rule knows is asked about; no model guesses. The short reply is in Hindi, the details stay in English.

| Question set | Without the Hindi rules | First run, before any adjustment to them | After corrections |
|---|---:|---:|---:|
| Development, 41 | 7 | 39 | 41 |
| Held-out, 30 | 6 | **24** (4 wrong subject, 2 asked back) | 30 |
| Second held-out, 25 | 7 | **16** (3 wrong subject, 6 asked back) | 24 |

- Only the bold figures say something about new questions: **about seven in ten** were understood, and about one in eight was answered on another subject.
- No figure in a Hindi reply was missing from its evidence, in any run.
- The assistant that wrote the rules also wrote the questions. No Hindi speaker in a restaurant has tested it. This decides whether the trial label can go.
- The one miss left is milk, which the demo restaurant does not stock: the question is read correctly and the answer says so.

Files: `app/llm/hindi.py`, `evaluations/hindi.py`, `evaluations/hindi_10b1_*.json`.

### Checks

| Check | Result |
|---|---|
| Backend tests | 719 tests on the final code: 711 passed, 8 skipped |
| Frontend tests, types, lint | 73 passed; clean |
| Browser suite, four parts on throwaway data | all 79 passed: the earlier 64, and 15 new ones. Every owner page at 1920, 1440, 1024, 768, 414 and 360 px without sideways scrolling |
| Permissions | Waiting staff are refused when they change who is available, and the same request works for the owner. Another restaurant's team member is out of reach |
| Everyday questions in English (113) | 113 correct, every figure in the evidence. Not unseen questions: this shows only that nothing broke |
| Hindi | see above |
| By a person | **pending**, section H of [acceptance.md](acceptance.md) |

Screenshots (invented data): [docs/screenshots/10b1](screenshots/10b1).

**Limits**
- The capacity check is a simulation with assumed orders, like the rest of the simulator. It has not been compared with timed service.
- "Just finished" means finished by the kitchen. Whether an order was served is not recorded.
- Marking someone away changes who counts as present now. Shifts still cannot be entered.
- Ticks in a plan and kept simulation runs last until you sign out.

## Phase 10B.2: product quality and release readiness, 2027-01-01

Branch `phase-10b2-product-quality`, from `9253465` (`main` with pull request #18, CI passed); merged into `main` through pull request #19 on 2027-01-01 (`b3972da`). **Not released, and not on the live or demonstration site.** No migration, no new dependency, no model retrained.

Every page of all six roles was opened at 1440 px (light) and 390 px (dark), photographed, and checked with axe-core for accessibility. Only real problems were changed; the design stays as it is.

| Found | Changed |
|---|---|
| The top bar cut off the name of the open page behind a long restaurant name | The open page is always named in full |
| Two question lists on Ask L'Atelier repeated each other and pushed the question box off a phone's first screen | One list, by area; the question box is on the first screen |
| Kitchen and Ask L'Atelier suggested starting an order left open for weeks | An order open for more than a day is never "next". The answer asks whether it is still needed |
| Answers repeated their own list, and some did not start with the answer | The opening gives the point, the list the figures: 42 to 148 words where it was 48 to 177 for the same questions. "Are any orders blocked?" starts with yes or no |
| Columns of buttons had no name for screen readers, and the phone's top bar was outside every landmark | Both corrected; axe reports nothing on any page checked |
| On phones: squeezed rows in Restaurant Data, stacked buttons in tables, an empty week chart | Text under its button, buttons side by side, one sentence instead of an empty chart |
| Inventory and Kitchen Order Planning showed the same information twice, or long explanations before the first result | Folded, one click away |
| "Service staff" on one page, "Waiter" on the next. Empty pages that only said "none" | "Waiter" everywhere. Empty pages say what belongs there |

### Hindi and Hinglish

The 15 questions that the first runs of Phase 10B.1 missed had four causes: Hindi not recognised as Hindi (then the English rules guessed), missing words and spellings, missing command verbs, and no follow-ups. Words are now also compared by sound, so "mangvaana", "mangwana" and "मंगवाना" are one word, and dish names are recognised in Devanagari. "Aur chicken?", "kyun?" and "kitna mangwana chahiye?" continue the conversation.

| Question set | Before | First run with the new rules | After corrections |
|---|---:|---:|---:|
| New held-out, 60 (5 of them follow-ups) | 37 (15 asked back, 8 wrong subject or time) | **57** (0 asked back, 3 wrong) | 60 |
| Tuning set, 62 | not measured | 61 (onion is not stocked in the demo restaurant, and the answer says so) | 61 |
| Phase 10B.1 sets, 41 / 30 / 25 | 41 / 30 / 24 | 41 / 30 / 24 | 41 / 30 / 24 |

- **The 57 is flattering.** The set was fixed and committed before any rule changed, and its misses were not looked at until the rules were finished. But the same assistant wrote the questions and the rules, in one session, and knew the questions. Read it as "clearly better than before", not as 95% for real users.
- The local language model was asked to write an independent set. Its Hindi was mostly not Hindi, so the set was thrown away and nothing was scored.
- The three misses: "last month" and "next week" in English words inside Hindi, and "kar dena" as a command (answered with the stock level; nothing was changed). All three are corrected.
- **Hindi therefore stays on trial**, and the page says so. What is missing is a Hindi speaker in a restaurant: section H of [acceptance.md](acceptance.md).

The Phase 10B.1 results above are unchanged. Files: `app/llm/hindi.py`, `evaluations/hindi_10b2_*.json`.

### Workflows checked for each role

On throwaway data in a real browser: registration and invitations (administrator, owner, a person without a restaurant), file import, orders from waiter to kitchen, stock and deliveries, availability, expected sales, Smart Planning, scenarios, the simulator and the capacity check. Simulated, forecast and recorded figures each carry their own label. Other restaurants' data and pages of other roles are refused by the server, not only hidden.

### Checks

| Check | Result |
|---|---|
| Backend tests | 740 tests: 732 passed, 8 skipped. The last correction to the Hindi rules was followed by the Hindi and conversation tests, and by the whole suite in CI |
| Frontend tests, types, lint | 75 passed; clean |
| Browser suite, four parts on throwaway data | all 81 passed: the earlier 79, and 2 new ones |
| Accessibility (axe-core 4.14.1, WCAG 2.2 AA and best practice) | no finding on 49 role and page combinations, each at two sizes, on the pages as they open. A tool finds only part of the problems |
| Everyday questions in English (113) | 113 correct, every figure in the evidence. Not unseen: this shows that nothing broke |
| Packages (`npm audit`, runtime) | no known vulnerability |
| By a person | **pending**, sections G and H of [acceptance.md](acceptance.md) |

**Limits**
- No person has used this version yet. All figures come from invented data.
- Result pages were checked by the browser suite, not by axe.
- The uncommitted design work in the `design-toolkit` folder (third-party component libraries) was preserved and not merged: it adds dependencies and needs its own decision.
- The limits of Phase 10B.1 still hold: the capacity check is a simulation, and shifts cannot be entered.

## Phase 10B.3: corrections from the first acceptance review, 2027-01-02

The owner reviewed the answers of Ask L'Atelier by hand (check G1) and asked for improvements. G1 counts as reviewed, **not passed**; every other check in sections G and H is still pending. Branch `phase-10b2-product-quality`, pushed after pull request #19 was merged: **not merged, not released**, and not on the live or demonstration site.

| Asked for | Changed |
|---|---|
| Short summary, ranked issues and cards for broad questions | "How is my restaurant performing?" was not understood without the language model. It now gives one or two sentences, up to six cards and a ranked list, each item with what would help |
| No repeated recommendations | "What you could do" appears only for a suggestion that the answer does not contain already |
| Compact tables for stock and purchases | One table with what is left, the level to keep, the amount to order, the supplier and the earliest arrival |
| Tonight is not tomorrow | Questions about today or tonight first say whether stock covers the open orders, then what to order for later. Arrival comes from the recorded lead time; without one it says "Not recorded". Smart Planning for tonight says the same |
| Wrong "Plan tomorrow's preparation" | The button follows the day asked about: tonight, tomorrow or the weekend, and none for other days |
| Hindi and Hinglish answered in kind | The whole layout, the notes and the follow-up questions are in the language of the question; the English text is folded. "Aaj raat ke liye" is no longer lost. When something is not in the records, the English sentence stays visible, because it names what is missing |
| Simulations | Compared with an ordinary period in bars and figures, then what it means and what would help. The ordinary period is named as an assumption |
| Evidence kept, plain status words | Full text, sources, figures and steps are all still there, folded. "Partly answered" became "Some information is missing"; each missing record is explained in a sentence |
| Nothing invented | The layout is built from the same facts as the text, never by a model. If one figure is not in the evidence, the layout is dropped and the plain answer shown. Missing sales, shifts and forecasts are named as missing |

The written answers, security rules, permissions and database are unchanged, apart from the sentences about tonight and the new lead times. Files: `app/llm/present.py`, `frontend/src/components/answer.tsx`, `tests/test_answer_layout.py`.

| Check | Result |
|---|---|
| Backend tests | whole suite once (1 of 740 failed, corrected), then all assistant, Hindi, goal and layout tests again; 23 are new. The final version runs in CI |
| Frontend tests, types, lint | 84 passed (9 new); clean |
| Browser suite | 82 passed, 1 of them new: four answers at desktop and phone size |
| Everyday questions in English, two sets (67) | 67 correct, every figure in the evidence |
| Hindi sets, 41 / 30 / 25 / 60 | 41 / 30 / 24 / 60, as before |

**Limits**
- The "tonight" need counts open orders only. Bookings and expected guests are not recorded, and the answer says so.
- The Hindi and Hinglish wording was not checked by a Hindi speaker (H7) and stays on trial. Names of ingredients, dishes and suppliers, buttons and reasons recorded in English stay in English.
- Sentences about staff and orders keep their earlier form; only broad, stock, preparation and simulation answers have the new layout.

## Release `v0.14.0`, prepared 2026-12-31, not approved

Phases 10B.0 to 10B.2 (and 10B.3 once merged) since `v0.13.0`. No migration, no new dependency, no model retrained. Nothing below has been done yet.

**Before tagging**
1. A person does the checks in sections G and H of [acceptance.md](acceptance.md) on the preview.
2. The owner approves the release. If checks are still open then, the release notes name them, as for `v0.13.0`. The open check of the restaurant 3 owner (Phase 10A.8) also remains.

**Procedure** (each merge, the update and the tag need approval)
1. On a branch from `main`, set 0.14.0 with the commands of step 1 of the `v0.13.0` procedure (Phase 10A.8). Update README, HANDOFF and roadmap, and merge once CI passes.
2. Check that both backups of the day succeeded (`D:\Backups\latelier-auto\backup_status.json` and `backup.log`).
3. Update the live and demonstration folders with step 2 of that procedure, using the merge commit.
4. Compare the row counts and contents of all tables before and after, open both sites, and approve one earlier suggestion on the demonstration site.
5. Tag the merge commit `v0.14.0` and publish, as in step 3 of that procedure.

**Rollback:** both folders go back to `5946664` with the same commands. The schema stays at `0011`.

**State on 2026-12-31:** CI passed on `dcd358b`. Live and demonstration run `v0.13.0` and are healthy; the latest backups (2026-12-30) restored 41 of 41 tables identically.
