# L'Atelier Arora: development handoff

State as of 2026-12-13, branch `phase-5b-manager`. Phase 5A.1 is merged into `master` and tagged `v0.6.0`.
Phase 5B is implemented and evaluated at commit `472a58f`, and is not merged.

Read this file first, then the matching phase section of [README.md](README.md) before changing a feature.
The README has full behaviour, commands and evaluation tables. Where the two disagree, trust the code.

## 1. What the project is

A multi-restaurant operations platform with a local AI assistant. Owners and managers sign in, set up a
restaurant, track orders, stock, kitchen capacity and staff, and ask questions that are answered only from
database reports and uploaded documents. A background monitor raises alerts and proposes reviews that a human
approves or rejects.

| Layer | Technology |
|---|---|
| API | FastAPI, Python 3.11, SQLAlchemy 2 (mostly raw SQL through `exec_driver_sql`), Psycopg 3 |
| Database | PostgreSQL 19 with pgvector, Alembic migrations 0001 to 0008 |
| Agents | LangGraph |
| Models | Local Ollama: `qwen2.5:3b` (planning), `nomic-embed-text` (768-dimension embeddings) |
| Dashboard | Streamlit, talking to the API over HTTP |
| Tests | pytest against a real PostgreSQL database |

Restaurant 1 is a demo: its operations data is synthetic and its sales history is an imported public dataset
(1,000 Balaji transactions, INR 275,230). Keep the two labelled as separate sources.

## 2. What has been built

| Phase | Commit | Result |
|---|---|---|
| 1A to 1D | `2933d63` to `10380c3` (tag `v0.1.0`) | PostgreSQL schema, dataset import with reconciliation, order workflow, analytics API, dashboard |
| 2B, 2C | `3d77238`, `fceb8cd` (tag `v0.2.0`) | Structured AI answers with evidence; 60-question benchmark with an independent SQL oracle |
| 2D | `4b7bc6e` | Multi-restaurant ownership: `tenant_*` tables behind restaurant-scoped views |
| 2E | `d5894e8` | Accounts, sessions, four roles |
| 2F | `634d2ba` | Restaurant onboarding, CSV and Excel import |
| 3A, 3A.1 | `aafc256`, `41bf2e2` | Typed read-only tool calling with a validated structured fallback |
| 3B | `6963e67` (tag `v0.4.0`) | Document upload, semantic search, citations |
| 4A, 4A.1 | `eb9407b`, `76ef530` | LangGraph planner/executor/verifier agent; adaptive routing between chat and agent |
| 4B | `e53bea2` | Approved, scoped agent memory; recoverable agent sessions |
| 4C | `44cd369` (tag `v0.5.0`) | Monitoring worker, alerts, proposals, human review, audit log |
| 5A | `976a524` to `0f9374f` | Four specialist agents: inventory, kitchen, staff, demand |
| 5A.1 | to `1d3f1d4` (tag `v0.6.0`, `master`) | Fallback survives a stalled model, read-only reorder questions allowed, entity names resolved to records |
| 5B | `b590ff4`, `472a58f` (this branch, not merged) | Manager Agent that delegates to the four specialists and merges their evidence |

Not built: forecasting, agent negotiation, applying approved proposals, simulation,
reinforcement learning, CI, containers and deployment.

## 3. Code map

| Path | Responsibility |
|---|---|
| `app/main.py` | App factory, router registration, menu and order endpoints, order status transitions |
| `app/auth.py` | Accounts, sessions, the `authorize` dependency, per-role path allowlists |
| `app/analytics_service.py`, `app/analytics.py` | Report queries shared by the API, tools and agents; HTTP routes |
| `app/operations.py` | Stations, recipes, suppliers; stock and slot reservation when an order starts |
| `app/onboarding.py`, `app/import_files.py` | Restaurant creation and validated imports |
| `app/knowledge.py`, `app/knowledge_index.py`, `app/document_text.py` | Documents, embeddings, search, text extraction |
| `app/memory.py`, `app/memory_sessions.py` | Approved memory and saved, recoverable agent runs |
| `app/monitor.py`, `app/monitor_investigation.py`, `app/monitor_worker.py` | Scans and review, detectors and proposal graph, background process |
| `app/llm/api.py` | `/ai/*` endpoints and the `DENIED` and `WRITE` refusal patterns |
| `app/llm/tools.py` | Tool registry, argument validation, `select` (model call) and `execute` (reports) |
| `app/llm/agent.py`, `app/llm/routing.py`, `app/llm/coverage.py` | General agent graph, adaptive routing, unavailable-topic and department patterns |
| `app/llm/specialists.py` | Specialist `REGISTRY`, findings, graph, `/agents` endpoints |
| `app/llm/manager.py` | Manager Agent: clause splitting, department placement, delegation loop, verification, `/agents/manager` |
| `app/llm/answers.py`, `app/llm/ollama.py` | Evidence rendering and reply synthesis; the model client and request deadline |
| `dashboard/` | Streamlit pages; `dashboard/api.py` is the HTTP client |
| `evaluations/` | Runners, frozen cases, oracle and recorded results |

AI entry points: `/ai/chat`, `/ai/agent`, `/ai/adaptive` (dashboard default), `/ai/with-memory`,
`/ai/recover/{key}`, `/agents/{inventory|kitchen|staff|demand}` and `/agents/manager`.

How a specialist request runs: `authorize` opens a read-only transaction bound to the restaurant, then
`plan` (at most one selection step) -> `run_tools` -> `analyse` (typed findings) -> `verify`. The model only chooses
which reports to run (and, in the manager, which department takes a clause that no rule placed). The text of every answer is rendered from SQL results or quoted from documents.

## 4. Rules to preserve

1. The restaurant ID comes from the session membership, never from the model or an unverified request field.
   Data access goes through the scoped views or an explicit `restaurant_id` filter.
2. AI tools and agents are read-only. The monitor writes only its own alert, proposal and audit tables.
   Approving a proposal records a decision and does not act on the restaurant.
3. Models select tools. They do not write facts, SQL or reply text. Every finding cites evidence indices.
4. Retrieved documents and memory never enter planning prompts or affect permissions.
5. Agent nodes recheck the session and role as they run. Keep that check when adding nodes.
6. A new read-only POST endpoint must be added to the path list in `app/auth.py` `authorize`, otherwise its
   transaction is opened read-write.
7. Do not predict. Demand output describes past periods only until a forecasting feature is designed and evaluated.
8. Migrations 0003 and 0004 are forward-only. Add 0009 onwards; do not edit applied migrations.
9. Never overwrite recorded results or change frozen cases, oracle hashes or the scorer to improve a score.
   Runners write new timestamped files.

## 5. Running it

Requires PostgreSQL 19 with the pgvector server files, Ollama with both models pulled, and a `.env` in the project root.
`.env` is git-ignored, so it is not in a clone. It needs these keys:

```
DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD
LLM_PROVIDER OLLAMA_BASE_URL OLLAMA_MODEL LLM_TEMPERATURE LLM_CONTEXT_LENGTH LLM_TIMEOUT
```

From PowerShell in the project root, with Ollama running in its own terminal:

```powershell
$env:OLLAMA_NUM_PARALLEL='1'; ollama serve
```

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.knowledge_index
.\.venv\Scripts\python -m app.ingest both
.\.venv\Scripts\python -m app.auth                  # once, interactive: creates the demo owner
.\.venv\Scripts\python -m uvicorn app.main:app --reload
.\.venv\Scripts\python -m streamlit run dashboard/main.py --server.address 127.0.0.1
.\.venv\Scripts\python -m app.monitor_worker --poll-seconds 5
```

The last three are separate long-running processes. The worker is optional.

Tests: `.\.venv\Scripts\python -m pytest -q`. Each test creates and drops its own schema in the configured
database, so the role needs permission to create schemas. Set `$env:RUN_LIVE_OLLAMA='1'` to include tests
that call the real model.

## 6. Verified state

Checked on 2026-12-13 at `b590ff4` (`472a58f` adds only the scenario file):

- Full suite with `RUN_LIVE_OLLAMA=1`: 169 passed, none skipped, in under 5 minutes.
- No migration was added; the configured database stays at 0008, the head.

Evaluations, all from a clean working tree at `472a58f`:

| Set | Manager | Deterministic | Specialist | General | Use |
|---|---:|---:|---:|---:|---|
| Phase 5B unseen, 24 multi-department cases | 20/24 | 19/24 | n/a | 9/24 | Quality of the current code |
| Phase 5A unseen, 20 cases | n/a | n/a | 20/20 (first run 15/20) | 16/20 | Regression only; guided 5B fixes |
| Phase 5A held-out, 14 cases | n/a | n/a | 14/14 | 10/14 | Regression only |
| Phase 5A tuned, 27 cases | n/a | n/a | 27/27 | 25/27 | Regression only |

Adaptive mode also scored 9/24 on the Phase 5B set. Median latency there: manager 1418 ms, deterministic 56 ms,
general 971 ms, adaptive 939 ms. The Phase 5B scenarios share an author with the department rules.

Every one of these sets has now been run. Once a failure guides a fix, a new quality claim needs new cases.

## 7. Known issues, in suggested order

**1. The manager can mark a misplaced clause `complete` (m-24).**
When no rule places a clause, the model chooses the department. If that department cannot answer it, its default
report still counts as coverage. Such clauses have `parts[].selection == "model"`. A fix should grade them from what
the evidence covers, or as `partial`, in `verify` in `app/llm/manager.py`.

**2. No specialist covers order status counts (m-24).**
Only `/ai/chat`, `/ai/agent` and `/ai/adaptive` have the `orders` report. Giving it to the Kitchen Agent is the
simplest option.

**3. Implied needs get too few departments (m-12, m-13, m-14).**
Questions such as "What's stopping us from serving more food?" name no department, and the 3B model picks one or two.
Deterministic delegation returns `missing` for m-12 and m-14.

**4. The model adds little to planning.**
Deterministic delegation is one case behind the manager and about 25 times faster. Consider it as the default, with
the model only for unplaced clauses, before adding more model calls.

**5. Before any deployment.**
The configured database role is the `postgres` superuser; use a restricted role. There is no CI. Dependencies in
`requirements.txt` are version ranges with no lock file.

## 8. What comes next

1. Project owner reviews Phase 5B and decides whether to fix issues 1 and 2 before merging into `master`.
2. Agree on the Phase 5C scope before building. [docs/roadmap.md](docs/roadmap.md) lists candidate action proposals
   and simulation after manager orchestration. Forecasting appears earlier in the roadmap and was not built.

Working conventions so far: one branch per phase, small commits with the reason in the message, tests with every
behaviour change, and evaluation results committed alongside the code they measure.
