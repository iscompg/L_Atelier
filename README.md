# L'Atelier

An AI-assisted restaurant operations platform. L'Atelier tracks orders, stock, kitchen capacity and staffing for several
restaurants, answers questions from their records, detects problems, and proposes plans that a person approves.

It runs entirely on local infrastructure: PostgreSQL for data and a 3-billion-parameter model served by Ollama.

**Status:** Phases 1 to 10A are complete (version 0.13.0; published versions are under the repository's releases). Phases 9.5 and 9.5.1 make Ask L'Atelier's answers shorter and plainer, with a Brief / Standard / Detailed choice, follow-ups such as "tell me more" and "is that enough?", questions suggested from each restaurant's records, Stop and Try again, refusals that say where a change can be made, and a note on where missing records can be added. Phase 9.4 adds platform administrators, controlled restaurant registration, invitations, everyday page names and summary-first answers; it needs migration 0010. Phase 10A (`v0.13.0`, released on 2026-12-25) adds row-level security (migration 0011), restricted database roles, request limits, daily backups with restore tests and supervised local services; it runs on one machine only and is not deployed publicly. Phase 9 adds the React web app, with light and dark themes, browser sessions in secure cookies, least-privileged database roles and a deployment layout that has not run on a server. Streamlit stays as a fallback. Phase 8 prepares for a first pilot: it records real order times, deliveries and waste,
checks the quality of the records, imports past data, and adds recovery and security measures. No pilot has taken place.

**Upgrading from `v0.10.0`** needs database migration 0009. Back up first and follow [docs/operations.md](docs/operations.md).

## The problem

Restaurant decisions cross departments. An order can have enough chicken but no free station; two orders can each fit
alone and still run out of stock together. General chat assistants handle this poorly: they guess missing figures, miss
conflicts between departments, and present incomplete answers as complete.

L'Atelier takes a stricter approach:

- Every figure in an answer comes from a database query or a cited document, not from the model.
- Rules decide where they can. The model helps only where wording is ambiguous.
- Missing information is reported as unknown, never filled in.
- Agents are read-only. People approve recommendations, and approval records a decision without carrying it out.

## Features

- **Operations:** menu, orders, recipes, stock, stations, shifts and suppliers, with stock and station slots reserved in one
  transaction when an order starts.
- **Multi-restaurant access:** accounts, four restaurant roles and database-level separation between restaurants. Restaurants are registered by a platform administrator, who has no access to their records; owners activate their account from a one-time link and invite their team ([permissions](docs/permissions.md)).
- **Guided onboarding:** a readiness checklist says in plain words what is still missing (details, stations, menu, stock, recipes, team) and links to the checked imports.
- **Analytics:** sales, demand, shortages, kitchen load, staffing and blocked orders.
- **AI Manager:** ask in everyday words. It works out what is needed, asks only the relevant agents, checks that the question was answered,
  and shows who did what. Follow-up questions work. Six earlier modes remain for comparison.
- **Collaborative planning:** agents propose work, detect conflicts, revise, and return plans labelled feasible, infeasible
  or unknown.
- **Demand forecasting:** next-day and seven-day forecasts with intervals, refused when the records are insufficient.
- **Digital twin:** simulates the kitchen on a copy of the records and compares ways of ordering the work.
- **What-if analysis:** compares alternatives with no change and recommends one only when the simulated gain is clear.
- **Intelligent scheduling:** compares ways of choosing the next order, including replanning the visible queue, and shows who waits longer.
- **Records of what really happened:** start and finish times, deliveries and waste, with a report of what the records can and cannot support, and replay of a past day.
- **Safe imports:** setup files, past sales and past orders from CSV or Excel, previewed first and saved completely or not at all.
- **Knowledge base:** document upload, semantic search and cited answers.
- **Monitoring:** scheduled scans, alerts, proposals, expiry and an audit log.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit dashboard] -->|HTTP, session token| API[FastAPI]
    API --> AUTH[Authentication, roles and restaurant scope]
    AUTH --> OPS[Operations and analytics]
    AUTH --> MGR[AI Manager]
    MGR --> WI
    AUTH --> COL[Collaborative planning]
    MGR --> AG[Inventory, Kitchen, Staff and Demand agents]
    COL --> AG
    COL --> RULES[Constraint and feasibility rules]
    AUTH --> FC[Demand forecasting]
    AUTH --> WI[What-if analysis]
    WI --> SIM[Digital twin on copied records]
    SIM --> RULES
    AG --> FC
    FC --> DB
    WI -->|submitted by a person| REVIEW
    AUTH --> RAG[Knowledge base and memory]
    AG --> OPS
    MGR -.->|only for ambiguous wording| LLM[Ollama: qwen2.5:3b]
    RAG --> EMB[Ollama: nomic-embed-text]
    WORK[Monitoring worker] --> REVIEW[Proposals and audit log]
    COL -->|submitted by a person| REVIEW
    REVIEW --> HUMAN[Human approval]
    OPS --> DB[(PostgreSQL and pgvector)]
    RAG --> DB
    REVIEW --> DB
```

### Specialized agents

| Agent | Reports on |
|---|---|
| Inventory | Stock against reorder levels, shortages and replenishment amounts |
| Kitchen | Station load, free slots, order status and blocked orders |
| Staff | Roles, shifts and availability |
| Demand | Past sales by day, week or month, and forecasts up to seven days ahead |

Each runs a LangGraph workflow with its own permitted tools, a deadline, and evidence for every finding.

### Manager Agent

The Manager splits a question into parts, delegates each to the right specialist, checks the returned evidence and states
which parts were not answered. Its default hybrid mode uses rules first and calls the model only for wording the rules
cannot place. Rules-only and model-driven modes remain available for comparison.

### Collaboration and conflict resolution

For planning questions, agents exchange typed proposals. All proposals are checked together against station slots, stock,
staffing minimums and reorder levels. The kitchen and inventory agents revise for at most three rounds, and the result is
verified against a second read of the records. Conflicts the agents cannot fix, such as too few staff, go to a person.

### Forecasting, digital twin and what-if analysis

The forecaster compares simple averages with trained models on later dates and uses the simplest one that does well. The digital twin is a
discrete-event simulator that never writes to the restaurant's records. What-if analysis runs each alternative on the same simulated
orders. It recommends one only if it breaks no limit and its gain repeats on separate random seeds. Order rates and shortages in
these scenarios are synthetic, and no profit is estimated.

### Knowledge base and memory

Uploaded documents are split, embedded and stored in pgvector; answers cite the passage they quote. Agents can keep notes
between sessions, but only after a person approves them. Neither documents nor notes can change permissions or plans.

### Monitoring and human approval

A worker scans for low stock, busy stations, blocked orders and staffing gaps. It raises alerts and proposes a review.
Approval rechecks the current records, refuses stale or expired proposals, and is written to the audit log.

## Technology

Python 3.11, FastAPI, SQLAlchemy 2, Psycopg 3, Alembic, PostgreSQL 19 with pgvector, LangGraph, scikit-learn,
Ollama, pytest. The web app uses React 19, TypeScript and Vite, with light, dark and system themes ([docs/frontend.md](docs/frontend.md)). The earlier Streamlit dashboard is kept as a fallback.

## Getting started

You need Python 3.11, PostgreSQL 19 with the [pgvector](https://github.com/pgvector/pgvector) extension,
[Ollama](https://ollama.com) and Node.js 24 or later. Commands are for PowerShell.

**1. Install**

```powershell
git clone https://github.com/iscompg/L_Atelier.git
cd L_Atelier
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -c constraints.txt
```

**2. Configure.** Create an empty PostgreSQL database, then copy the template and enter your own database details. `.env` is
ignored by Git. The vector extension must exist before the next steps; a database administrator can create it.

```powershell
Copy-Item .env.example .env
psql -U postgres -d latelier -c "CREATE EXTENSION IF NOT EXISTS vector"
```

**3. Get the models**

```powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
```

Start Ollama if it is not already running: `ollama serve`.

**4. Prepare the database**

```powershell
python -m alembic upgrade head      # tables and a synthetic demo restaurant
python -m app.knowledge_index       # knowledge base index
python -m app.ingest sales          # public sales history
python -m app.auth                  # asks for the first owner's username and password
```

**5. Run**, each in its own terminal:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
python -m app.monitor_worker --poll-seconds 5     # optional background monitoring
cd frontend; npm ci; npm run dev                  # the web app
```

Open the web app at http://127.0.0.1:5173. It reaches the API through its own origin (`/api`), and its session is a secure cookie.
The Streamlit fallback runs at http://127.0.0.1:8501 with `python -m streamlit run dashboard/main.py --server.address 127.0.0.1`.
For a server, see [docs/deployment.md](docs/deployment.md).

## API

Interactive documentation is at http://127.0.0.1:8000/docs. Sign in with `POST /auth/login` and send the returned token as
`Authorization: Bearer <token>`.
The web app uses `POST /auth/browser-login` instead. It sets an HttpOnly cookie, and requests that change something must then send `X-Latelier-CSRF: 1`.
`GET /auth/options` says whether registration is open (`ALLOW_REGISTRATION`, closed by default since Phase 9.4).

The web app uses everyday names for these features (Ask L'Atelier, Smart Planning, Restaurant Simulator, Try a Scenario, Expected Sales and others); [docs/navigation.md](docs/navigation.md) maps them to the technical names used here.

| Endpoint | Purpose |
|---|---|
| `POST /agents/assistant` | Any question, with follow-ups (dashboard default) |
| `POST /agents/manager` | Earlier Manager, kept for comparison |
| `POST /agents/{inventory, kitchen, staff, demand}` | Question to one specialist |
| `POST /agents/collaborate` | Candidate plans for competing work |
| `GET /forecasts/demand`, `GET /forecasts/audit` | Forecast, and the quality of the records behind it |
| `GET /simulation/snapshot`, `POST /simulation/run` | Digital twin |
| `POST /what-if/analyse` | Compare alternatives with no change |
| `POST /monitor/plans`, `POST /monitor/what-if` | Submit a plan or analysis for human review |
| `POST /monitor/proposals/{id}/review` | Approve or reject |
| `GET /data/quality`, `GET /data/replay` | What the records support; a past day replayed under other strategies |
| `/platform/restaurants`, `/platform/requests`, `/platform/audit` | Platform administration: restaurants and owners, restaurant requests, log |
| `POST /restaurants`, `GET /restaurants/requests` | Ask for a restaurant (waits for approval) |
| `/auth/invitations` (`inspect`, `accept`) | Owner invites staff; activation from a link |
| `GET /setup/readiness`, `PUT /setup/profile` | What the restaurant still needs; the owner's details |
| `GET /health/ready`, `GET /diagnostics` | Readiness for the server; component status for owners and managers |
| `POST /ai/adaptive` | General assistant |
| `/analytics/*`, `/orders`, `/inventory`, `/knowledge` | Operations, reports and documents |

## Tests

```powershell
python -m pytest -q                                  # without the live model
$env:RUN_LIVE_OLLAMA='1'; python -m pytest -q        # includes live Ollama tests
```

Each test creates and removes its own schema in the configured database, so the database user must be allowed to create
schemas. For Phase 8, 475 tests passed without a model in a clean copy, and after later fixes the 335 tests of the affected files passed with live Ollama. Separately, the tests without a model passed on GitHub ([run 50390830951](https://github.com/iscompg/L_Atelier/actions/runs/50390830951)). The test process needs about 1.2 GB of memory, besides the model.

## Evaluation

Cases were fixed before each first run, and answers were graded against separately written SQL or exhaustive-search checks.

**Collaborative planning, 64 scenarios** (54 generated from fixed random seeds), compared with judging each request alone:

| Measure | Collaborative | Each request alone |
|---|---:|---:|
| Conflict detection F1 | 100% | 46% and 47% on the two sets |
| Station or stock limits broken by the first plan | 0 | 52 |
| Resolvable conflicts resolved | 215 of 215 | 0 of 215 |
| Plans wrongly labelled feasible | 0 | 0 |

Nine collaborative first plans fell below a staffing minimum. All nine were labelled infeasible and passed to a person.
These results show that the stated rules are applied correctly, not that they cover everything in a real kitchen.

**Analytical questions, 31 new cases:**

| System | Correct | Incomplete answers marked complete | Median time |
|---|---:|---:|---:|
| General agent | 17 | 17 | 588 ms |
| Adaptive | 16 | 17 | 494 ms |
| Specialists asked separately | 16 | 20 | 2002 ms |
| Manager, rules only | 20 | 7 | 30 ms |
| **Manager, hybrid** | **22** | **7** | **63 ms** |
| Manager, model-driven | 20 | 7 | 1144 ms |

- These scores predate a fix that refuses more kinds of command. A later rerun, as a regression check, gave the hybrid manager 25.
- The gaps between manager modes are too small to be meaningful.
- The questions were generated with AI assistance during development. **Evaluation by independent people is still pending.**

**AI Manager (Phase 6.1), 104 questions** frozen before the work and run once:

| System | Correct | Marked complete but wrong | Old forecast shown as current | Median time |
|---|---:|---:|---:|---:|
| Adaptive | 28 | 50 of 73 | 4 | 619 ms |
| Earlier Manager | 39 | 22 of 52 | 3 | 36 ms |
| **AI Manager** | **97** | **3 of 66** | **0** | **30 ms** |

The AI assistant that built the system also wrote these questions, which favours the new Manager. The grader also rejected the wording of 8 correct refusals by the earlier
Manager and 7 by Adaptive. The code changed after this run, so the score does not measure `v0.9.1` exactly.

**Phase 6**, on newly generated cases:

| Part | Result |
|---|---|
| Forecasting, Balaji sales | No trained model beat a simple average. Average error 11.2 units a day, 47% of sales |
| Forecasting, 24 synthetic series | Error 9.9 units, against 14.4 for a 28-day average; worse than it on three kinds of series |
| Simulator, 120 random kitchens | Matches an independent calculation, after a first run that found and led to one bug fix |
| What-if, 48 synthetic restaurants | 19 recommendations, all better on new seeds; 5 clear gains missed; 10 sent to a person |

**Phase 7**, a Q-learning agent that picks among the four scheduling policies, on 360 new synthetic scenarios: no measurable gain over the
strongest existing policy (reward +0.04, 95% interval -0.06 to +0.15). It beat first-come, first-served, but so does that policy. It stays an experiment and is not used
by the application.

**Phase 7B.1**, an agent that chooses individual orders, on 600 new synthetic scenarios: better than the strongest simple rule (shortest order first) by 0.16 reward
(95% interval 0.07 to 0.26), but level with replanning the visible queue by search, which needs no training (-0.01, -0.11 to +0.09). Both complete about 2% more orders than the existing
Collaborative policy, and the longest wait is longer. Also an experiment only.

**Phase 7C**, replanning with uncertain preparation times, on 800 new synthetic scenarios under five settings: reward above Collaborative at every setting
(+0.96 to +1.24), about 0.3 more completed orders and one minute less mean wait. The longest wait rose by 5 minutes. With 30% spread or underestimated times it no longer
beat simply starting the shortest order first. Replanning is now offered in the digital twin and what-if analysis, and recommended only with human approval.

**Phase 8B**, forecasting on the Balaji sales with a frozen protocol: the simple average again did best. Its error was 47% of sales, and it always underestimated days with 30 or more units. The test
dates had been used once before, so this is a repeat measurement.

The Balaji forecast intervals were built for 80% coverage and reached 73%. These results test the software against its own
assumptions, not against a real kitchen.

Full tables are in [docs/phases.md](docs/phases.md) and raw results in [evaluations/](evaluations/). Recorded results cite
original commit hashes, listed in [docs/commit-map.md](docs/commit-map.md).

## Data

- **Sales history:** 1,000 transactions from a public Kaggle dataset (Apache 2.0).
- **Demo restaurant:** synthetic menu, orders, stock, stations and staff. It is not linked to the sales history.
- **Indian Food 101:** optional and not included, because its licence does not allow redistribution.

[data/README.md](data/README.md) has sources, licences and download instructions.

## Repository structure

```text
app/            API, operations, analytics, forecasting, simulation, access control and monitoring
app/llm/        Assistant modes, specialists, Manager Agent and collaborative planning
rl/             Reinforcement learning experiments in the simulator, separate from the API
frontend/       React and TypeScript web app, its tests and browser checks
dashboard/      Streamlit pages (fallback)
deploy/         Reverse proxy, database roles, environment examples and container files
migrations/     Alembic database migrations
evaluations/    Frozen cases, runners, checks and recorded results
tests/          Automated tests
docs/           Phase reference, pilot guide, operations and recovery, roadmap and commit map
data/           Source data and licences
HANDOFF.md      Current state, rules and known issues for developers
```

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Database, orders, analytics and dashboard | Complete |
| 2 | Evidence-based AI answers, benchmark, multi-restaurant access, onboarding | Complete |
| 3 | Tool calling and cited knowledge base | Complete |
| 4 | Stateful agent, approved memory, monitoring and review | Complete |
| 5 | Specialists, Manager Agent, collaborative planning and evaluation | Complete |
| 6 | Demand forecasting, digital twin and what-if analysis | Complete |
| 6.1 | Conversational AI Manager | Complete |
| 7A, 7B | Reinforcement learning in the digital twin, one agent | Evaluated, no gain over existing rules; research code only |
| 7B.1 | Choosing individual orders, schedule search | Evaluated, beats simple rules but not an untrained planner; research code only |
| 7C | Replanning in the digital twin, what-if analysis and an Intelligent Scheduling page | Complete |
| 8 | Real records, data quality, recovery, security and pilot documents | Complete; a pilot and real calibration still need a restaurant |
| 9 | Web app, secure browser sessions, database roles, deployment configuration | Complete, released as `v0.12.0`; not deployed publicly |
| 10B.0 | Client experience: everyday questions, planning by goal, guided scenarios and simulator, one design for every page ([what each page is for](docs/client-experience.md)) | Merged into `main` with its corrections (10B.0.1); not released or installed |
| 10B.0.2 | New look and movement, finder, spoken answers, labelled AI advice | Merged into `main`; not released or installed |
| 10B.1 | Everyday work: files with templates and clear corrections, service pages, plans by urgency, capacity check, Hindi on trial | Merged into `main`; not released |
| 10B.2 | Product quality: every page reviewed for six roles, direct answers, better Hindi (still on trial), accessibility | Merged (pull request #19); not released |
| 10B.3 | Corrections from the first acceptance review: answers as summary, ranked issues, tables and comparisons; tonight told apart from tomorrow's deliveries | On branch `phase-10b2-product-quality`, not merged; acceptance still open |
| Later | Public deployment. Multi-agent RL is not recommended with the data available | Not started |

More detail is in [docs/roadmap.md](docs/roadmap.md).

## Known limitations

- The AI Manager reads questions mostly with rules. Unusual wording goes to a small model and is then shown as only partly answered.
- It can still, rarely, mark an incomplete answer as complete.
- Command refusal relies on word lists. An unusual command may receive facts instead of a refusal, but agents cannot write.
- Adaptive mode returns errors when the model is unavailable. The Manager keeps answering from rules.
- The sales history ends in March 2023, so the coming days cannot be forecast until recent sales are added.
- Simulated order rates are assumed, and first-come, first-served is only an assumed current practice.
- No real start and finish times exist yet, so calibration and replay have only been tested with made-up records.
- Replanning relies on recorded preparation times and can make a long order wait longer. Its gains are simulated, not measured in a kitchen.
- Staffing is checked only as a minimum headcount, because skills are not linked to stations.
- It runs on one Windows machine only, as local scheduled tasks on 127.0.0.1 with daily verified backups ([docs/operations.md](docs/operations.md)). It has not been deployed publicly.
  - Restricted database roles, row-level security, per-role connection rules and request limits are in place.
  - HTTPS through Caddy has been tested locally only, with internal certificates.
  - There is no second factor and no independent penetration test. The existing owners' acceptance checks ([docs/acceptance.md](docs/acceptance.md)) are pending.
  - The application roles share one database credential per instance, so whoever holds it can choose any restaurant ([docs/security.md](docs/security.md)).
- Ask L'Atelier's conversation evaluations use questions written by the AI assistant that built it, not by restaurant staff. On the 34 frozen 9.5.1 questions the improved system first scored 30/34 unseen; 34/34 came after fixing those misses and is a regression score, not unseen performance.
- Follow-ups are matched against a fixed list of phrasings, and a restaurant is recognised by name only when the name contains a word such as Bistro, Cafe or Restaurant, or when the person also belongs to it.
- The web app does not yet have Streamlit's AI comparison modes, manual one-row setup entry or Excel templates. See [docs/frontend.md](docs/frontend.md).

## Licence

[MIT](LICENSE). The included sales dataset has its own [licence](data/README.md).
