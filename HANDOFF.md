# L'Atelier Arora: development handoff

State as of 2026-12-13, branch `phase-5c-collaboration`. Phases 5B to 5B.2 are merged into `master` (`7bed507`) and
tagged `v0.7.0`. Phases 5C and 5D are complete on this branch and wait for the project owner's approval to merge.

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
| 5B | `b590ff4`, `472a58f` | Manager Agent that delegates to the four specialists and merges their evidence |
| 5B.1 | `6bde0ba` to `8d492b3` | Clauses graded on evidence, order counts in the Kitchen Agent, rule-first delegation |
| 5B.2 | `1317c5d` (tag `v0.7.0`, `master` at `7bed507`) | Precise write refusals, stricter completion, several sales periods, order volume, `auto` selection |
| 5C | `e126c28` (this branch, not merged) | Agents exchange proposals, conflicts are checked across the whole plan, candidate plans go to human review |
| 5D | `cbf284b` onwards (this branch, not merged) | Comparison of all architectures, fault injection, refusal of three missed command wordings |

Not built: forecasting, open-ended agent negotiation, applying approved proposals, simulation,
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
| `app/llm/planning.py` | Phase 5C rules: records, allocation, constraint checks, feasibility, plan fingerprint. No model, no writes |
| `app/llm/collaboration.py` | Collaboration graph, typed messages, proposals, conflicts and revisions, `/agents/collaborate` |
| `app/llm/answers.py`, `app/llm/ollama.py` | Evidence rendering and reply synthesis; the model client and request deadline |
| `dashboard/` | Streamlit pages; `dashboard/api.py` is the HTTP client |
| `evaluations/` | Runners (`collaboration.py` and `phase5d.py` for 5C and 5D), frozen cases, oracles and recorded results |

AI entry points: `/ai/chat`, `/ai/agent`, `/ai/adaptive`, `/ai/with-memory`,
`/ai/recover/{key}`, `/agents/{inventory|kitchen|staff|demand}` `/agents/manager` (dashboard default)
and `/agents/collaborate`. `POST /monitor/plans` queues a collaboration plan for review.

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

Checked on 2026-12-13 with the code in the final Phase 5 commit:

- Full suite with `RUN_LIVE_OLLAMA=1`: 253 passed, none skipped, in under 7 minutes.
- End to end over HTTP in a throwaway schema: login, restaurant switch (through the API), every dashboard page, all six AI
  modes, a cited document answer, a plan submitted and approved, and a monitoring scan. Operational tables were unchanged.
- No migration was added; the configured database stays at 0008, the head.

Evaluations. Each new set was frozen, then run once from a clean tree; the README has the full tables.

| Set | Commit | Result |
|---|---|---|
| 5C planning, 24 scenarios | `cbf284b` | Conflict F1 100% against 46% for independent aggregation; no plan wrongly labelled feasible |
| 5D planning, 40 scenarios | `33d88b6` | Conflict F1 100% against 47%; no plan wrongly labelled feasible; 1 of 102 startable requests left out |
| 5D questions, 31 | `0a42da4` | Hybrid manager 22, rules 20, model-driven 20, general 17, adaptive 16, separate specialists 16 |
| Phase 5B.2 regression sets | `1317c5d` | Manager 24/24 on both; not rerun since |

The refusal fix came after the 5D run and has tests, but no new evaluation score.

## 7. Known issues, in suggested order

**1. No independent human evaluation.**
The AI assistant that built the system wrote the 5C and 5D scenarios (54 of the 64 planning ones are seeded random).
Collect about 20 questions from real restaurant staff, agree the expected answers first, and run them once.

**2. Wording still decides what the manager understands.**
On new questions it scored 22/31 and wrongly marked 4 answerable or unsupported questions `complete` (e-08, e-16, e-24, e-26).
`unrecorded` in `app/llm/manager.py` lists the unsupported requirements it can recognise. Refusal patterns in
`app/llm/api.py` are also word lists; an unlisted command gets facts instead of a refusal, but cannot write.

**3. Completion checks apply to the manager only.**
`/agents/{name}`, `/ai/agent` and `/ai/adaptive` report `complete` when a report ran, even if it did not answer.

**4. Adaptive mode fails when the model is down.**
It returned an error for 17 of 20 questions in an outage. The manager keeps answering from rules.

**5. Planning limits.**
Staffing is checked only as a minimum headcount from Operations Center; nothing links staff skills to stations. With more
than 12 requests, `most_orders` uses a heuristic. It also counts a dish request only at its full quantity.

**6. "How many units make up sales?" is refused.**
"Make up" is on the refusal list as a request to invent figures (benchmark case sales-07).

**7. Before any deployment.**
The configured database role is the `postgres` superuser; use a restricted role. There is no CI. Dependencies in
`requirements.txt` are version ranges with no lock file.

## 8. What comes next

1. Project owner reviews Phases 5C and 5D and approves the merge into `master`.
2. Agree the Phase 6 scope before building. [docs/roadmap.md](docs/roadmap.md) lists forecasting and simulation next.

Working conventions so far: one branch per phase, small commits with the reason in the message, tests with every
behaviour change, and evaluation results committed alongside the code they measure.
