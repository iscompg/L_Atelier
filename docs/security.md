# Security model and Phase 10A.4 audit

This page records how L'Atelier separates restaurants and users, what the database enforces and what only the application enforces, and the threats that remain. The audit below was written before any Phase 10A.4 change; the sections after it describe the changes and how they were checked.

## Audit, 2026-12-23 (before changes)

### Authentication and sessions

- Passwords are hashed with Argon2 (`app/auth.py`). A session token is 32 random bytes; only its SHA-256 digest is stored in `auth_sessions`, with an 8-hour expiry and the selected restaurant.
- The browser keeps the token in an HttpOnly cookie. Requests that change something with that cookie must carry the `x-latelier-csrf` header, which another site cannot add without a CORS preflight that the API never allows.
- Failed sign-ins are counted per username, in the API process only: after 10 in 5 minutes, sign-in answers 429. There is no limit per client, and no limit on AI, upload or simulation requests.
- Public registration is off unless `ALLOW_REGISTRATION=true`. In production the API refuses to start if it is on, or if the database role is privileged.

### Authorization

- `authorize()` reads the session, joins the membership for the selected restaurant, applies the role matrix ([permissions.md](permissions.md)), and only then sets `arora.restaurant_id` with `set_config(..., true)`. The setting is local to the request's transaction, so it cannot leak to the next request on a reused pooled connection.
- A platform administrator has no membership, so restaurant routes refuse it (403). Platform routes check `platform_admins` separately.
- Long operations (agent runs, simulations, recovery) re-read the session on a fresh connection and stop if the restaurant, user or role has changed.

### Data inventory (41 tables)

| Class | Tables | Count |
|---|---|---|
| Restaurant-owned operations, behind 20 filtering views | `tenant_` + menu, inventory, inventory_movements, inventory_suppliers, inventory_usage, staff, staff_skills, staff_shifts, orders, order_items, order_events, order_log, metadata, balaji_items, balaji_sales, restaurant_tables, kitchen_stations, menu_stations, recipe_quantities, suppliers | 20 |
| Restaurant-owned, queried directly with `WHERE restaurant_id=` | kb_document, kb_chunk (documents), agent_memory (memories; personal entries are also private to their author), agent_run (private to its user), monitor_config, monitor_alert, monitor_proposal, monitor_audit, import_audit | 9 |
| Accounts and access (global) | users, auth_sessions, restaurant_memberships, invitations | 4 |
| Platform administration | restaurants, restaurant_requests, platform_admins, platform_audit | 4 |
| Shared reference data | indian_dishes, indian_ingredients, indian_dish_ingredients | 3 |
| Migration history | alembic_version | 1 |

The 20 views (`orders`, `inventory` and so on) are owned by the migration role, use `security_barrier`, filter on `arora.restaurant_id`, and have `WITH LOCAL CHECK OPTION`, so writes through them cannot leave the selected restaurant. A view runs with its owner's rights.

### Database roles and grants (live, after Phase 10A.2)

- `latelier_migrator` owns the schema and all 41 tables. `latelier_app` has SELECT, INSERT, UPDATE and DELETE on every table, except `alembic_version` (read only), `platform_admins` (read only) and `platform_audit` (read and append only). Neither role has any special attribute; the database has no functions of its own.
- Through PostgreSQL's default PUBLIC grant, `latelier_app` can connect to every other database on the server (`postgres`, `latelier_demo`, the rehearsal databases), although it can read and create nothing in them.
- The demonstration instance connects to `latelier_demo` as the `postgres` superuser.

### Findings

1. **No row-level security.** None of the 41 tables has it. `latelier_app` can read and write the 20 `tenant_` tables directly, bypassing the views, and the 9 other restaurant-owned tables are filtered only by the `WHERE restaurant_id=` that each query writes. A query that forgets that clause, or a SQL injection, reads every restaurant.
2. **Missing context.** Through the views it fails safely (no rows; inserts are refused because `restaurant_id` would be null). On the 9 directly queried tables nothing depends on the context.
3. **Tenant context is chosen by the application.** `arora.restaurant_id` is an ordinary setting that any session of `latelier_app` may change. The database cannot tell a legitimate change from a forged one.
4. **Unnecessary grants.** The API never writes the three reference tables, never deletes users, restaurants, invitations or restaurant requests, and never needs the `tenant_` tables directly, yet it may do all of these.
5. **Connections to other databases** are possible through the PUBLIC default (above).
6. **Request limits** exist only for failed sign-ins per username; one client can send unlimited AI, upload and simulation requests, and try many usernames.
7. **`/health` always says `"mode": "synthetic_demo"`**, which is wrong for the live instance.
8. **No HTTPS, no host check, no scheduled backups** on the live machine.
9. **Credential exposure, 2026-12-23.** The two role passwords were printed into a working session's command output during Phase 10A.2 and replaced immediately. In Phase 10A.3 the database was confirmed to refuse the old passwords; this was checked again in Phase 10A.4 (see the results below).

### What a compromised application credential can do

`latelier_app` is one credential shared by every user, and the API itself decides who a user is: it reads password hashes, writes sessions and sets the restaurant context. Anyone holding that password, or running arbitrary SQL through the API, can therefore create a session for any user, choose any restaurant, and read or change any restaurant's data that the role can reach. **No design in this phase prevents that.** Row-level security keyed to a setting the application chooses protects against application mistakes (a forgotten filter, a direct table query, a missing context), not against a compromised application. Protecting against a compromised application would need the database to authenticate each user (a role per user or per restaurant, or a separately credentialled authentication service that issues context the API cannot forge). That is recorded as a residual risk, not claimed.

## Changes in Phase 10A.4 (branch `phase-10a4-security-hardening`; not yet live)

| Finding | Change |
|---|---|
| 1, 2: no row-level security | Migration 0011 enables row-level security on the 29 restaurant-owned tables. A row is visible and writable only when its `restaurant_id` equals `arora.restaurant_id`. With no restaurant selected nothing is visible and every insert is refused, and a malformed value fails the query. `python -m app.knowledge_index` gives `kb_chunk` the same policy. Reversible; changes no row. |
| 1, 4: direct access, unnecessary grants | `roles.sql` revokes every right on the `tenant_` tables from the application role, so the owner-rights views remain its only path. It also makes the reference tables read only and removes DELETE on accounts, restaurants, invitations and restaurant requests. |
| Worker without context | The monitoring worker finds the next due restaurant through `latelier_claim_due_monitor()`, which runs as the tables' owner, returns only a restaurant id, keeps its schedule row locked, and cannot be called by PUBLIC. The worker then selects that restaurant for its transaction. AI Manager recovery now also selects the restaurant on its own connections. |
| 5: other databases | `deploy/postgres/pg_hba.latelier.conf`: per-role connection rules, rehearsed on a temporary cluster, leaving other roles and services unaffected. Not applied to the live server. |
| 6: request limits | `app/limits.py` (`RATE_LIMITS`): sign-in per client address, and AI, uploads and simulations per session, each answering 429 with `Retry-After`. Behind Caddy the real client address is used and a forged `X-Forwarded-For` is replaced. Turning the limits off is refused in production. |
| 7: health | `/health` reports `mode` from `LATELIER_INSTANCE` (`live`, `demo`, `rehearsal`, `development`) and `environment`. |
| 8: HTTPS, host, backups | The Caddyfile was tested over HTTPS on this machine, its upstream made configurable, and a 5 MB body limit added at the proxy. `ALLOWED_HOSTS` adds a host check, and `/docs` and `/openapi.json` are not served in production. `scripts/backup.py` and `deploy/backup-task.ps1` are prepared but not scheduled. |
| 9: replaced passwords | Re-checked in this phase on 2026-12-23: the database refuses both replaced role passwords and accepts the current ones. |
| Administrator credentials | `python -m app.platform reset-admin-password` (console only, platform administrators only) sets a new password, ends every session of that account and records the reset. |

Sessions and CSRF are unchanged. The restaurant context is transaction-local, so a reused pooled connection starts with none; a test shows this. The error handling was not changed, and error responses were not re-tested in this phase.

## Verification, 2026-12-23

- **Regression tests** (`tests/test_security_hardening.py`, 11 tests) run as a separate non-owner role, because the suite's own connection owns the tables and is not filtered. They cover:
  - policies on exactly the 29 tables;
  - a missing context, which shows nothing and refuses writes;
  - with restaurant 1 selected: no read, update or delete of restaurant 2, no forged owner on insert, and no moving a row out;
  - a malformed context, which fails;
  - a context that does not outlive its transaction on the same pooled connection;
  - two owners' API requests alternating on one connection, each seeing only their own stock;
  - choosing a restaurant without a membership, which is refused;
  - the worker running as that role;
  - request limits, including a made-up token that cannot dodge the sign-in limit;
  - the health and host settings;
  - the administrator password reset.
- **Residual risk, as a test:** the role may still choose restaurant 2 and read it.
- **Full suites:** backend 552 passed, 8 skipped, on a disposable database; the files changed afterwards were run again and passed. Frontend 46 of 46.
- **Role check:** `deploy/postgres/check_roles.py` passed 42 of 42.
- **Rehearsal A** (`latelier_rehearsal_10a`, upgraded to 0011 as its migration role): 40 tables unchanged; the HTTP acceptance script passed 33 of 33 against the new code in production mode; headless Chrome through Caddy passed 12 of 12.
- **Rehearsal B** (`latelier_rehearsal_10a4`, restored from a live backup taken that day): the proposed live procedure ([upgrade-0011.md](upgrade-0011.md)) left 40 tables unchanged.
  - 28 of 28 non-destructive probes passed as the application role, including the production start check and the worker.
  - Downgrade to 0010 and upgrading again each left every earlier table identical.
- **Demonstration copy** (`latelier_demo_rehearsal_10a4`): restricted roles and 0011; 10 of 10 checks across owner, manager, kitchen, service and administrator.

## Phase 10A.6: applied infrastructure, 2026-12-23

- **Connection rules** (`pg_hba.conf`): each application role reaches only its own database over loopback. Checks: 52 of 52 on a temporary cluster, then 48 of 48 on the server.
- **Demonstration database:** at 0011, with its own restricted roles (`latelier_demo_migrator`, `latelier_demo_app`). Registration is closed and it runs the same code as live.
- **Daily backups:** a read-only backup role, restore tests and failure reporting.
- **Services:** supervised local services on 127.0.0.1.

Details and verification: [phases.md](phases.md), section 10A.6.

## Phase 10A.7: final local verification, 2026-12-23

- **Database network:** PostgreSQL listens on `0.0.0.0` and `::`, but `pg_hba.conf` accepts loopback only, no inbound firewall rule covers it, and every connection comes from this machine. A loopback-only change is prepared (`deploy/windows/postgres-localhost.ps1`, rehearsed) and awaits approval, because it restarts the database.
- **Firewall findings, not changed:** inbound allow rules on the Public profile, any port, exist for the global Python 3.11 (which the live and demo APIs run on, through their virtual environment) and for two Node.js copies. They are harmless while every server binds 127.0.0.1, but a mistaken `--host 0.0.0.0` would be reachable on a public network. Removing or limiting them needs approval.
- **Verified:**
  - live: restricted roles and row-level security (36 of 36);
  - demo, through the API: role and tenant rules (72 of 72), covering cross-restaurant switching, tampered sessions, kitchen staff without POST, waiters without inventory, and the administrator without restaurant data;
  - both instances: closed registration, the host check, hidden API documentation and correct identification (`live/production`, `demo/production`);
  - sign-in limits (per username 10 failures, per address 20 requests in 300 s);
  - `check_roles.py`.
- **Secrets:** none of the six stored database passwords appears in any commit of any branch. No secret-like file is tracked, and `.env` is ignored.
- **Dependencies:** `npm audit` found 0. `pip-audit` found 1: Pillow 13.0.0, CVE-2026-137940, with no fix, pulled in only by Streamlit and not imported. Accepted.

## Remaining threats

1. **A compromised application credential, or arbitrary SQL through the API,** can still create sessions, choose any restaurant and read or change what the role can reach (see above). Mitigations:
   - keep the password in the vault and rotate it after any exposure;
   - the connection rules, applied in 10A.6, confine it to its own database on loopback;
   - keep the API on the database server's loopback.
   A real boundary would need per-restaurant or per-user database identities.
2. **Global tables are not filtered by restaurant:** accounts (including password hashes), sessions, memberships, invitations, restaurant requests and the administration log. Sign-in and the platform pages must read them before a restaurant is chosen, so they are protected only by the application's checks and the narrower grants.
3. **Limits live in one process** and are lost on restart; several API processes would each count separately. The per-username sign-in pause can be triggered on purpose against someone else.
4. **The table owner is not filtered.** The migration role and superusers see every restaurant, and so does the backup role `latelier_backup` (BYPASSRLS, read-only, Phase 10A.6). Backups and the document index rely on that, so those credentials must stay with operators.
5. **There is no second factor and no independent penetration test.** Dependencies were scanned on 2026-12-23 (10A.6): `npm audit` found nothing. `pip-audit` found Pillow 13.0.0 (CVE-2026-137940), which has no fix yet, comes only through Streamlit and is not imported by the application.
6. **No owner acceptance yet:** the existing owners' browser checks ([acceptance.md](acceptance.md)) are pending.
7. **Operations on one machine:** the services and backups run only while the account `HP` is signed in. Backups are not encrypted or copied elsewhere, and PostgreSQL still listens on all addresses (only loopback is allowed by `pg_hba.conf`).
