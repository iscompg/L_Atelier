# Frontend (Phase 9)

A React and TypeScript single-page app in [`frontend/`](../frontend). It replaces the Streamlit dashboard for daily use. Streamlit stays as a working fallback until the gaps listed below are closed.

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Framework | React 19, TypeScript 5.9 (strict), Vite 8 | Typed components; a fast build with no server runtime. TypeScript 6 and 7 conflict with the type generator and linter. |
| Styling | One hand-written stylesheet, system fonts, no UI kit | No downloads at run time. The palette is original, and every text colour meets WCAG AA (4.5:1 or more; body text 13.3:1). |
| Charts | Small SVG components (`components/charts.tsx`) | Lines with interval bands, and bars; no chart library. |
| Routing | Hash routes (`#/orders`) | Works behind any static server and the reverse proxy with no server rewrite rules. |
| API types | Generated from the API's OpenAPI description (`npm run types`) | Response shapes cannot drift silently. CI regenerates them and fails on any difference. |
| Data loading | `useResource` and `useAction` hooks | Handle loading, empty, error and retry states, ignore stale answers, and remount a page when the restaurant changes. |
| Session | HttpOnly, Secure, SameSite=Strict cookie from `POST /auth/browser-login` | Page scripts never see the token, and nothing is kept in browser storage. Every request that changes something sends the `X-Latelier-CSRF` header, which the API requires with the cookie. The API has no CORS, so another site cannot send that header. Bearer tokens still work for Streamlit and scripts. |
| Origin | The browser calls only `/api/...` on its own origin | Vite (development and preview) and Caddy (production) forward `/api` to the API. |
| Business rules | All in the API | The frontend validates input for convenience only. Prices, status changes, permissions, stock and audit are decided by the server. A test checks that the source has no storage access, no console output, no `Authorization` header and no other origin. |

## Pages

Navigation is grouped and depends on the role. The API enforces the same rules: hiding a page is only a convenience. Pages outside a role are refused even when typed in the address bar.

| Group | Page | Who sees it |
|---|---|---|
| Operations | Overview, Orders, Kitchen, Inventory, Menu & recipes, Staff | Owner and manager. Kitchen staff: Orders, Kitchen and Inventory. Service staff: Orders. |
| Insight | Sales, Demand forecasting | Owner, manager |
| Intelligence | AI Manager, Agent workspace (agents, ask one agent, collaborative planning) | Owner, manager |
| | Knowledge base, Agent memory | Everyone. Uploading and approving are for owners and managers. |
| Planning | Scheduling (with replay of a recorded day), What-if analysis, Digital twin | Owner, manager |
| Administration | Operations center, Setup & data (import, data quality, import history) | Owner, manager |
| | Account & access (password; access is owner only), Add restaurant | Everyone |

How the pages keep different kinds of figures apart:
- Every figure carries a label: **Recorded**, **Forecast**, **Simulated**, **Recommendation** or **Synthetic demo data**.
- Every simulated result begins with **Results for:**, followed by its scenario. That text is read from the result, not from the form, so editing the form does not relabel the result shown below it.
- A warning appears when the records have changed since a run (snapshot fingerprint).
- Plans and alternatives reach a person only through **Submit for human review**, and approving one in Operations center records a decision and changes no record.
- The AI pages show the steps the API recorded (`agent_trace`, participants, evidence and citations), labelled as recorded steps rather than model reasoning. Nothing is invented on the client.

## Coverage of the 17 Streamlit pages

| Streamlit page | New page | Endpoints | Browser-checked | Not yet in the new frontend |
|---|---|---|---|---|
| Overview | Overview | `/analytics/health`, `/analytics/summary` | yes | |
| Sales | Sales | `/analytics/historical/{sales,demand,popular-dishes,sales/records}` | empty-history state | |
| Inventory | Inventory | `/inventory`, `/analytics/operations/shortages`, `/operations/movements` GET and POST, `/operations/suppliers` | delivery and waste recorded | |
| Kitchen | Kitchen | `/orders`, `PATCH /orders/{id}/status`, `/analytics/operations/{kitchen,bottlenecks}` | start and complete; each ticket lists its dishes and quantities | |
| Staff | Staff | `/staff`, `/analytics/operations/staff`, `/operations/shifts` | yes | |
| Orders | Orders | `/orders` GET and POST, `/menu`, status with cancellation reason | owner, service staff | |
| AI Manager | AI Manager | `/agents/assistant` (context follow-ups, memory), `/ai/health` | yes | Comparison modes `/ai/chat`, `/ai/agent`, `/ai/adaptive`, `/ai/with-memory` |
| Knowledge Base | Knowledge base | `/knowledge` GET, POST and DELETE, `/knowledge/{id}/reindex`, `/knowledge/search` | upload and cited search | |
| Agent Memory | Agent memory | `/memory` (CRUD with revision, approve, search), `/memory/options`, `/memory/sessions`, `/ai/recover/{id}` | draft and approve | |
| Add Restaurant | Add restaurant | `POST /restaurants` | yes | |
| Restaurant Setup | Setup & data, Account & access | `/setup/{configuration,file,imports}`, `/setup/imports/{dataset}/{preview,commit}`, `/data/quality`, `/auth/memberships` | import, quality, access list | Manual one-row entry; Excel template download (CSV only) |
| Operations Center | Operations center | `/monitor`, `PUT /monitor/config`, `/monitor/run`, `/monitor/proposals/{id}/review`, `/diagnostics` | settings, approval, audit, status | |
| Agent Collaboration | Agent workspace → Collaborative planning | `/agents/collaborate`, `/monitor/plans` | plan submitted | |
| Demand Forecasting | Demand forecasting | `/forecasts/{audit,demand}` | insufficient-data state | |
| Digital Twin | Digital twin | `/simulation/{snapshot,run}` | yes | |
| What-If Analysis | What-if analysis | `/what-if/analyse`, `/monitor/what-if` | yes | Trade-off scatter chart (a table shows the same figures) |
| Intelligent Scheduling | Scheduling | `/what-if/analyse`, `/simulation/run`, `/data/replay/days`, `/data/replay`, `/monitor/what-if` | comparison and submission; replay's no-timings state | |

Also new: specialist and manager agents can be asked directly (`/agents/{name}`, `/agents/manager`, `/agents`), and there is a password change (`/auth/password`).

Digital twin, What-if analysis and Scheduling keep their form, their last result and the open tab after leaving the page, in memory only (`src/lib/memo.ts`, never browser storage). A kept result still shows the scenario it was computed for, even if the form has changed since. Kept state is forgotten on sign-out, when the session ends and when the restaurant changes. A full page reload also forgets it.

The Orders table has a Dishes column. Answers from the AI pages show the server's `**name**` marks as bold text, never as HTML.

## Development

```powershell
cd frontend
npm ci                      # exact versions from package-lock.json
npm run dev                 # http://127.0.0.1:5173, forwards /api to http://127.0.0.1:8000
$env:LATELIER_API = "http://127.0.0.1:8010"; npm run dev   # another API
npm run typecheck; npm run lint; npm test; npm run build
npm run preview             # the production build on http://127.0.0.1:4173, also forwarding /api
```

After changing the API, regenerate the types from the repository root: `python frontend/scripts/export_openapi.py`, then `npm run types` in `frontend/`. For response-only schemas, the export marks every field as required, because responses always contain them.

## Tests

- **Vitest** (`src/test/`, 30 tests):
  - the API client: CSRF header, same-origin cookie, ended sessions, server messages, timeouts and unreachable server;
  - formats;
  - the data table: sorting with `aria-sort`, search, pages and labels for the card layout;
  - role navigation;
  - sign-in, wrong password, session ending during use, refusal by address, and an unreachable service;
  - a source scan for storage, console output, `Authorization` headers and other origins;
  - dish lines on kitchen tickets, kept page state (kept across remounts, forgotten on restaurant change and sign-out) and bold names in answers.
- **Browser** (`e2e/`):
  - `stack.py` starts a throwaway API on its own `test_arora_e2e_…` schema and port, with demo data and four users. It refuses to continue if the migrations did not land in that schema.
  - `browser.mjs` drives headless Chrome over the DevTools protocol, using Node's built-in WebSocket and no other package. It records console errors, uncaught exceptions, requests to other origins and any `Authorization` header as failures.
  - `LATELIER_ONLY=<regex>` runs only the checks whose names match. The model check loads the Ollama model first, from Node, because the assistant waits at most 8 s for it.
  - Results for 2026-12-22 are in [phases.md](phases.md#phase-9-professional-frontend).

```powershell
cd frontend; npm run build
python e2e/stack.py serve D:/Caches/latelier_e2e/info.json 8010        # terminal 1
$env:LATELIER_API = "http://127.0.0.1:8010"; npx vite preview          # terminal 2
node e2e/browser.mjs D:/Caches/latelier_e2e/info.json D:/Caches/latelier_e2e/run
python e2e/stack.py drop D:/Caches/latelier_e2e/info.json             # then delete info.json: it holds the throwaway passwords
```

The last browser check stops the throwaway API on purpose, to test the outage message.
