# Local demonstration instance

A separate database and API for showing the roles, with two synthetic restaurants. It never uses the configured (live) database, and none of its records are real.

## Set up (idempotent)

```
python scripts/demo_setup.py [--database latelier_demo] [--credentials PATH]
```

- Refuses to run when `APP_ENV=production`, when the target is the database named in `.env` (`DB_NAME`), when the name is not letters, digits and underscores, or when the credentials file would be inside the repository.
- Creates the database on the same PostgreSQL server if missing, migrates it to the latest version and provisions the document index.
- Restaurant 1 (the migrations' synthetic demo restaurant) is renamed **Demo Bistro A (synthetic)**. **Demo Cafe B (synthetic)** is created the first time with a small invented menu, stock, recipes, stations and team.
- Every run gives each demonstration account a **new random password**, ends its sessions and resets its access, so the credentials file is always current.
- Writes usernames, roles, restaurants and passwords to the credentials file (default `~/latelier-demo/credentials.txt`), readable only by the current Windows user (`icacls /inheritance:r /grant:r <user>:F`). Passwords are in no other place: not in the source, the repository or the output.

| Account | Role | Restaurant |
|---|---|---|
| demo_admin | Platform administrator | none (console only) |
| demo_owner_a | Owner | Demo Bistro A |
| demo_manager_a | Manager | Demo Bistro A |
| demo_kitchen_a | Kitchen staff | Demo Bistro A |
| demo_waiter_a | Service staff | Demo Bistro A |
| demo_owner_b | Owner | Demo Cafe B |
| demo_manager_b | Manager | Demo Cafe B |
| demo_outsider | none | none |

`demo_admin` is an administrator only in the demonstration database.

## Run

From the repository root, in two terminals:

```
# API on its own port, against the demonstration database
set DB_NAME=latelier_demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020

# Frontend (development server) forwarding /api to it
cd frontend
set LATELIER_API=http://127.0.0.1:8020
npx vite --host 127.0.0.1 --port 5174 --strictPort
```

Open http://127.0.0.1:5174/ and sign in with an account from the credentials file. Both listen on 127.0.0.1 only. The live API (port 8000) and dashboard keep using the live database.

## Remove

Stop the two processes, delete the credentials file, and drop the database (`DROP DATABASE latelier_demo;` as the PostgreSQL superuser).
