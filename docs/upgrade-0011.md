# Proposed live upgrade to migration 0011 (row-level security and narrower grants)

**Status, 2026-12-23: applied to `latelier_arora` in Phase 10A.5 (steps 1 to 5; the separate approvals in step 6 are not done).** See Phase 10A.5 in [phases.md](phases.md). Before that the database was at 0010. Every step below was rehearsed in Phase 10A.4 on `latelier_rehearsal_10a4`, a copy of the live database restored from a backup taken that day ([phases.md](phases.md), Phase 10A.4). Each live step needs its own approval.

The migration changes no row. It turns on row-level security for the 29 restaurant-owned tables and adds two functions; `roles.sql` then removes the application role's direct access to the `tenant_` tables and its unused write and delete rights ([security.md](security.md)). **The code and the migration go together.** With 0011, the old monitoring worker would find no due restaurant, and recovering an AI Manager run would fail, so start only the new code on a 0011 database. With 0010, the new code reports itself not ready, because it needs 0011.

Commands are for PowerShell in `D:\Projects\L_Atelier`, with the branch's reviewed commit checked out. The superuser connection comes from `C:\Users\HP\latelier-live\env.superuser.before_roles`, and the role passwords from `C:\Users\HP\latelier-live\database_roles.txt`. Set them for one command at a time, as in `upgrade-0010.md`, and never print them.

## 1. Stop and back up

1. Stop the live API, the frontend server and the worker if it runs. Confirm that nothing else is connected:
   `SELECT count(*) FROM pg_stat_activity WHERE datname='latelier_arora' AND pid<>pg_backend_pid()` should return 0.
2. As `postgres`, take a backup with a restore test. `--keep-days 0` leaves every existing backup alone:
   `python scripts\backup.py --database latelier_arora --dir D:\Backups\latelier-live --keep-days 0 --restore-test`
   It must print `"ok": true` and `"tables_identical": 41`.
3. As `postgres`: `python scripts\upgrade_check.py fingerprint --database latelier_arora --out D:\Backups\latelier-live\before_0011_<stamp>.json`.

## 2. Migrate (as the migration role)

```powershell
$env:DB_USER = "latelier_migrator"; $env:DB_PASSWORD = ((Select-String -Path C:\Users\HP\latelier-live\database_roles.txt -Pattern '^latelier_migrator ').Line -split ' ')[1]
python -m alembic current        # 0010
python -m alembic upgrade head
python -m app.knowledge_index
python -m alembic current        # 0011 (head)
Remove-Item Env:DB_USER, Env:DB_PASSWORD
```

## 3. Narrow the grants (as postgres)

`psql -U postgres -h localhost -d latelier_arora -v db=latelier_arora -v schema=public -v migrator=latelier_migrator -v app=latelier_app -f deploy/postgres/roles.sql`

It must end without error. The notices "schema public already exists" and "extension vector already exists" are expected.

## 4. Verify before starting anything

1. As `postgres`, take a fingerprint `after_0011_<stamp>.json` and run `python scripts\upgrade_check.py compare before… after…`. It must report **40 tables unchanged, none new**; only `alembic_version` changes.
2. As `latelier_app`, run these non-destructive checks, each in a transaction that is rolled back:
   - These are all refused: reading `tenant_orders` directly, updating `indian_dishes`, deleting from `users` or `restaurants`, CREATE TABLE, `ALTER TABLE … DISABLE ROW LEVEL SECURITY`, SET ROLE to the migrator, and reading `pg_authid`.
   - With no restaurant selected, `orders`, `monitor_config` and `agent_memory` show 0 rows.
   - With `arora.restaurant_id` set to 1, `orders` shows restaurant 1's 7 orders. With 2 or 3, it shows none.
   - `SELECT latelier_claim_due_monitor()` runs.
3. As `latelier_app`, `python -c "from app.db import database_engine; from app import settings; settings.check_start(database_engine())"` with `APP_ENV=production` must pass.

## 5. Configure and start

1. Add to `.env`: `LATELIER_INSTANCE=live`, `ALLOWED_HOSTS=127.0.0.1,localhost` (add the public host name once there is one), and `RATE_LIMITS=` (the defaults).
2. Start the API with the non-secret settings **also in the process environment**, then build and serve the frontend as before:
   `$env:APP_ENV='production'; $env:ALLOW_REGISTRATION='false'; $env:LATELIER_INSTANCE='live'; $env:ALLOWED_HOSTS='127.0.0.1,localhost'; python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header`
   In `dfa7567`, `.env` is read only when the database connection opens, which is after the app has decided whether to hide the API documentation and check the host. With the settings only in `.env`, `/docs` and `/openapi.json` are served and any Host header is accepted. Everything else is as configured: the production start check, the database role, `/health` and the request limits. Phase 10A.5 found this; a code fix is proposed and not yet made.
3. Check the following:
   - `/health` reports `"mode": "live", "environment": "production"`.
   - `/health/ready` is `ready`.
   - The administrator and each owner sign in.
   - `/diagnostics` shows Configuration ok.

## 6. Separate approvals, after the upgrade

- **Connection limits.** Add the rules in `deploy/postgres/pg_hba.latelier.conf` to the server's `pg_hba.conf` above the general rules, then run `SELECT pg_reload_conf()` and check that `pg_hba_file_rules` reports no errors. Then confirm:
  - `latelier_app` and `latelier_migrator` can connect to `latelier_arora` and are refused by every other database;
  - `postgres` and the demonstration instance are unaffected.
- **Scheduled backups.** See "Scheduled backups" in [operations.md](operations.md).
- **The demonstration instance's own roles.** Rehearsed on `latelier_demo_rehearsal_10a4`:
  1. Create `latelier_demo_migrator` and `latelier_demo_app`.
  2. Run `roles.sql` for `latelier_demo`.
  3. Migrate as the migration role.
  4. Run `roles.sql` again.
  5. Point the demonstration API's environment at `latelier_demo_app`.

## 7. If something goes wrong

- **Before starting the application:**
  1. As the migration role, run `python -m alembic downgrade 0010`. It removes the policies and functions and keeps every row; this was rehearsed, and every earlier table was identical afterwards.
  2. Run `roles.sql` from `c096f24`, which grants the application role its earlier rights again.
  3. Start the `c096f24` code.
- **If the data is in doubt:** restore the step 1 backup into a new database ([upgrade-0010.md](upgrade-0010.md), section 7) and check it against `before_0011_<stamp>.json`.
