# Upgrading the live database to migration 0010 (v0.12.2)

**Status: done.** Live is now at 0011 ([upgrade-0011.md](upgrade-0011.md)). The text below is the runbook as written before the upgrade.

**Status, 2026-12-23: steps 1 to 3 were carried out on `latelier_arora`, which is now at 0010 with every earlier row unchanged (Phase 10A.1 in [phases.md](phases.md)). Step 4 (roles) was carried out the same day (Phase 10A.2). Steps 5 and 6 (first administrator, local start) were carried out the same day (Phase 10A.3); the existing owners' browser checks in step 6 are pending.**

Before the upgrade, the configured database `latelier_arora` was at migration **0009** and ran as the `postgres` superuser. `v0.12.1` and later need **0010**,
which adds four tables (`platform_admins`, `invitations`, `restaurant_requests`, `platform_audit`) and changes no existing row. This
runbook was rehearsed on 2026-12-23 on a restored copy (`latelier_rehearsal_10a`); see [phases.md](phases.md), Phase 10A. **It has
not been run on the live database.** Run it only with the owner's approval, in a quiet period, from `D:\Projects\L_Atelier` on `v0.12.2`.

Commands are for Windows PowerShell on this machine. Never type a password on a command line; psql and pg_dump ask for it, or read it from `pgpass`.

```powershell
$pg = "C:\Program Files\PostgreSQL\19\bin"
$dir = "D:\Backups\latelier-live"        # outside the repository; Git also ignores *.dump
$stamp = Get-Date -Format yyyyMMdd_HHmm
```

## 1. Stop and back up

1. Stop everything that uses the database: the API (port 8000), any `--reload` API, the Streamlit dashboard and the monitor worker. Do not run the test suite or evaluations from this folder: they create throwaway schemas inside the configured database.
2. Back up the whole database and keep it where only you can read it:

   ```powershell
   New-Item -ItemType Directory -Force $dir | Out-Null
   icacls $dir /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F"
   & "$pg\pg_dump.exe" -U postgres -h localhost -d latelier_arora --format=custom --file "$dir\latelier_arora_$stamp.dump"
   & "$pg\pg_dumpall.exe" -U postgres -h localhost --globals-only --no-role-passwords --file "$dir\globals_$stamp.sql"
   Get-FileHash "$dir\latelier_arora_$stamp.dump" -Algorithm SHA256 | Out-File "$dir\latelier_arora_$stamp.sha256"
   (& "$pg\pg_restore.exe" --list "$dir\latelier_arora_$stamp.dump" | Select-String "TABLE DATA public ").Count   # 37 at 0009
   python scripts/upgrade_check.py fingerprint --database latelier_arora --out "$dir\before_$stamp.json"
   ```

   The fingerprint holds row counts and checksums only. Copy the dump to a second device, encrypted.

## 2. Rehearse on the fresh backup (5 minutes)

```powershell
& "$pg\createdb.exe" -U postgres -h localhost -T template0 latelier_rehearsal
& "$pg\pg_restore.exe" --list "$dir\latelier_arora_$stamp.dump" | Where-Object { $_ -notmatch 'SCHEMA - public' -and $_ -notmatch 'COMMENT - SCHEMA public' } | Set-Content -Encoding ascii "$dir\restore.list"
& "$pg\pg_restore.exe" -U postgres -h localhost -d latelier_rehearsal --exit-on-error --single-transaction --use-list "$dir\restore.list" "$dir\latelier_arora_$stamp.dump"
$env:DB_NAME = "latelier_rehearsal"
python -m alembic upgrade head; python -m alembic current      # 0010 (head)
python scripts/upgrade_check.py fingerprint --database latelier_rehearsal --out "$dir\rehearsal_$stamp.json"
python scripts/upgrade_check.py compare "$dir\before_$stamp.json" "$dir\rehearsal_$stamp.json"
Remove-Item Env:DB_NAME
```

`compare` must print `unchanged: 36 tables; new: invitations, platform_admins, platform_audit, restaurant_requests` and exit 0. If it does not, stop here. If a database with the rehearsal name already exists, use a new name rather than dropping it.

## 3. Migrate the live database

```powershell
python -m alembic current          # must show 0009
python -m alembic upgrade head     # one transaction: on any error nothing is applied
python -m alembic current          # must show 0010 (head)
python scripts/upgrade_check.py fingerprint --database latelier_arora --out "$dir\after_$stamp.json"
python scripts/upgrade_check.py compare "$dir\before_$stamp.json" "$dir\after_$stamp.json"
```

The same `compare` result as in step 2 is required.

## 4. Database permissions (least-privileged roles)

Until this step the API keeps running as `postgres`, which `APP_ENV=production` refuses. It can be done in the same window, or later as its own change, after a new backup.

1. Create the two roles, typing each password when asked (store them in your password manager):

   ```powershell
   & "$pg\psql.exe" -U postgres -h localhost -d postgres -c "CREATE ROLE latelier_migrator LOGIN" -c "CREATE ROLE latelier_app LOGIN"
   & "$pg\psql.exe" -U postgres -h localhost -d postgres -c "\password latelier_migrator"
   & "$pg\psql.exe" -U postgres -h localhost -d postgres -c "\password latelier_app"
   ```

2. Hand the schema to the migration role, build the document index as that role, then run the script again so it also locks `alembic_version`:

   ```powershell
   & "$pg\psql.exe" -U postgres -h localhost -d latelier_arora -v db=latelier_arora -v schema=public -v migrator=latelier_migrator -v app=latelier_app -f deploy/postgres/roles.sql
   $env:DB_USER = "latelier_migrator"; $env:DB_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR((Read-Host "latelier_migrator password" -AsSecureString)))
   python -m alembic current; python -m app.knowledge_index
   Remove-Item Env:DB_USER, Env:DB_PASSWORD
   & "$pg\psql.exe" -U postgres -h localhost -d latelier_arora -v db=latelier_arora -v schema=public -v migrator=latelier_migrator -v app=latelier_app -f deploy/postgres/roles.sql
   ```

3. In `.env`, set `DB_USER=latelier_app` and its password, `APP_ENV=production` and `ALLOW_REGISTRATION=false`. From now on the test suite cannot run against this database; point a separate copy of the project at a test database instead.

In the rehearsal the application role could not create, alter, drop or truncate tables, change `alembic_version`, insert into `platform_admins`, create roles, switch to the migration role or read `pg_authid`. `PUBLIC` lost CONNECT, and the migration role owned every table.

## 5. The first platform administrator

From an interactive PowerShell window (the command refuses to run without a terminal), as the migration role:

```powershell
$env:DB_USER = "latelier_migrator"; $env:DB_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR((Read-Host "latelier_migrator password" -AsSecureString)))
python -m app.platform create-admin      # a new, dedicated username; leave the password empty to have one generated and shown once
Remove-Item Env:DB_USER, Env:DB_PASSWORD
```

The command never promotes an existing account and refuses a username that exists. The administrator has no restaurant membership and cannot read orders or stock. Existing owners and users are not changed.

## 6. Start and verify

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-server-header
```

- `GET /health/ready` answers `ready`, and `/diagnostics`, signed in as an owner, shows **Configuration: ok**.
- Each existing owner signs in and sees their restaurants, the same number of orders and stock rows as before, and an answer from Ask L'Atelier.
- The administrator signs in, sees the restaurant list and no operational page.
- Then start the frontend (`frontend/`, `npm run build` and serve `dist` through Caddy, or `npm run dev` for local use), the dashboard and the worker.
- Browser cookies are marked Secure in production mode: use `https://`, or `http://localhost` / `127.0.0.1` on this machine only.

## 7. If something goes wrong

- **The migration fails** (step 3): it ran in one transaction, so nothing was applied. `alembic current` still shows 0009, and `compare` against `before` must pass. Fix the cause, or keep running `v0.12.0` (the last release for 0009: `git checkout v0.12.0` in a separate folder).
- **The roles step fails** (step 4): `roles.sql` runs in one transaction too. Put `.env` back to `postgres` and start again.
- **Records look wrong after the upgrade**: stop everything and restore the verified backup into a **new** database. Never restore into `latelier_arora` itself.

  ```powershell
  & "$pg\createdb.exe" -U postgres -h localhost -T template0 latelier_arora_restored
  & "$pg\pg_restore.exe" -U postgres -h localhost -d latelier_arora_restored --exit-on-error --single-transaction --use-list "$dir\restore.list" "$dir\latelier_arora_$stamp.dump"
  python scripts/upgrade_check.py fingerprint --database latelier_arora_restored --out "$dir\restored_$stamp.json"
  python scripts/upgrade_check.py compare "$dir\before_$stamp.json" "$dir\restored_$stamp.json"   # unchanged: 36 tables; new: none
  ```

  Set `DB_NAME=latelier_arora_restored` and `DB_USER=postgres` in `.env`, and run `v0.12.0` from a separate folder until the cause is found. Keep the failed database for diagnosis, and enter orders taken after the backup again from paper.
- **Afterwards**: keep the backup for at least four weeks. Delete rehearsal databases (`DROP DATABASE latelier_rehearsal`) when all is well.
