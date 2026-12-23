"""Check deploy/postgres/roles.sql in a throwaway database, then remove everything it made.

Run from the repository root with the superuser connection in .env:  python deploy/postgres/check_roles.py
It creates a database and two login roles with random names and passwords, applies roles.sql, migrates as the migration role,
uses the API as the application role, and checks that the application role cannot change the schema. No other database is touched.
The result is printed as JSON; passwords are generated in memory and never printed or written.
"""
import json
import os
import re
import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", interpolate=False)
ADMIN = dict(host=os.environ["DB_HOST"], port=int(os.environ["DB_PORT"]), user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"], connect_timeout=5)
tag = secrets.token_hex(4)
DB, MIGRATOR, APP = f"latelier_rolecheck_{tag}", f"latelier_check_migrator_{tag}", f"latelier_check_app_{tag}"
PASSWORDS = {MIGRATOR: secrets.token_urlsafe(24), APP: secrets.token_urlsafe(24)}
results: list[dict] = []


def record(name, ok, detail=""):
    results.append({"check": name, "ok": bool(ok), "detail": detail})


def psql_script(text, variables):
    """Apply roles.sql as psql would: drop meta-commands and substitute :"name" (identifier) and :'name' (literal)."""
    text = "\n".join(line for line in text.splitlines() if not line.startswith("\\"))
    text = re.sub(r':"(\w+)"', lambda m: '"' + variables[m[1]].replace('"', '""') + '"', text)
    return re.sub(r":'(\w+)'", lambda m: "'" + variables[m[1]].replace("'", "''") + "'", text)


def connect(user=None, database=DB, **extra):
    params = dict(ADMIN, dbname=database, **extra)
    if user:
        params.update(user=user, password=PASSWORDS[user])
    return psycopg.connect(**params, autocommit=True)


def engine_for(user):
    from sqlalchemy import URL, create_engine
    url = URL.create("postgresql+psycopg", username=user, password=PASSWORDS[user], host=ADMIN["host"], port=ADMIN["port"], database=DB)
    return create_engine(url, hide_parameters=True, connect_args={"options": "-carora.restaurant_id=1"})


def refused(conn, statement):
    try:
        conn.execute(statement)
    except psycopg.errors.InsufficientPrivilege:
        return True
    except psycopg.Error as exc:  # any other refusal is still a refusal, but say which
        return type(exc).__name__
    return False


def main():
    with connect(database="postgres") as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB)))
        for role in (MIGRATOR, APP):
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(PASSWORDS[role])))
    try:
        script = psql_script((ROOT / "deploy/postgres/roles.sql").read_text(encoding="utf-8"), {"db": DB, "schema": "public", "migrator": MIGRATOR, "app": APP})
        with connect() as conn:
            conn.execute(script)
        record("roles.sql applies to an empty database", True)

        from alembic import command
        from alembic.config import Config
        from app import knowledge_index
        migrator = engine_for(MIGRATOR)
        with migrator.begin() as conn:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            knowledge_index.provision(conn)
        migrator.dispose()
        record("migrations and the document index run as the migration role", True)
        with connect() as conn:  # second run: now also locks the migration history
            conn.execute(script)
        record("roles.sql runs again after migrating (idempotent)", True)

        with connect(MIGRATOR) as conn:
            owners = conn.execute("""SELECT count(*) FILTER (WHERE pg_get_userbyid(c.relowner) <> current_user), count(*) FROM pg_class c
                JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','v','S')
                AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.objid=c.oid AND d.deptype='e')""").fetchone()
            record("the migration role owns every application table, view and sequence", owners[0] == 0, f"{owners[1]} objects")

        os.environ.update(APP_ENV="production", ALLOW_REGISTRATION="false")
        from fastapi.testclient import TestClient
        from app import settings
        from app.auth import Credentials, bootstrap
        from app.main import create_app
        app_engine = engine_for(APP)
        with app_engine.connect() as conn:
            found = settings.problems(conn)
        record("production checks pass for the application role", not found, "; ".join(found))
        owner = {"username": "check_owner", "password": secrets.token_urlsafe(18)}
        with app_engine.begin() as conn:
            bootstrap(conn, Credentials(**owner))
        with TestClient(create_app(app_engine), base_url="https://testserver") as client:
            csrf = {"X-Latelier-CSRF": "1"}
            steps = [
                ("sign in", client.post("/auth/browser-login", json=owner, headers=csrf)),
                ("menu", client.get("/menu")),
                ("create order", client.post("/orders", json={"items": [{"menu_id": 1, "quantity": 1}]}, headers=csrf)),
            ]
            order = steps[-1][1].json().get("order_id")
            steps += [
                ("start order", client.patch(f"/orders/{order}/status", json={"status": "preparing"}, headers=csrf)),
                ("record delivery", client.post("/operations/movements", json={"ingredient_id": 1, "kind": "delivery", "quantity": "1"}, headers=csrf)),
                ("monitor settings", client.put("/monitor/config", json={"enabled": False}, headers=csrf)),
                ("memory draft", client.post("/memory", json={"audience": "personal", "kind": "preference", "topic": "orders", "choice": "first"}, headers=csrf)),
                ("restaurant request", client.post("/restaurants", json={"name": "Check", "location": "Test", "cuisine": "Test", "operating_hours": "9-5"}, headers=csrf)),
                ("data quality", client.get("/data/quality")),
                ("diagnostics", client.get("/diagnostics")),
                ("sign out", client.post("/auth/logout", headers=csrf)),
            ]
            for name, response in steps:
                record(f"API as application role: {name}", response.status_code in (200, 201, 202), str(response.status_code))
            config = next((c for c in steps[-2][1].json().get("components", []) if c["name"] == "Configuration"), {})
            record("diagnostics reports the production configuration as ok", config.get("status") == "ok", config.get("detail", ""))
        app_engine.dispose()

        with connect(APP) as conn:
            for name, statement in [
                ("create a table", "CREATE TABLE intruder(id int)"),
                ("drop a table", "DROP TABLE tenant_orders"),
                ("alter a table", "ALTER TABLE tenant_orders ADD COLUMN x int"),
                ("truncate", "TRUNCATE tenant_orders"),
                ("replace a tenant view", "CREATE OR REPLACE VIEW orders AS SELECT * FROM tenant_orders"),
                ("change the migration history", "UPDATE alembic_version SET version_num='0000'"),
                ("make itself a platform administrator", "INSERT INTO platform_admins(user_id,granted_via) SELECT id,'console' FROM users LIMIT 1"),
                ("remove a platform administrator", "DELETE FROM platform_admins"),
                ("rewrite the administration log", "UPDATE platform_audit SET action='x'"),
                ("erase the administration log", "DELETE FROM platform_audit"),
                ("create a function", "CREATE FUNCTION f() RETURNS int LANGUAGE sql AS 'SELECT 1'"),
                ("create a schema", "CREATE SCHEMA intruder"),
                ("become the migration role", f'SET ROLE "{MIGRATOR}"'),
                ("read password hashes of other roles", "SELECT rolpassword FROM pg_authid"),
                ("read a restaurant table directly, bypassing its view", "SELECT count(*) FROM tenant_orders"),
                ("change shared reference data", "UPDATE indian_dishes SET name=name"),
                ("delete an account", "DELETE FROM users"),
                ("delete a restaurant", "DELETE FROM restaurants"),
            ]:
                outcome = refused(conn, statement)
                record(f"application role cannot {name}", outcome is True, "" if outcome is True else str(outcome))
            with connect() as admin:
                mine = admin.execute("SELECT count(*) FROM tenant_orders WHERE restaurant_id=1").fetchone()[0]
                configs = admin.execute("SELECT count(*) FROM monitor_config").fetchone()[0]
                policies = admin.execute("""SELECT count(*) FROM pg_class c WHERE c.relnamespace='public'::regnamespace AND c.relrowsecurity
                    AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid=c.oid)""").fetchone()[0]
            record("row-level security protects the 29 restaurant tables", policies == 29, f"{policies} tables")
            seen = conn.execute("SELECT count(*) FROM orders").fetchone()[0]
            record("with no restaurant selected nothing is visible", seen == 0 and conn.execute("SELECT count(*) FROM monitor_config").fetchone()[0] == 0,
                   f"orders {seen}, monitor settings 0 of {configs}")
            conn.execute("SELECT set_config('arora.restaurant_id','1',false)")
            seen = conn.execute("SELECT count(*) FROM orders").fetchone()[0]
            direct = conn.execute("SELECT count(*), count(*) FILTER (WHERE restaurant_id<>1) FROM monitor_config").fetchone()
            conn.execute("SELECT set_config('arora.restaurant_id','2',false)")
            other = conn.execute("SELECT count(*) FROM orders").fetchone()[0]
            record("tenant views show only the selected restaurant", seen == mine and other == 0, f"restaurant 1: {seen}, restaurant 2: {other}")
            record("directly queried restaurant tables show only the selected restaurant", direct[1] == 0 and (direct[0] > 0 or configs == 0), str(direct[0]))
            outcome = refused(conn, "INSERT INTO monitor_config(restaurant_id,granted_by) SELECT 1, id FROM users LIMIT 1")
            record("a row for another restaurant is refused", outcome is not False, str(outcome))
            conn.execute("RESET arora.restaurant_id")
            try:
                conn.execute("SELECT latelier_claim_due_monitor()")
                record("the worker can find due restaurants through its function", True)
            except psycopg.Error as exc:
                record("the worker can find due restaurants through its function", False, type(exc).__name__)
    finally:
        with connect(database="postgres") as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DB)))
            for role in (APP, MIGRATOR):
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
            left = admin.execute("SELECT count(*) FROM pg_database WHERE datname=%s", (DB,)).fetchone()[0] + admin.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname IN (%s,%s)", (APP, MIGRATOR)).fetchone()[0]
        record("throwaway database and roles removed", left == 0)
    print(json.dumps({"passed": all(r["ok"] for r in results), "checks": results}, indent=1))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
