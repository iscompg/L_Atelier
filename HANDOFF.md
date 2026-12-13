# L'Atelier Arora: development handoff

State as of 2026-12-13, branch `phase-5a-specialists`, commit `0f9374f`.

Read this file first, then the matching phase section of [README.md](README.md) before changing a feature.
The README has full behaviour, commands and evaluation tables. Where the two disagree, trust this file and
the code; the known README errors are listed under "Documentation that is out of date".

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
| 4C | `44cd369` (tag `v0.5.0`, `master`) | Monitoring worker, alerts, proposals, human review, audit log |
| 5A | `976a524` to `0f9374f` (this branch, 15 commits, not merged) | Four specialist agents: inventory, kitchen, staff, demand |

Not built: forecasting, a supervisor or any cross-agent coordination, applying approved proposals, simulation,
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
| `app/llm/answers.py`, `app/llm/ollama.py` | Evidence rendering and reply synthesis; the model client and request deadline |
| `dashboard/` | Streamlit pages; `dashboard/api.py` is the HTTP client |
| `evaluations/` | Runners, frozen cases, oracle and recorded results |

AI entry points: `/ai/chat`, `/ai/agent`, `/ai/adaptive` (dashboard default), `/ai/with-memory`,
`/ai/recover/{key}`, and `/agents/{inventory|kitchen|staff|demand}`.

How a specialist request runs: `authorize` opens a read-only transaction bound to the restaurant, then
`plan` (at most one selection step) -> `run_tools` -> `analyse` (typed findings) -> `verify`. The model only chooses
which reports to run. The text of every answer is rendered from SQL results or quoted from documents.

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

Checked on 2026-12-13 at `0f9374f`:

- Full suite: 103 passed, 6 skipped (the live-model tests), in about 4 minutes.
- Configured database is at migration 0008, the head.
- Live-model run of the AI, agent, knowledge, memory and monitor test files: 73 passed, 2 failed
  (`test_live_specialists`, `test_live_investigation`). Both passed when rerun with the model already loaded.
  Issue 1 below explains how a slow model call produces these failures.
- `test_live_onboarded_ai` was not run with the live model.

Phase 5A evaluation, specialist against general agent. These runs predate the last four commits:

| Set | Specialist accuracy | General accuracy |
|---|---:|---:|
| Tuned, 27 cases | 27/27 | 24/27 |
| Held-out, 14 cases | 11/14 | 7/14 |

The tuned set influenced the routing rules, so use the held-out figure when describing quality. After that run,
`d69ec75` fixed h-03 (alert-clearing requests now refused), `9c8b7ab` fixed u-03 (questions for another department
now return `missing`) and `a9d760b` stopped unknown null arguments from forcing a second model call. The held-out
set has not been rerun, so there is no measured score for the current code. Those cases have now guided fixes,
so a rerun checks for regressions only. A new quality claim needs new unseen cases.

## 7. Known issues, in suggested order

**1. A slow model call defeats the deterministic fallback (reproduced).**
With an Ollama server that accepts connections but never answers, `POST /agents/inventory` returned 504 after
30 seconds, and a monitor scan finished with `proposals: 0, failed: 2`. With Ollama unreachable, both worked
through their fallback. The model call may use the entire remaining deadline, so the next node's `guard()` raises
504 before the fallback report can be returned. A cold model load can trigger this.
Fix: give the model call its own shorter limit in `app/llm/specialists.py` (`plan`) and
`app/monitor_investigation.py` (`propose`), leaving time for SQL and verification. The context embedding call in
`inspect` needs the same limit and should be skipped on failure. Add tests with a stalled provider.

**2. The write filter refuses valid questions (reproduced).**
`WRITE` in `app/llm/api.py` matches any listed verb after "to", so these read-only questions are refused as
`unauthorized`: "Which ingredients do I need to reorder?", "What do we need to restock?", "How much paneer do I
have to purchase?" This affects every AI endpoint. Fix it without allowing the commands covered by
`test_alert_and_record_changes_are_refused_before_planning`, and add both kinds of example to the tests.

**3. Station filters can miss a real station (held-out h-05).**
"Does the Curry range have any free capacity?" returned "No matching kitchen station appears in the report",
although `Curry range` exists. The filter in `app/llm/answers.py` (`subset`) needs an exact, case-insensitive
match on whatever name the model supplies. The recorded results do not include the argument it sent, so inspect
`traces[].arguments` first. Prefer resolving names against the restaurant's actual stations, ingredients and roles.

**4. Specialist latency.**
Nearly all time is spent in the model call. In the last diagnosis the specialist median was 1,150 ms against
1,017 ms for the general agent. Commit `a9d760b` should reduce repeat calls but has not been measured.

**5. Before any deployment.**
The configured database role is the `postgres` superuser; use a restricted role. There is no CI. Dependencies in
`requirements.txt` are version ranges with no lock file.

### Documentation that is out of date

- README, Phase 5A held-out findings: says h-03 and u-03 are open. Both are fixed; only h-05 remains.
- README, "December 11 verification": says unknown null arguments are always rejected. Specialists now ignore them;
  chat and the general agent still reject them.

## 8. What comes next

1. Fix issues 1 to 3, correct the README, and run the full suite with and without the live model.
2. Rerun the Phase 5A evaluations from a clean working tree and commit the new result files:

   ```powershell
   .\.venv\Scripts\python -m evaluations.specialists
   .\.venv\Scripts\python -m evaluations.specialists --cases evaluations/heldout_5a.json --label heldout
   .\.venv\Scripts\python -m evaluations.latency_5a --repeats 3
   ```

3. Merge Phase 5A into `master` once the project owner approves.
4. Ask the project owner to choose the next phase. [docs/roadmap.md](docs/roadmap.md) lists manager orchestration
   across agents, then candidate action proposals and simulation. Forecasting appears earlier in the roadmap and
   was not built. No Phase 5B specification exists in the repository, so agree on scope before building.

Working conventions so far: one branch per phase, small commits with the reason in the message, tests with every
behaviour change, and evaluation results committed alongside the code they measure.
