# Running, protecting and restoring L'Atelier

For the person who runs the server. Commands are for PowerShell in the project folder.

## Health and diagnostics

| Check | Who | Answer |
|---|---|---|
| `GET /health` | Anyone | The API process is running, with `mode` (`live`, `demo`, `rehearsal` or `development`, from `LATELIER_INSTANCE`) and `environment` (`production` or `development`) |
| `GET /health/ready` | Anyone | 200 `ready` when the database answers and has the migrations this version needs, otherwise 503 `not_ready` |
| `GET /diagnostics`, or Operations Center → System status | Owner, manager | Database, language model and monitoring worker, each with a status and a short explanation |

None of them shows hosts, users, settings or error texts. During a database outage the API answers 503 and recovers by itself when the database is back.

The API writes one line per request to its log: method, route pattern, status and milliseconds. Paths, questions and names are never written. Uvicorn's own access log does include paths;
add `--no-access-log` to leave it out.

## First installation

The `vector` extension must exist before the migrations run, and creating it needs a database administrator:

```powershell
psql -U postgres -d latelier -c "CREATE EXTENSION IF NOT EXISTS vector"
python -m pip install -r requirements.txt -c constraints.txt
python -m alembic upgrade head
python -m app.knowledge_index
```

`constraints.txt` holds the exact versions the tests were run with.

## Backup

`pg_dump` copies the database while it is in use. Run it every day, and before every upgrade:

```powershell
$file = "D:\Backups\latelier_$(Get-Date -Format yyyyMMdd_HHmm).dump"
pg_dump -U USER -d latelier --format=custom --schema=public --no-owner --no-privileges --file $file
```

- The file holds all restaurant data, password hashes and session hashes. Keep it outside the project folder, encrypted, with access for one or two people, and keep a copy on another device.
- Keep 7 daily and 4 weekly files, unless the owner agreed otherwise.
- `.env` and uploaded originals are not in it. Uploaded documents are stored as text in the database, so they are.
- Enter the password when asked, or use `pgpass`. Do not write it in the command.

## Scheduled backups (configured in Phase 10A.6)

`scripts/backup.py` does each step of a backup and reports failure. In every run it:
- dumps one snapshot in custom format, and writes a SHA-256 file next to the archive;
- limits the archive and the folder to the account running it;
- lists the archive to prove it can be read;
- with `--restore-test`, restores the archive into a new database `NAME_restore_STAMP`, compares every table with the same snapshot, and drops that database;
- applies retention: archives older than `--keep-days` (30) go, but the newest `--keep-min` (7) always stay, and nothing else in the folder is touched;
- writes `backup_status.json` and a line in `backup.log`, and exits with status 1 on any failure.

What runs on this machine since 2026-12-23:

| Task (Task Scheduler, folder `\LAtelier\`) | When | What |
|---|---|---|
| `LAtelier Backup Live` | daily 02:30 | `latelier_arora`, with a restore test |
| `LAtelier Backup Demo` | daily 02:45 | `latelier_demo`, with a restore test |

- **Destination:** `D:\Backups\latelier-auto`, readable only by the account `HP`. Retention there is 30 days, keeping at least 7 archives per database. The older folders (`D:\Backups\latelier`, `latelier-live`, `latelier-10a`, `latelier-rehearsal-*`, `latelier-demo`, `latelier-infra`) are never touched by it.
- **Credentials:** the dedicated role `latelier_backup`, not the superuser (`deploy/postgres/backup_role.sql`). It has `SELECT` on every table and `BYPASSRLS`, so a backup holds every restaurant's rows, plus `CREATEDB` for the restore test. It cannot change data or schema, and `pg_hba.conf` lets it reach only `postgres`, `latelier_arora`, `latelier_demo` and its own restore-test databases. Its connection settings are in `C:\Users\HP\latelier-live\backup.env`, readable only by `HP`.
- **Restore-test template:** pgvector is not a trusted extension, so a role that is not a superuser cannot create it. The restore test therefore copies `latelier_restore_template`, which a superuser prepared once with pgvector. Nobody connects to it.
- **Each command** (as `deploy/windows/services.ps1` registers it):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\Projects\L_Atelier\deploy\backup-task.ps1 -EnvFile C:\Users\HP\latelier-live\backup.env `
    -Database latelier_arora -Dir D:\Backups\latelier-auto -Schema public -RestoreTest -Template latelier_restore_template -KeepDays 30 -KeepMin 7
```

- **Checking:** Task Scheduler's last result is 0 on success and 1 on failure. `services.ps1 -Action status` shows it, and `backup_status.json` holds the last run's details. Verify an archive by comparing `Get-FileHash` (or `sha256sum -c`) with its `.sha256` file.
- **Run one now:** `Start-ScheduledTask -TaskPath '\LAtelier\' -TaskName 'LAtelier Backup Live'`.
- **Limits:** the tasks run only while `HP` is signed in. A missed run starts at the next sign-in (`StartWhenAvailable`). The archives are not encrypted, and there is no copy on another device: copy `D:\Backups\latelier-auto` elsewhere regularly.

## Services on Windows (Phase 10A.6)

`deploy/windows/services.ps1` registers scheduled tasks for the signed-in account `HP`. They start at sign-in, and again every 5 minutes, and run without any editor or terminal. A task that is already running ignores the repeat; Task Scheduler then records last result `0x800710E0`, which is expected. Each task runs `deploy/windows/run-service.ps1` through `conhost.exe --headless`, so it has no window that could be closed. The backup tasks run through `pythonw.exe` and `deploy/windows/run-hidden.pyw`, which also show no window and pass the exit code on. The supervisor:
- starts the server, and starts it again 10 seconds after it stops;
- never starts it twice: a named mutex refuses a second supervisor;
- adopts and watches a server of its own kind that is already on its port, for example one left running by a supervisor that stopped;
- waits when another program holds the port. Every server listens on 127.0.0.1 only; no firewall rule was added.

| Task | Folder and code | Address | Settings |
|---|---|---|---|
| `LAtelier API` | `D:\Projects\L_Atelier` | 127.0.0.1:8000 | `D:\Projects\L_Atelier\.env` (`latelier_app`, `LATELIER_INSTANCE=live`) |
| `LAtelier Web` | `D:\Projects\L_Atelier\frontend\dist` (`vite preview`) | 127.0.0.1:4173 | forwards `/api` to 8000 |
| `LAtelier Demo API` | `D:\Projects\L_Atelier_94`, Python from `D:\Projects\L_Atelier\.venv` | 127.0.0.1:8020 | `C:\Users\HP\latelier-live\demo.env` (`latelier_demo_app`, `LATELIER_INSTANCE=demo`) |
| `LAtelier Demo Web` | `D:\Projects\L_Atelier_94\frontend\dist` | 127.0.0.1:5174 | forwards `/api` to 8020 |

Both folders are detached checkouts of the same commit (see `git -C FOLDER log -1`). Logs are in `%LOCALAPPDATA%\LAtelier\logs`: `NAME.supervisor.log`, plus one `.out.log` and `.err.log` per start. They hold no secret.

```powershell
$s = "D:\Projects\L_Atelier\deploy\windows\services.ps1"
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action status                       # tasks, listeners, health, backup results
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action start                        # all four servers
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action stop                         # supervisors first, then the servers
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action restart -Only "LAtelier API"  # one server only
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action install                      # register again after changing the script
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action maintenance                  # disable every task, then stop: nothing restarts
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action resume                       # enable the tasks again and start
powershell -NoProfile -ExecutionPolicy Bypass -File $s -Action uninstall                    # remove the tasks; files are kept
```

- **Start order after a reboot:** PostgreSQL (a Windows service, automatic), then Ollama, then sign in as `HP`: the four tasks start. Check with `-Action status`.
- **Updating the code:** `-Action stop`, then `git -C D:\Projects\L_Atelier checkout --detach COMMIT` (and the same for `D:\Projects\L_Atelier_94`), then `npm run build` in a frontend whose code changed, then `-Action start`. If a migration is part of the update, follow its upgrade document first: never start old code against a newer schema.
- **The `LAtelier API` row in Task Manager is `conhost.exe`, then `powershell.exe`**, then the server's own processes. A virtual-environment `python.exe` is a small launcher that starts the real interpreter, so each API shows two `python.exe`.
- **Do not start a second server by hand** on 8000, 4173, 8020 or 5174 while the tasks run. The supervisor would wait, but the hand-started copy would run outside it.
- **Monitoring worker:** prepared, not enabled. `services.ps1 -WorkerEnvFile FILE -Action install` adds `LAtelier Monitor Worker` (`python -m app.monitor_worker --poll-seconds 5` from `D:\Projects\L_Atelier`). It was tested on the disposable database `latelier_rehearsal_10a5` only (Phase 10A.6 in [phases.md](phases.md)). Enabling it on the live database needs a separate approval: it would then scan every restaurant whose owner turned monitoring on.

## Database connection rules (Phase 10A.6)

`C:\Program Files\PostgreSQL\19\data\pg_hba.conf` has a block marked `BEGIN/END L'Atelier role restrictions` above the general rules. It lets each application role connect only to its own database, over 127.0.0.1 or ::1, with SCRAM:
- `latelier_app` and `latelier_migrator` to `latelier_arora`;
- `latelier_demo_app` and `latelier_demo_migrator` to `latelier_demo`;
- `latelier_backup` as above;
- the rehearsal roles each to their own rehearsal database.

Every other connection by these roles is rejected. `postgres` and other roles are unaffected. The committed template is `deploy/postgres/pg_hba.latelier.conf`.

- **Changing it:** edit the file (the account `HP` may write it), then, as a superuser, run `SELECT * FROM pg_hba_file_rules WHERE error IS NOT NULL;`. It must return no row; only then run `SELECT pg_reload_conf();`. A reload does not drop existing connections.
- **Rollback:** `Copy-Item D:\Backups\latelier-infra\pg_hba.conf.before_10a6_20261223_165636 'C:\Program Files\PostgreSQL\19\data\pg_hba.conf'`. Then check `pg_hba_file_rules` and reload as above. The backup's SHA-256 is `5A99C488…1E97`.
- **Listening addresses (applied 2026-12-23):** PostgreSQL listens on 127.0.0.1 and ::1 only. `listen_addresses = 'localhost'` is in `postgresql.auto.conf` and overrides the `'*'` in `postgresql.conf` line 62. `pg_hba.conf` also accepts loopback only. Clients on other machines cannot connect. To apply it again, from an **elevated** PowerShell and with approval:

  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File D:\Projects\L_Atelier\deploy\windows\postgres-localhost.ps1 -Action apply
  ```

  What the script does:
  1. Backs up `postgresql.conf`, `postgresql.auto.conf` and `pg_hba.conf` to `D:\Backups\latelier-infra`.
  2. Puts every L'Atelier task in maintenance: disabled and stopped, so no trigger or supervisor restarts a server while the database is down.
  3. Runs `ALTER SYSTEM SET listen_addresses = 'localhost'` and restarts `postgresql-x64-19`.
  4. Checks that it listens only on 127.0.0.1 and ::1. If not, it resets the setting and restarts again.
  5. Resumes the tasks and shows their status.

  Expect the API and frontends to be unavailable for about a minute. **Rollback:** the same command with `-Action rollback`, which runs `ALTER SYSTEM RESET listen_addresses`. If the service does not start at all, copy `postgresql.auto.conf.before_apply_20261223_225755` from `D:\Backups\latelier-infra` back into the data folder and run `Start-Service postgresql-x64-19` from an elevated PowerShell. A rehearsal on the temporary cluster listened only on 127.0.0.1 and ::1 and accepted connections on both.

## Recovery

- **A server stopped or hangs:** its supervisor starts it again after 10 seconds (tested: 20 to 36 seconds from a killed API to a healthy one). If the supervisor itself stopped, the 5-minute trigger starts a new one, which adopts the running server. If it keeps failing, read the newest `.err.log`, fix the cause, and run `-Action restart -Only "TASK"`.
- **The database is damaged or a change went wrong:** stop the services (`-Action stop`), restore the newest good archive as in "Restore" below, check it with `scripts/upgrade_check.py compare`, then start the services.
- **A credential is exposed:** change it as in "Database role passwords" below, update the file that holds it (`.env`, `demo.env`, `backup.env` or the vault), then restart the service that uses it.

## Restore

**Always restore into a new database.** Never restore into the one in use.

```powershell
createdb -U postgres -T template0 latelier_restored
psql -U postgres -d latelier_restored -c "CREATE EXTENSION vector"
pg_restore --list $file | Where-Object { $_ -notmatch 'SCHEMA - public' -and $_ -notmatch 'COMMENT - SCHEMA public' } | Set-Content -Encoding ascii restore.list
pg_restore -U postgres -d latelier_restored --no-owner --no-privileges --exit-on-error --single-transaction --use-list restore.list $file
```

The list step leaves out the `public` schema itself, which a new database already has.

1. Set `DB_NAME=latelier_restored` in a separate copy of the project, run `python -m alembic upgrade head`, and start the API on another port.
2. `GET /health/ready` must answer `ready`. Sign in, and compare the number of orders and today's stock with what you expect.
3. Stop the old API, the dashboard and the worker. Point `.env` to the restored database and start them again.
4. Keep the old database until the restored one has been used for a day. Orders entered after the backup are not in it: enter them from paper.

Practise this once a month. A backup that was never restored is not a backup.

**Tested on 2026-12-19** with PostgreSQL 19.0 on this project's own database, which was only read. The backup took under a second (115 KB). All 34 tables and 2,963 rows were identical in the
disposable copy, migration 0009 kept every row there, and the API reported `ready`. The copy was then deleted. A large database was not tested.

## Upgrading to migration 0010 (v0.12.1 and later)

See [upgrade-0010.md](upgrade-0010.md): backup, rehearsal, migration, database roles, first administrator and recovery.

## Upgrading to the Phase 8 schema

This version needs migration 0009. It adds three tables and changes no existing row, and it cannot be undone except by restoring a backup. Until it is applied, `/health/ready` answers `not_ready`.

Do not start the `v0.11.0` API or worker before step 5: starting an order, deliveries, waste and the data quality page need the new tables. Use the database name and user from `.env`.

1. Stop the API, the dashboard and the worker, also any started with `--reload`.
2. Back up as described above, and check that the file exists and is not empty.
3. Restore it into a disposable database, and try the upgrade there. `DB_NAME` set in the terminal takes precedence over `.env`:

   ```powershell
   $env:DB_NAME = "latelier_restored"
   python -m alembic upgrade head
   python -m alembic current        # must show 0009 (head)
   Remove-Item Env:DB_NAME          # back to the database in .env
   ```

4. Upgrade the real database:

   ```powershell
   python -m alembic current        # must show 0008
   python -m alembic upgrade head
   python -m alembic current        # must show 0009 (head)
   ```

5. Start the API and open `/health/ready`, which must answer `ready`. Then start the dashboard and the worker, and compare the number of orders and the stock with what they were.
6. If something is wrong, stop everything and restore the backup into a new database. To run `v0.10.0` again, check out that tag. Delete the disposable database when all is well.

## Security review, 2026-12-19

| Area | State |
|---|---|
| Authentication | Argon2 password hashes; random session tokens stored only as hashes, with expiry. Expired sessions are deleted at sign-in |
| Password guessing | After 10 failures in 5 minutes a username is paused. **New** |
| Passwords | Users can change their own, which ends their other sessions. **New** |
| Roles | Checked on the server for every request; agents check again while they run. Unchanged |
| Separation of restaurants | The restaurant comes from the session, never from the request. Views in the database filter each read and write. New tables follow the same pattern and are tested. Since Phase 10A.4 (migration 0011, live since 2026-12-23), row-level security also filters every restaurant table, and the application role cannot reach the base tables ([security.md](security.md)) |
| Removing people | Owners can remove a member, and the session stops working at once. **New** |
| Uploads | Size, rows, columns, cell length and unpacked size are limited; XML entities and formulas are refused; text is stored, never run. New imports use the same checks |
| Requests | Bodies above 4 MB or without a length are refused. SQL uses parameters; column names never come from a file. **New limit** |
| Error messages | No driver messages, hosts or stack traces are returned, also during an outage. **New for outages** |
| AI agents | Read-only transactions. Documents and notes cannot change permissions. Approval records a decision and does nothing else. Unchanged |

### Starting, stopping and credentials (Phase 10A.4 review)

- **Start order, stopping and services:** see "Services on Windows" above. Stopping the API lets it finish requests in progress. The worker stops after its current scan (it handles SIGINT and SIGTERM), and a stopped worker loses nothing: due scans wait in `monitor_config`.
- **Administrator password:** an administrator changes it in Settings, which ends their other sessions. If an administrator password is lost or exposed, run `python -m app.platform reset-admin-password` interactively as the migration role. It sets a new password, ends every session of that account and records the reset in the administration log; it refuses accounts that are not platform administrators.
- **Ending a stolen session:** signing out ends it, and so does a password change, for the user's other sessions. An owner removing a member ends that member's access at once.
- **Database role passwords:**
  1. Generate a new one and set it with `ALTER ROLE … PASSWORD` as a superuser (from `psql`, using `\password`, so it is not logged).
  2. Update `.env` or the vault file.
  3. Restart the API.
  4. Check that the old password is refused, as was done after the incident of 2026-12-23.

### To do before anyone outside a trusted network can reach it

1. ~~The database role is the `postgres` superuser.~~ Done: restricted roles on `latelier_arora` (10A.2), row-level security and narrower grants (10A.5), restricted roles on `latelier_demo` and the per-role connection rules (10A.6). One shared application credential remains: whoever holds the `latelier_app` password can still choose any restaurant context (docs/security.md).
2. **There is no encryption in transit on the live machine.** `deploy/Caddyfile` was tested over HTTPS on this machine in Phase 10A.4, with internal certificates on 127.0.0.1. A public host name, a certificate and an open firewall are still needed, each with its own approval.
3. **Registration is closed by default** (Phase 9.4). Restaurants are registered by a platform administrator, and a restaurant request waits for approval. If `ALLOW_REGISTRATION=true` is set, anyone who can reach the API can create an account with no restaurant; restrict access at the proxy.
4. **Limits are kept in one process.** Since Phase 10A.4 the API also limits sign-in per address, and AI, upload and simulation requests per session (`RATE_LIMITS`). They are lost on restart and not shared between several API processes, and the per-username pause still lets someone pause another person's username on purpose.
5. There is no second factor, no password reset by e-mail, and no alert on unusual sign-ins.
6. Dependencies are pinned and were scanned on 2026-12-23 (Phase 10A.6). Scan again before each release.

This is a review by the project's own development assistant, not an independent penetration test.
