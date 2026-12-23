# Running, protecting and restoring L'Atelier

For the person who runs the server. Commands are for PowerShell in the project folder.

## Health and diagnostics

| Check | Who | Answer |
|---|---|---|
| `GET /health` | Anyone | The API process is running |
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
| Separation of restaurants | The restaurant comes from the session, never from the request. Views in the database filter each read and write. New tables follow the same pattern and are tested |
| Removing people | Owners can remove a member, and the session stops working at once. **New** |
| Uploads | Size, rows, columns, cell length and unpacked size are limited; XML entities and formulas are refused; text is stored, never run. New imports use the same checks |
| Requests | Bodies above 4 MB or without a length are refused. SQL uses parameters; column names never come from a file. **New limit** |
| Error messages | No driver messages, hosts or stack traces are returned, also during an outage. **New for outages** |
| AI agents | Read-only transactions. Documents and notes cannot change permissions. Approval records a decision and does nothing else. Unchanged |

### To do before anyone outside a trusted network can reach it

1. **The database role is the `postgres` superuser.** The separation between restaurants relies on the application using the filtered views, and a superuser can also read every other database. Use a role that owns only this
   database. This was not tested with a restricted role.
2. **There is no encryption in transit.** Put the API and the dashboard behind a reverse proxy with HTTPS, and keep both bound to 127.0.0.1.
3. **Registration is closed by default** (Phase 9.4). Restaurants are registered by a platform administrator, and a restaurant request waits for approval. If `ALLOW_REGISTRATION=true` is set, anyone who can reach the API can create an account with no restaurant; restrict access at the proxy.
4. **The sign-in pause is kept in one process.** It is lost on restart, is not shared between several workers, and lets someone pause another person's username on purpose. Add a limit per
   address at the proxy.
5. There is no second factor, no password reset by e-mail, and no alert on unusual sign-ins.
6. Dependencies are pinned but not scanned for known vulnerabilities.

This is a review by the project's own development assistant, not an independent penetration test.
