"""A throwaway API for browser checks: its own test_arora_ schema, its own port, demo data only.

  python frontend/e2e/stack.py serve <info.json> [port]   create the schema, users and API, write names and passwords to info.json, serve
  python frontend/e2e/stack.py expire <info.json> <user>   end that user's sessions, as if eight hours had passed
  python frontend/e2e/stack.py drop <info.json>            drop the schema
  python frontend/e2e/stack.py fingerprint                 row counts and checksums of every table outside test schemas

The passwords are random, valid only in the throwaway schema, and written only to the info file the caller names.
"""
import hashlib
import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app.db import database_engine  # noqa: E402

ROLES = {"owner": "owner", "manager": "manager", "kitchen": "kitchen_staff", "service": "service_staff"}
# A second restaurant with its own owner and manager, an account with no restaurant, and a platform administrator with no membership.
EXTRA = {"owner_b": "owner", "manager_b": "manager", "outsider": None, "admin": None}


def engine_for(schema):
    return database_engine(connect_args={"options": f"-csearch_path={schema} -carora.restaurant_id=1"})


def serve(info_path, port):
    from alembic import command
    from alembic.config import Config
    import uvicorn
    from app import knowledge_index
    from app.auth import Credentials, bootstrap, new_user
    from app.main import create_app

    schema = "test_arora_e2e_" + secrets.token_hex(6)
    with database_engine().begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    engine = engine_for(schema)
    from app.platform import create_admin
    users = {name: {"username": f"e2e_{name}", "password": secrets.token_urlsafe(18)} for name in [*ROLES, *EXTRA]}
    with engine.begin() as conn:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        # Guard: everything must have landed in the throwaway schema, never in a live one.
        assert conn.exec_driver_sql("SELECT to_regclass(%s) IS NOT NULL", (f"{schema}.alembic_version",)).scalar(), "migrations did not run in the test schema"
        knowledge_index.provision(conn)
        bootstrap(conn, Credentials(**users["owner"]))
        for name, role in ROLES.items():
            if name != "owner":
                uid = new_user(conn, Credentials(**users[name]))
                conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,1,%s)", (uid, role))
        rid = conn.exec_driver_sql("""INSERT INTO restaurants(name,location,cuisine,operating_hours)
            VALUES ('E2E Cafe B (synthetic)','Elsewhere','Cafe','08:00-16:00') RETURNING id""").scalar_one()
        for name, role in EXTRA.items():
            if name == "admin":
                create_admin(conn, Credentials(**users[name]))
                continue
            uid = new_user(conn, Credentials(**users[name]))
            if role:
                conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,%s)", (uid, rid, role))
    Path(info_path).write_text(json.dumps({"schema": schema, "port": port, "users": users, "restaurant_b": rid}), encoding="utf-8")
    uvicorn.run(create_app(engine), host="127.0.0.1", port=port, log_level="warning")


def expire(info_path, user):
    info = json.loads(Path(info_path).read_text(encoding="utf-8"))
    with engine_for(info["schema"]).begin() as conn:
        n = conn.exec_driver_sql("""UPDATE auth_sessions SET expires_at=now()-interval '1 second'
            WHERE user_id=(SELECT id FROM users WHERE username=%s)""", (info["users"][user]["username"],)).rowcount
    print(n)


def drop(info_path):
    schema = json.loads(Path(info_path).read_text(encoding="utf-8"))["schema"]
    assert schema.startswith("test_arora_e2e_")
    with database_engine().begin() as conn:
        conn.exec_driver_sql(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    print("dropped", schema)


def fingerprint():
    out = {}
    with database_engine().connect() as conn:
        tables = conn.exec_driver_sql("""SELECT table_schema, table_name FROM information_schema.tables WHERE table_type='BASE TABLE'
            AND left(table_schema,5)<>'test_' AND table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1,2""").all()
        for schema, table in tables:
            rows = conn.exec_driver_sql(f'SELECT md5(string_agg(t::text, \'|\' ORDER BY t::text)), count(*) FROM "{schema}"."{table}" t').one()
            out[f"{schema}.{table}"] = [rows[1], rows[0]]
    print(json.dumps({"tables": len(out), "digest": hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest()}))


if __name__ == "__main__":
    command_name, *args = sys.argv[1:]
    if command_name == "serve":
        serve(args[0], int(args[1]) if len(args) > 1 else 8010)
    elif command_name == "expire":
        expire(*args)
    elif command_name == "drop":
        drop(*args)
    else:
        fingerprint()
