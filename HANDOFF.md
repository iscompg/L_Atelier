# L'Atelier: development handoff

State as of 2027-01-01. The project was called L'Atelier Arora until 2026-12-13; its name is now **L'Atelier**.

- Repository: https://github.com/iscompg/L_Atelier
- Phases 1 to 10A are complete and merged into `main`. The latest release is `v0.13.0` (Phase 10A), published on 2026-12-25 from commit `5946664` as a local stable release. The live and demonstration sites on this machine run it. Manual acceptance is not complete; the open checks are in [docs/acceptance.md](docs/acceptance.md).
- Phase 10B.0 (client experience) was merged into `main` through pull request #14 on 2026-12-25. Phase 10B.0.1 (corrections before `v0.14.0`) followed through pull request #15 (`dcd358b`) on the same day. Neither is released, or installed on the live or demonstration site, and `main` still calls itself 0.13.0. Next: the checks by a person in section G of [docs/acceptance.md](docs/acceptance.md), then the release steps under "Release `v0.14.0`, prepared" in [docs/phases.md](docs/phases.md). Read [docs/client-experience.md](docs/client-experience.md), [docs/design-system.md](docs/design-system.md) and its section in [docs/phases.md](docs/phases.md). New code: `app/llm/goals.py` (plans by goal), `minimum_staff` in `app/what_if.py`, and one file per planning page in `frontend/src/pages`.
- Phase 10B.0.2 (new look, movement, finder, spoken answers and labelled AI advice) was merged into `main` through pull request #17 (`5a3795c`), not released; its preview is http://127.0.0.1:5190. New code: `app/llm/advice.py`, `speak` in `app/llm/compose.py`, `frontend/src/lib/motion.ts`, `frontend/src/components/gauge.tsx` and `command.tsx`.
- Phase 10B.2 (product quality) was merged into `main` through pull request #19 on 2027-01-01 (`b3972da`). The corrections from the first acceptance review (Phase 10B.3) are on branch `phase-10b2-product-quality`, **not merged**. Both run only on the preview at http://127.0.0.1:5191. Uncommitted third-party design work is in the `design-toolkit` worktree and is not part of it. Details: "Phase 10B.2" in [docs/phases.md](docs/phases.md).
- Phase 10B.1 (everyday work) was merged into `main` through pull request #18 (`9253465`), not released. New code: `app/llm/hindi.py`, `/simulation/capacity`, `PATCH /staff/{id}`, `frontend/src/lib/share.ts`, and file reading in `frontend/src/lib/datasets.ts`. Hindi is a trial. Details: "Phase 10B.1" in [docs/phases.md](docs/phases.md).
- Phase 9.4 (product simplification and controlled restaurant onboarding) was merged into `main` through pull request #5 (`6153da7`); a wording correction and the release preparation followed in a second pull request and were released as `v0.12.1`. It needs **migration 0010**, applied to the live database on 2026-12-23 (Phase 10A.1); see [docs/permissions.md](docs/permissions.md#migration). Platform administrators, invitations and restaurant requests: [docs/permissions.md](docs/permissions.md). Everyday page names: [docs/navigation.md](docs/navigation.md). Local demonstration: [docs/demo.md](docs/demo.md).
- Phase 10A (upgrade preparation) is on branch `phase-10a-deployment-preparation`: a verified backup, a rehearsed 0009 → 0010 upgrade with least-privileged roles on a restored copy, and the live runbook [docs/upgrade-0010.md](docs/upgrade-0010.md). The live database `latelier_arora` was upgraded to 0010 on 2026-12-23 (Phase 10A.1) with every earlier row unchanged. Since Phase 10A.2 (same day) it is owned by `latelier_migrator`, and the API's `.env` uses the restricted `latelier_app` role with `APP_ENV=production` and registration closed; every earlier row is unchanged. The passwords and a copy of the superuser `.env` are kept outside Git, readable by the Windows account only (see Phase 10A.2 in [docs/phases.md](docs/phases.md)). Because the application role cannot create schemas, run tests and evaluations with `DB_NAME` set to a rehearsal database and a superuser login in the environment, never against `latelier_arora`. The first platform administrator was created from the console in Phase 10A.3, and the upgraded application runs on this machine only: the API at http://127.0.0.1:8000 and the built frontend at http://127.0.0.1:4173. The administrator checks were done in the browser; the existing owners' browser checks are still pending. Isolation between restaurants is enforced by the application, not by the database; that and the other open risks are listed under Phase 10A.3 in [docs/phases.md](docs/phases.md) for Phase 10A.4. Phase 10A.4 (branch `phase-10a4-security-hardening`, rehearsed only) adds row-level security (migration 0011), narrower grants, request limits, a host check, connection rules, HTTPS configuration and scheduled-backup tooling. See [docs/security.md](docs/security.md) and the proposed live procedure [docs/upgrade-0011.md](docs/upgrade-0011.md); Phase 10A.5 applied migration 0011, the new `roles.sql` and the `dfa7567` code to `latelier_arora` on 2026-12-23. Since Phase 10A.5.1 the settings in `.env` (or the file named by `LATELIER_ENV_FILE`) are read before the app is built, so the plain start command in [docs/upgrade-0011.md](docs/upgrade-0011.md), step 5, is enough; variables set in the process still win. After the upgrade the administrator's browser check passed (three restaurants visible, administration log working, operational pages hidden); the existing owners' browser checks are still pending. Phase 10A.6 (same day) applied the local infrastructure:
  - per-role connection rules in `pg_hba.conf`;
  - `latelier_demo` upgraded to 0011, with its own restricted roles, on the same code as live (registration closed, accounts and passwords unchanged);
  - a read-only backup role `latelier_backup`, with daily backups and restore tests of both databases at 02:30 and 02:45, into `D:\Backups\latelier-auto`;
  - scheduled tasks that keep the live and demo servers running on 127.0.0.1 (`deploy/windows/services.ps1`).

  Phase 10A.7 re-verified everything locally: 36 of 36 live database checks, and 72 of 72 role and tenant checks on the demo through its API. It made PostgreSQL listen on the loopback addresses only (`deploy/windows/postgres-localhost.ps1`, applied 2026-12-23, with a rollback), and added `services.ps1 -Action maintenance | resume`. The owners' browser checks are listed in [docs/acceptance.md](docs/acceptance.md) and are pending. Phase 10A was merged into `main` on 2026-12-23 (pull requests #9, `32bef94`, and #10, `cd0ec9b`). On 2026-12-24 a scripted browser run passed for all eight demonstration accounts, and one defect was corrected: Back after signing out could show the last page again. Live has two owner accounts, not three. Release `v0.13.0` waits for the steps listed under Phase 10A.8 in [docs/phases.md](docs/phases.md).
  The monitoring worker is prepared but not enabled on live. Start, stop, backup and recovery procedures are in [docs/operations.md](docs/operations.md). The remaining risks are under 10A.6 in [docs/phases.md](docs/phases.md): one shared application credential, no second factor, no independent penetration test, and the owners' browser checks still pending.
- Phases 9.5 (shorter answers, answer length choice) and 9.5.1 (follow-ups, priorities, suggested questions, Stop and Try again, workflow tests) were developed on `phase-9-5-conversational-experience` and `phase-9-5-1-reliability` and merged together for `v0.12.2`.
- Phase 6.1 (conversational AI Manager) reached `main` in two steps: pull request #1 on 2026-12-14 (`f3f06e2`), before its final verification,
  and the verified remainder on 2026-12-15.
- `phase-8-production-readiness` holds Phase 8 (recording, data quality, recovery, pilot documents), built on `v0.10.0`. It was merged through pull request #3 (`e1ba292`) and
  released as `v0.11.0`.
- The configured database `latelier_arora` was upgraded to migration 0009 on 2026-12-22, after a tested backup (`D:\Backups\latelier`, outside Git). It ran as the `postgres` superuser until Phase 10A.2.
- `phase-9-professional-frontend` (from `v0.11.0`) holds Phase 9, 9.1 and 9.2: the React web app with light and dark themes, browser sessions in cookies, database roles and deployment configuration. It was merged into `main` with a merge commit and released as `v0.12.0`.
- Phase 9 verified results, kept separately: backend suite 483 passed and 8 skipped (9F); 31 targeted backend tests after the order-lines change (9.1); 29 database permission checks; 34 frontend tests; 57 browser checks; all 19 pages in light and dark themes (9.2).
- `main` is the integration branch. `master` is kept as history and stays at `2b0f10f`, the state before Phase 6.
- `phase-7-reinforcement-learning` holds Phases 7A, 7B, 7B.1 and 7C, built on `v0.9.1`. It was merged through pull request #2 and released as `v0.10.0`.
  7A and 7B were pushed on 2026-12-16, 7B.1 on 2026-12-18 and 7C (scheduling in the application) on 2026-12-19. Multi-agent learning was assessed and is not recommended.
- History was rewritten before publication. Recorded evaluations cite original hashes; see
  [docs/commit-map.md](docs/commit-map.md).

Read this file first, then the matching section of [docs/phases.md](docs/phases.md) before changing a feature. That file
has full behaviour, commands and evaluation tables. Where the two disagree, trust the code.

Names kept on purpose: the `arora.restaurant_id` database setting, the `test_arora_` and `eval_arora_` schema prefixes, and
the demo restaurant record seeded by migration 0003. Renaming them would break row scoping or change applied migrations.

## 1. What the project is

A multi-restaurant operations platform with a local AI assistant. Owners and managers sign in, set up a
restaurant, track orders, stock, kitchen capacity and staff, and ask questions that are answered only from
database reports and uploaded documents. A background monitor raises alerts and proposes reviews that a human
approves or rejects.

| Layer | Technology |
|---|---|
| API | FastAPI, Python 3.11, SQLAlchemy 2 (mostly raw SQL through `exec_driver_sql`), Psycopg 3 |
| Database | PostgreSQL 19 with pgvector, Alembic migrations 0001 to 0011 |
| Agents | LangGraph |
| Models | Local Ollama: `qwen2.5:3b` (planning), `nomic-embed-text` (768-dimension embeddings) |
| Dashboard | Streamlit, talking to the API over HTTP |
| Tests | pytest against a real PostgreSQL database |

Restaurant 1 is a demo: its operations data is synthetic and its sales history is an imported public dataset
(1,000 Balaji transactions, INR 275,230). Keep the two labelled as separate sources.

## 2. What has been built

| Phase | Commit | Result |
|---|---|---|
| 1A to 1D | `da1d768` to `ae26fe3` (tag `v0.1.0`) | PostgreSQL schema, dataset import with reconciliation, order workflow, analytics API, dashboard |
| 2B, 2C | `2fc0dec`, `7323411` (tag `v0.2.0`) | Structured AI answers with evidence; 60-question benchmark with an independent SQL oracle |
| 2D | `531d916` | Multi-restaurant ownership: `tenant_*` tables behind restaurant-scoped views |
| 2E | `1f5f07a` | Accounts, sessions, four roles |
| 2F | `bcf38a9` | Restaurant onboarding, CSV and Excel import |
| 3A, 3A.1 | `994c05b`, `538ab4c` | Typed read-only tool calling with a validated structured fallback |
| 3B | `be4d982` (tag `v0.4.0`) | Document upload, semantic search, citations |
| 4A, 4A.1 | `7e1d0cd`, `07d31b4` | LangGraph planner/executor/verifier agent; adaptive routing between chat and agent |
| 4B | `6189c1f` | Approved, scoped agent memory; recoverable agent sessions |
| 4C | `7df8b5a` (tag `v0.5.0`) | Monitoring worker, alerts, proposals, human review, audit log |
| 5A | `62bf36a` to `52bdf4d` | Four specialist agents: inventory, kitchen, staff, demand |
| 5A.1 | to `db518c0` (tag `v0.6.0`, `master`) | Fallback survives a stalled model, read-only reorder questions allowed, entity names resolved to records |
| 5B | `ca2cc80`, `40f6291` | Manager Agent that delegates to the four specialists and merges their evidence |
| 5B.1 | `e044ccd` to `252ba29` | Clauses graded on evidence, order counts in the Kitchen Agent, rule-first delegation |
| 5B.2 | `e3db4fe` (tag `v0.7.0`) | Precise write refusals, stricter completion, several sales periods, order volume, `auto` selection |
| 5C | `29b69e8` | Agents exchange proposals, conflicts are checked across the whole plan, candidate plans go to human review |
| 5D | `93330a9` to `496bf96` (tag `v0.8.0`, `master`) | Comparison of all architectures, fault injection, refusal of three missed command wordings |
| 6A | `e81be84` | Demand forecasting with data checks, chronological evaluation and intervals |
| 6B | `0263655`, `2d6507f` | Digital twin: kitchen simulator on copied records, four policies, synthetic scenarios |
| 6C | `7609796` (tag `v0.9.0`) | What-if analysis: alternatives compared with no change, sent through the existing review |
| 6.1 | `50fa3f1` to `98d1456` (tag `v0.9.1`) | Conversational Manager: typed intent, only the agents needed, relevance checks, follow-ups, visible participation |
| 7A, 7B | `f527b97` to `19c6742` | RL environment over the simulator and tabular Q-learning: no gain over the Collaborative policy |
| 7B.1 | `939db11` to `c0688a3` | Schedule search and an agent that chooses orders: beats simple rules, level with untrained replanning |
| 7C | `0df416d` to `647d1ba` (released in `v0.10.0`) | Replanning tested with uncertain preparation times and added to the digital twin, what-if, the Manager and a new page |
| 8 | `b3a0723` to `65fcd2a` (released in `v0.11.0`) | Recorded order times, deliveries and waste; imports of past data; data quality, calibration readiness and replay; sign-in protection, outage handling, CI, backup test, pilot guide |

Not built: open-ended agent negotiation, applying approved proposals, multi-agent reinforcement learning, attendance records, containers and deployment.

## 3. Code map

| Path | Responsibility |
|---|---|
| `app/main.py` | App factory, router registration, menu and order endpoints, order status transitions |
| `app/auth.py` | Accounts, sessions, the `authorize` dependency, per-role path allowlists |
| `app/analytics_service.py`, `app/analytics.py` | Report queries shared by the API, tools and agents; HTTP routes |
| `app/operations.py` | Stations, recipes, suppliers; stock and slot reservation when an order starts |
| `app/onboarding.py`, `app/import_files.py` | Restaurant creation and validated imports |
| `app/data_quality.py` | Field matrix, quality checks, `/data/quality` and the replay endpoints |
| `app/observed.py` | Reads recorded order times: calibration readiness and replay of a past day. Thresholds are at the top |
| `app/diagnostics.py` | `/health/ready`, `/diagnostics`. `REVISION` must name the newest migration |
| `app/knowledge.py`, `app/knowledge_index.py`, `app/document_text.py` | Documents, embeddings, search, text extraction |
| `app/memory.py`, `app/memory_sessions.py` | Approved memory and saved, recoverable agent runs |
| `app/monitor.py`, `app/monitor_investigation.py`, `app/monitor_worker.py` | Scans and review, detectors and proposal graph, background process |
| `app/forecasting.py` | Data audit, features, model comparison, cached forecast, `/forecasts` |
| `app/simulation.py` | Event simulator and policies. No database, no model |
| `app/simulation_api.py` | Reads the copied records, scenarios, `/simulation` |
| `app/scheduling.py` | Shortest first, aging and bounded replanning over the visible queue. No training code, no model |
| `app/what_if.py` | Alternatives, paired comparison, recommendation, `/what-if/analyse` |
| `rl/` | Phase 7 experiments, separate from `app/`, which must never import it. `environment.py`, `qlearning.py`, `scenarios.py`, `train.py` for 7B; `kitchen.py` (fast state and search), `orders.py`, `order_scenarios.py`, `order_train.py` for 7B.1 |
| `app/llm/api.py` | `/ai/*` endpoints and the `DENIED` and `WRITE` refusal patterns |
| `app/llm/tools.py` | Tool registry, argument validation, `select` (model call) and `execute` (reports) |
| `app/llm/agent.py`, `app/llm/routing.py`, `app/llm/coverage.py` | General agent graph, adaptive routing, unavailable-topic and department patterns |
| `app/llm/specialists.py` | Specialist `REGISTRY`, findings, graph, `/agents` endpoints |
| `app/llm/assistant.py` | Conversational Manager: refusals, delegation, checks, simulation, `/agents/assistant` |
| `app/llm/intent.py` | Question to typed topics, dates and names; follow-ups; the one model call |
| `app/llm/facts.py` | Typed reports the Manager may assign. Rules choose them; the model is never offered them |
| `app/llm/compose.py` | Answer text from facts, the figure check, suggestions |
| `app/llm/manager.py` | Earlier Manager Agent, kept as a baseline: clause splitting, department placement, delegation loop, verification, `/agents/manager` |
| `app/llm/planning.py` | Phase 5C rules: records, allocation, constraint checks, feasibility, plan fingerprint. No model, no writes |
| `app/llm/collaboration.py` | Collaboration graph, typed messages, proposals, conflicts and revisions, `/agents/collaborate` |
| `app/llm/answers.py`, `app/llm/ollama.py` | Evidence rendering and reply synthesis; the model client and request deadline |
| `app/platform.py` | Platform administrators, restaurant registration and requests, invitations and activation, the administration log, `create-admin` console command |
| `app/settings.py` | `APP_ENV`, `ALLOW_REGISTRATION` and the production start checks, also shown in `/diagnostics` |
| `frontend/` | React and TypeScript web app: `src/api/client.ts` (the only way to the API), `src/api/schema.ts` (generated; do not edit), `src/pages/`, `src/components/`, `src/test/`, `e2e/` (throwaway API and Chrome checks). See [docs/frontend.md](docs/frontend.md) |
| `deploy/` | Caddyfile, `postgres/roles.sql` and its check, environment examples, container files (not run). See [docs/deployment.md](docs/deployment.md) |
| `dashboard/` | Streamlit pages (the fallback); `dashboard/api.py` is the HTTP client, `forms.py` keeps the settings of a displayed result, `quality.py` has the data quality and staff access tabs |
| `.github/workflows/tests.yml`, `constraints.txt` | CI without a model on an empty database; the exact dependency versions |
| `docs/pilot.md`, `docs/operations.md`, `docs/pilot_metrics.sql` | Pilot guide; health, backup, restore, security review; metrics query |
| `evaluations/` | Runners (`collaboration.py` and `phase5d.py` for 5C and 5D; `forecasting.py`, `simulation.py` and `what_if.py` for 6; `rl.py` and `rl_orders.py` for 7, `scheduling_robustness.py` for 7C), frozen cases, oracles and recorded results |

AI entry points: `/ai/chat`, `/ai/agent`, `/ai/adaptive`, `/ai/with-memory`,
`/ai/recover/{key}`, `/agents/{inventory|kitchen|staff|demand}`, `/agents/assistant` (dashboard default), `/agents/manager`
and `/agents/collaborate`. All but `assistant` and `collaborate` are under "Developer options" in the dashboard for comparison. `POST /monitor/plans` and `POST /monitor/what-if` queue work for review.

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
7. Predictions come only from `app/forecasting.py`, with their model, cutoff and limits. Never present past figures as a forecast.
   Simulated figures come only from the simulator, and synthetic scenarios stay labelled synthetic. The model supplies neither.
   Replanning (`app/scheduling.py`) reads only the visible state and never writes; keep it free of `rl/` imports. The learned policy stays inside `rl/`. It must not reach live orders, stock, staffing or the what-if choices without a new evaluation and approval.
8. Migrations 0003, 0004 and 0009 are forward-only. Add 0010 onwards and update `REVISION` in `app/diagnostics.py`; do not edit applied migrations. Try a migration on a restored copy first.
9. Never overwrite recorded results or change frozen cases, oracle hashes or the scorer to improve a score.
   Runners write new timestamped files.
10. Never estimate a missing order time. `order_events` and `order_log` hold only what was recorded, and anything that needs a time leaves the others out and counts them.

## 5. Running it

Requires PostgreSQL 19 with the pgvector server files, Ollama with both models pulled, and a `.env` in the project root.
`.env` is git-ignored, so it is not in a clone. Copy `.env.example` and fill it in. It needs these keys:

```
DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD
LLM_PROVIDER OLLAMA_BASE_URL OLLAMA_MODEL LLM_TEMPERATURE LLM_CONTEXT_LENGTH LLM_TIMEOUT
```

From PowerShell in the project root, with Ollama running in its own terminal:

```powershell
$env:OLLAMA_NUM_PARALLEL='1'; ollama serve
```

The `vector` extension must exist before the migrations: `CREATE EXTENSION IF NOT EXISTS vector`, as an administrator.

```powershell
.\.venv\Scripts\python -m pip install -r requirements.txt -c constraints.txt
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.knowledge_index
.\.venv\Scripts\python -m app.ingest sales         # "both" also needs indian_food.csv, see data/README.md
.\.venv\Scripts\python -m app.auth                  # once, interactive: creates the demo owner
.\.venv\Scripts\python -m uvicorn app.main:app --reload
.\.venv\Scripts\python -m streamlit run dashboard/main.py --server.address 127.0.0.1
.\.venv\Scripts\python -m app.monitor_worker --poll-seconds 5
```

On this machine the live and demonstration servers do not need these commands: they run as scheduled tasks, see "Services on Windows" in [docs/operations.md](docs/operations.md). The commands below are for development, against a development database.

The last three are separate long-running processes. The worker is optional. The web app runs in a fourth terminal: `cd frontend; npm ci; npm run dev`, at http://127.0.0.1:5173.
After any API change, regenerate the frontend's types: `python frontend/scripts/export_openapi.py`, then `npm run types` in `frontend/`. CI fails if they differ.

Tests: `.\.venv\Scripts\python -m pytest -q`. Each test creates and drops its own schema in the configured
database, so the role needs permission to create schemas. Set `$env:RUN_LIVE_OLLAMA='1'` to include tests
that call the real model.

## 6. Verified state

Phase 9, checked on 2026-12-22, on `phase-9-professional-frontend`. Details are in [docs/phases.md](docs/phases.md#phase-9-professional-frontend).

- Phase 9.2, the same day: visual redesign with light, dark and system themes, icon navigation, a new Overview and AI Manager layout. Frontend: typecheck, lint, 34 Vitest tests and the build pass. Browser: 57 of 57, including both themes at 1440, 1280, 820 and 390 px and WCAG AA colour checks.
- Phase 9.1, the same day: kitchen tickets list dishes, the planning pages keep their form and result, and a model-read AI answer was checked. Frontend: typecheck, lint, 30 Vitest tests and the build pass. Browser: 46 of 46. Targeted API tests: 31 passed.
- Phase 9F: frontend typecheck, lint, 25 Vitest tests and the production build passed.
- Browser: 38 of 38 checks passed in headless Chrome against a throwaway API (`frontend/e2e`), covering roles, tenant isolation, session expiry, sign-out, outage, the AI pages, scheduling with review, and tablet and phone layouts. The live tables were byte-identical before and after.
- Database roles: 29 of 29 checks passed in a throwaway database (`deploy/postgres/check_roles.py`).
- Backend suite, once, without a model: 483 passed and 8 skipped (live Ollama). Remote CI has **not** run for Phase 9, because nothing has been pushed.

Phase 8, checked on 2026-12-19. Method and tables are in [docs/phases.md](docs/phases.md).

- **Full suite without a model**, at `61ba4b7`, in a clean copy without `.env`, with the CI steps and an empty database: 475 passed and 8 skipped (the live Ollama tests), in 12.6 minutes.
- **After later fixes**, the twelve affected test files with live Ollama: 335 passed, none skipped, in 10.7 minutes. This includes the 8 live tests and 3 new ones. The full suite was not run again.
- **Headless Chrome** against the real API, on the demo restaurant in a throwaway schema: all 17 pages as owner and as manager without errors, the 6 pages of kitchen staff, an order log imported, replayed and a bad
  file refused, waste recorded, access given, forms kept after leaving a page. Kitchen staff, a non-member and requests without a token were refused, and a second restaurant saw none of the records. The live tables were unchanged.
- That check found three faults, now fixed: a benefit shown without naming its strategy, long text cut off in the same table, and a gap listed twice in AI Manager answers. The table was looked at again in Chrome; the
  AI Manager fix was checked by a test only.
- **Response times** on the demo restaurant, median of 15: orders and stock 4 ms, data quality 22 ms, replay of 14 orders 13 ms, readiness 2 ms, diagnostics 161 ms (it asks Ollama). Pages opened in 0.2 to 3.2 seconds. A
  scheduling comparison took 4.7 seconds. `v0.10.0` was not measured in the same way, so there is no comparison.
- **GitHub CI**, separately from the local results: [run 50390830951](https://github.com/iscompg/L_Atelier/actions/runs/50390830951) passed on `65fcd2a`, on Linux without a model. For the release only the version number, the CI trigger and documents changed.
- **Migration 0009** was applied to a restored copy of the configured database and kept every row. The configured database itself is still at 0008.
- No dependency or model was added.

Release check, 2026-12-19:

- Phase 7C was driven in headless Chrome against the real API, on the demo restaurant in a throwaway schema: Intelligent Scheduling, Digital Twin, What-If Analysis,
  the AI Manager, submitting and approving a proposal, and access by role. No page errors. Review changed only the monitoring tables, and the live tables were unchanged.
- That check found one fault. After leaving the Digital Twin and returning, the form went back to its defaults while the earlier result stayed on screen. The form now keeps the settings
  of the run, and a line above the result names its scenario. Checked again in Chrome.
- Targeted tests after the fix (`test_simulation.py`, `test_what_if.py`, `test_scheduling.py`): 56 passed. The full suite was not run again; its last result is the 454 below.

Phase 7C, checked on 2026-12-18:

- Full suite with `RUN_LIVE_OLLAMA=1`: 454 passed, none skipped, in 10 minutes. 9 of the tests are new; 4 earlier tests were updated for the fifth policy.
- 800 frozen scenarios under five preparation-time settings, run at `075b12f` and again on the bounded application version at `f5e896e`. Replanning beat Collaborative at every
  setting and was chosen by the rule fixed beforehand. No limit broken in 56,000 runs.
- What-if analyses on the demo restaurant take at most 17 seconds, inside the 25-second limit. No migration or dependency was added.

Phase 7B.1, checked on 2026-12-16:

- Full suite without the live model: 431 passed, 8 skipped (the live Ollama tests). 22 of the tests are new.
- 600 frozen test scenarios, run once at `99c86b2`. The order-level agent minus shortest first: reward +0.16 (+0.07 to +0.26). Minus replanning: -0.01 (-0.11 to +0.09).
- No limit broken in 14,280 test episodes. `app/`, the dashboard, migrations and dependencies are still unchanged from `v0.9.1`.
- Checkpoints are in `artifacts/rl_orders`; `python -m rl.order_train` recreates them. The test run also needs the Phase 7B checkpoint `artifacts/rl/standard-3.json`.

Phase 7A and 7B, checked on 2026-12-16:

- Full suite without the live model: 409 passed, 8 skipped (the live Ollama tests), in 9 minutes. 23 of the tests are new. The live tests were not
  repeated, because `app/` did not change and memory was short.
- 360 frozen test scenarios, run once at `84c55b0`: Q-learning minus Collaborative, reward +0.04 (-0.06 to +0.15). No limit broken in 7,260 episodes.
- Two training runs repeated from scratch gave identical tables. Checkpoints are in `artifacts/rl`, which Git ignores; `python -m rl.train` recreates them.
- `app/`, the dashboard, migrations and dependencies are unchanged from `v0.9.1`.

Phase 6.1, checked on 2026-12-15. Method and full tables are in [docs/phases.md](docs/phases.md).

- Full suite with `RUN_LIVE_OLLAMA=1` on the released code (`98d1456`): 394 passed, none skipped, in 11 minutes. An earlier run that day had 1 failure
  and 2 setup errors, all memory allocation errors on a computer short of memory and disk space. Nothing was changed between the runs.
- 104 frozen questions, run once at `c2f85eb`: 97 correct, against 39 for the earlier Manager and 28 for Adaptive. Marked complete but wrong: 3 of 66. This is the held-out score.
- The same questions after fixes, at `49d8281`: 103 of 104. This is a regression check, not a held-out score.
- `app/llm/assistant.py`, `app/llm/intent.py` and the dashboard page changed after `49d8281`, so neither score measures the released code. The questions were not run again.
- Phase 5B manager benchmark rerun on 2026-12-14: 24 of 24, so the earlier Manager is unchanged.
- Dashboard code driven against a running API on a throwaway schema: eight questions with follow-ups, every page, roles, separation between
  restaurants and a refused command. Operational tables unchanged. The browser check was on 2026-12-14, before the last wording fix.
- No migration or dependency was added.

Phase 6, checked on 2026-12-14:

- Full suite with `RUN_LIVE_OLLAMA=1` on the final code: 321 passed, none skipped, in about 10 minutes.
- Over HTTP in a throwaway schema: the three new pages in a browser, forecasts, simulation, and a what-if analysis submitted and
  approved. Approval was refused after a record changed. Operational tables were otherwise unchanged.
- No migration was added. New dependencies: `scikit-learn` and `scipy`.
- Phase 5 benchmarks rerun at `16351f9` as regression checks only; they are not new scores. No regression was found:

| Set | Before | After |
|---|---|---|
| Specialists, three sets | 61 of 61 | 61 of 61 |
| Manager (hybrid), Phase 5B.2 sets | 24 and 24 of 24 | 24 and 23 of 24 |
| Manager (hybrid), 5D questions | 22 of 31 | 25 of 31 |
| Manager (hybrid), model failing | 17 of 25 | 17 of 25 |

  The 5D gain comes from the refusal fix already in `v0.8.0`, which the earlier run predates. Two hybrid cases were lost, `a-40` and `e-13`.
  Asked 24 times on the old and new code, they passed 21 and 21 times, and 1 and 2 times, so this is model variation.
- The review found one fault, now fixed. "Tomorrow" was answered as complete with the day after the last record, even when that was not
  tomorrow. Such answers are now `partial`, and record age uses the restaurant's local date.

| Set | Commit | Result |
|---|---|---|
| 6A forecasting | `e81be84` | No trained model beat a simple average on Balaji; 9.9 against 14.4 units error on synthetic series |
| 6B simulator | `0263655`, then `2d6507f` | First run found a FIFO bug; after the fix 60 of 60 on the old and a new set |
| 6C what-if | `7609796` | 19 recommendations, none wrong on new seeds; 5 gains missed |

### Phase 5

Checked on 2026-12-13 with the code at `8d83875`, unchanged in `v0.8.0`:

- Full suite with `RUN_LIVE_OLLAMA=1`: 253 passed, none skipped, in under 7 minutes.
- After the rename to L'Atelier: 254 passed, none skipped (one new test checks the API title). Database records unchanged.
- End to end over HTTP in a throwaway schema: login, restaurant switch (through the API), every dashboard page, all six AI
  modes, a cited document answer, a plan submitted and approved, and a monitoring scan. Operational tables were unchanged.
- No migration was added; the configured database stays at 0008, the head.

Evaluations. Each new set was frozen, then run once from a clean tree; [docs/phases.md](docs/phases.md) has the full tables.

| Set | Commit | Result |
|---|---|---|
| 5C planning, 24 scenarios | `93330a9` | Conflict F1 100% against 46% for independent aggregation; no plan wrongly labelled feasible |
| 5D planning, 40 scenarios | `986bab8` | Conflict F1 100% against 47%; no plan wrongly labelled feasible; 1 of 102 startable requests left out |
| 5D questions, 31 | `885ff6d` | Hybrid manager 22, rules 20, model-driven 20, general 17, adaptive 16, separate specialists 16 |
| Phase 5B.2 regression sets | `e3db4fe` | Manager 24/24 on both; rerun for Phase 6, see above |

The refusal fix came after this 5D run.

## 7. Known issues, in suggested order

**1. No independent human evaluation.**
The AI assistant that built the system wrote the 5C and 5D scenarios (54 of the 64 planning ones are seeded random).
Collect about 20 questions from real restaurant staff, agree the expected answers first, and run them once.

**2. Wording still decides what is understood.**
The conversational Manager reads questions with rules in `app/llm/intent.py`. Wording they miss goes to the model, and the answer is then `partial`.
Add wording there with a test; do not add whole questions. A command its refusal rules do not list gets facts instead, but cannot write.
The earlier Manager scored 22/31 and wrongly marked 4 answerable or unsupported questions `complete` (e-08, e-16, e-24, e-26).
`unrecorded` in `app/llm/manager.py` lists the unsupported requirements it can recognise. Refusal patterns in
`app/llm/api.py` are also word lists; an unlisted command gets facts instead of a refusal, but cannot write.

**3. Completion checks apply to the two managers only.**
`/agents/{name}`, `/ai/agent` and `/ai/adaptive` report `complete` when a report ran, even if it did not answer.

**4. Adaptive mode fails when the model is down.**
It returned an error for 17 of 20 questions in an outage. The manager keeps answering from rules.

**5. Planning limits.**
Staffing is checked only as a minimum headcount from Operations Center; nothing links staff skills to stations. With more
than 12 requests, `most_orders` uses a heuristic. It also counts a dish request only at its full quantity.

**6. "How many units make up sales?" is refused.**
"Make up" is on the refusal list as a request to invent figures (benchmark case sales-07).

**7. Forecasts and simulations rest on thin data.**
Phase 8 now records start and finish times, but no real ones exist yet.
The Balaji sales end in March 2023, look random and are not linked to the demo menu. Their 80% intervals covered 73% of test
dates. A restaurant's own orders exclude today, so a "tomorrow" forecast
from them is always `partial`. Simulated arrival rates are assumed, and FIFO is only an assumed current practice. Real order timestamps would fix most of this.

**8. Leftover test schemas.**
The configured database has three `test_arora_…` schemas. Two are of unknown origin; the third is probably from a test run that was stopped.
They were left alone; ask before dropping them.

**9. CI actions are dated.**
The workflow passes, but GitHub warns that `actions/checkout@v4` and `actions/setup-python@v5` target an old Node.js version. CI never runs the 8 live Ollama tests.

**10. Before any deployment.**
[docs/deployment.md](docs/deployment.md) has the layout. HTTPS (Caddy), least-privileged roles and production start checks are prepared, but none has run on a server. The configured database still uses the `postgres` superuser.
The sign-in limit is kept in one process, and there are no request-rate limits at the proxy.

**11. Web app gaps.**
Streamlit's AI comparison modes, manual one-row setup entry and Excel templates are not in the web app,. Keep Streamlit until these are covered. Kept page state (planning pages) is lost on a full page reload. A cold Ollama model loads more slowly than the assistant waits, so the first unclear question after a restart is answered by rules.

## 8. What comes next

0. Review Phase 9, push the branch, let CI run (it adds a frontend job, a types check and the roles check), and merge if it passes.
1. Collect the independent human evaluation described in section 7, item 1.
2. Run a pilot with [docs/pilot.md](docs/pilot.md) to collect real start and finish times, deliveries and waste. Replanning's advantage depends on how accurate the menu's preparation times are, which is unknown.
   Then read the calibration tab, replay past days, and only then decide whether the simulator needs changing.
3. Do not start multi-agent learning without records of purchasing costs, spoilage or staff skills. [docs/phases.md](docs/phases.md) has the reasons.

Working conventions so far: one branch per phase, small commits with the reason in the message, tests with every
behaviour change, and evaluation results committed alongside the code they measure.
