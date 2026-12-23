# Deployment

How L'Atelier is meant to run on one server for a pilot. Nothing here has been deployed. The database roles were tested in a throwaway database. The proxy and container files were written but **not run**: Docker and Caddy are not installed on the development machine.

## Architecture

```text
browser ──HTTPS──> Caddy (one origin)
                     ├─ /        built frontend (frontend/dist)
                     └─ /api/*   → FastAPI on 127.0.0.1:8000 (prefix removed)
FastAPI ──> PostgreSQL + pgvector   (application role: rows only)
        ──> Ollama on 127.0.0.1:11434   (qwen2.5:3b, nomic-embed-text)
monitoring worker (optional) ──> PostgreSQL
migrations (one-off) ──> PostgreSQL   (migration role: owns the schema)
Streamlit fallback: 127.0.0.1:8501, not published; reach it on the server or through an SSH tunnel
```

Only Caddy listens on a public interface. The API, database, Ollama and Streamlit listen on loopback or a private container network.

## Security settings

| Setting | Where | Effect |
|---|---|---|
| `APP_ENV=production` | API environment | The API refuses to start if registration is open, or if its database role is a superuser, can create roles or databases, can bypass row security, or can create objects. `/diagnostics` shows the same checks as the **Configuration** component. |
| `ALLOW_REGISTRATION=false` | API environment | The default since Phase 9.4. `POST /auth/register` returns 403. Restaurants and their owners come from a platform administrator; owners invite their team (see [permissions.md](permissions.md)). |
| Platform administrator | Server console | `python -m app.platform create-admin`, run interactively with the migration role's connection (the application role cannot write `platform_admins`). Creates a new account only; never promotes an existing one. |
| Session cookie | `app/auth.py` | HttpOnly, Secure, SameSite=Strict, path `/`, 8 hours. Signing out deletes the server session, and a stolen cookie stops working. |
| CSRF | `app/auth.py` | A request authenticated by the cookie must send `X-Latelier-CSRF: 1` for anything other than GET, HEAD and OPTIONS, and so must browser sign-in. A browser adds custom headers only for same-origin requests unless CORS allows it, and the API has no CORS middleware. Keep it that way: adding CORS would need a new CSRF design. |
| Headers | `deploy/Caddyfile` | HSTS, a strict Content Security Policy (`'self'` only; inline style attributes allowed, because React sets some), `nosniff`, `no-referrer`, a restrictive Permissions-Policy, frame-ancestors none. |
| Database roles | `deploy/postgres/roles.sql` | See below. |
| Request limits | `RATE_LIMITS`, `app/limits.py` | Sign-in 20 per 5 minutes per address; AI 30 per minute, uploads 20 per 5 minutes and simulations 10 per minute per session. Each answers 429 with `Retry-After`. `off` is refused in production. |
| Host check | `ALLOWED_HOSTS` | When set, any other `Host` header gets 400. Set it to the public name and `127.0.0.1,localhost`. |
| Instance | `LATELIER_INSTANCE` | `live`, `demo` or `rehearsal`, reported by `/health`. |
| Settings file | `LATELIER_ENV_FILE` | The file read for all settings, default `.env` in the repository root. It is read before the app is built; variables already set in the process win. |
| API documentation | `APP_ENV=production` | `/docs`, `/redoc` and `/openapi.json` are not served in production. |

Still open, as listed in [operations.md](operations.md): the limits are kept in one process, and backups are prepared (`scripts/backup.py`) but not scheduled.

## Database roles

`deploy/postgres/roles.sql` sets up two login roles, created first with passwords from your secret store:

- **`latelier_migrator`** owns the application schema and every table, view, sequence and function in it. It runs `alembic upgrade head` and `python -m app.knowledge_index`, which creates a table.
- **`latelier_app`** is used by the API and the worker. It can select, insert, update and delete rows, and use sequences. It cannot create, alter, drop or truncate anything, cannot change the migration history, and cannot become the migration role.

Neither role is a superuser or can create databases or roles, bypass row security or replicate. `PUBLIC` loses CONNECT on the database and CREATE on `public`. The vector extension is installed by the superuser that runs the script. The tenant views stay owned by the migration role, so the application role reads each restaurant's rows only through them.

```powershell
# as a superuser, once (psql variables give the names)
psql -d latelier -v db=latelier -v schema=public -v migrator=latelier_migrator -v app=latelier_app -f deploy/postgres/roles.sql
# migrations with the migration role's environment (deploy/migrate.env.example)
python -m alembic upgrade head; python -m app.knowledge_index
# run the script again once after the first migration: it then also locks alembic_version
```

**Check**: `python deploy/postgres/check_roles.py`, with a superuser in `.env`.
- It creates a throwaway database and two randomly named roles, applies the script, migrates as the migration role, then uses the API as the application role in production mode.
- It confirms that ten kinds of schema change are refused, that the tenant views show only the selected restaurant, and that everything it created is removed afterwards.
- On 2026-12-22 all 29 checks passed. Since Phase 10A.4 it also checks the narrower grants, row-level security, a missing restaurant, a row for another restaurant and the worker's function: 42 of 42 passed on 2026-12-23. CI runs it on every push.

**Upgrading an existing database**, such as the configured `latelier_arora`, which today runs as the `postgres` superuser:
- Back it up and restore-test it first ([operations.md](operations.md)).
- Create the two roles, run `roles.sql` (it transfers ownership of existing objects, skipping extension members), and switch the API's `.env` to the application role.
- This was done to `latelier_arora` on 2026-12-23 (Phase 10A.2 in [phases.md](phases.md)), following [upgrade-0010.md](upgrade-0010.md) step 4, which was rehearsed on a restored copy in Phase 10A.
- Afterwards `.env` holds the application role, so administrative commands (`alembic upgrade`, `check_roles.py`, fingerprints) need the migration role or a superuser passed as `DB_USER` and `DB_PASSWORD` in the environment, which take precedence over `.env`.

### Backup role and connection rules (Phase 10A.6)

- **`latelier_backup`** (`deploy/postgres/backup_role.sql`) reads every row for `pg_dump`: SELECT and BYPASSRLS, and CREATEDB for restore tests copied from a pgvector template. It cannot write. Use it for scheduled backups instead of the superuser.
- **`deploy/postgres/pg_hba.latelier.conf`** lets each role connect only to its own database over loopback. Validate with `pg_hba_file_rules` before `pg_reload_conf()`.
- **On one Windows machine**, `deploy/windows/services.ps1` runs the API, the frontend and the daily backups as scheduled tasks on 127.0.0.1. See [operations.md](operations.md).

## HTTPS on one server (Phase 10A.4)

`deploy/Caddyfile` serves the built frontend and the API on one HTTPS origin. It was tested on this machine on 2026-12-23 with Caddy 2.11.9 (official release, SHA-512 checked), bound to 127.0.0.1 with Caddy's internal certificates and without installing them in the Windows trust store. It ran in front of a production-mode rehearsal API:
- **Headers:** every security header was present (HSTS, CSP, nosniff, no-referrer, Permissions-Policy, COOP), and the API's `Server` header was removed.
- **Routing:** plain HTTP redirected to HTTPS; a 6 MB body was refused with 413; unknown paths fell back to the app.
- **Client addresses:** a forged `X-Forwarded-For` was replaced, so the sign-in limit counted the real address and answered 429 after 20 attempts.
- **Browser:** headless Chrome signed in through the form with a Secure, HttpOnly, SameSite=Strict cookie, and opened the owner's pages with no console error or policy violation.

For a public pilot:
1. **A host name** whose DNS points at the server, set as `LATELIER_SITE`, with the same name in the API's `ALLOWED_HOSTS`.
2. **Ports 80 and 443** open to the server for Caddy only. Caddy obtains and renews a Let's Encrypt certificate itself, which needs port 80 or 443 reachable from the internet. On a private network use `tls internal` and install Caddy's root certificate on the staff devices.
3. **Nothing else reachable:**
   - the API on 127.0.0.1:8000;
   - PostgreSQL on 127.0.0.1:5432, with the rules in `deploy/postgres/pg_hba.latelier.conf`;
   - Ollama on 127.0.0.1:11434;
   - in Compose, only the `web` service publishes ports.
   Check from another machine that 5432, 8000 and 11434 do not answer.
4. **Caddy started as a service**, with its data folder (the certificates and keys) readable by the service account only.

None of this is done: no firewall port was opened and nothing was exposed.

## Steps for a single server without containers

1. Install PostgreSQL with pgvector, Python 3.11, Node 24 (build only), Ollama and Caddy.
2. Database: create the database and roles, run `roles.sql`, run migrations as the migration role, run `roles.sql` again, and seed the first owner with `python -m app.auth` (as the application role).
3. API: copy `deploy/production.env.example` to `.env`, fill it in, and run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header` under a service manager. Optionally run the worker: `python -m app.monitor_worker --poll-seconds 5`.
4. Frontend: in `frontend/`, run `npm ci; npm run build`. The output in `frontend/dist` is static.
5. Proxy: set `LATELIER_SITE` to the host name and run `caddy run --config deploy/Caddyfile` from the repository root. On a private network, use `tls internal` in the site block.
6. Check: `https://<host>/api/health/ready`, then `/diagnostics` signed in as an owner. **Configuration** must be ok.

## Containers (not run)

`deploy/Dockerfile.api`, `deploy/Dockerfile.web` and `deploy/compose.yaml` describe the same layout: database, one-off migration, API, optional worker, Ollama and Caddy. Only Caddy publishes ports.

- Copy `deploy/compose.env.example` to `deploy/.env`, which Git ignores.
- Run `docker compose -f deploy/compose.yaml --profile setup run --rm migrate`, then `up -d`.
- Create the roles in the database container with `roles.sql` before migrating.

These files have not been built. Review them before first use.

## Environment files

| File | For |
|---|---|
| `.env.example` | Local development (superuser or any role). |
| `deploy/production.env.example` | The API in production (application role). |
| `deploy/migrate.env.example` | Migrations only (migration role). |
| `deploy/compose.env.example` | The container layout. |

None of them holds a credential. Real `.env` files are ignored by Git.
