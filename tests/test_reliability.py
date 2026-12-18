"""Phase 8D: sign-in protection, access changes, request limits, outages and diagnostics."""
import logging
import re
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import auth, diagnostics
from app.db import ROOT
from app.forecasting import TIMEZONE, local_today
from app.llm.ollama import Ollama, ProviderError
from app.main import create_app
from tests.test_onboarding import account


def test_password_guessing_is_slowed(db_engine, owner_credentials, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(auth, "monotonic", lambda: clock[0])
    monkeypatch.setattr(auth, "failures", type(auth.failures)())
    with TestClient(create_app(db_engine)) as client:
        def attempt(password, name=owner_credentials["username"]):
            return client.post("/auth/login", json={"username": name, "password": password}).status_code
        assert [attempt("wrong") for _ in range(9)] == [401] * 9
        assert attempt(owner_credentials["password"]) == 200  # success clears the count
        assert [attempt("wrong") for _ in range(10)] == [401] * 10
        assert attempt(owner_credentials["password"]) == 429 and attempt("wrong", owner_credentials["username"].upper()) == 429
        assert attempt("wrong", "someone_else") == 401  # others are not affected
        clock[0] += auth.WINDOW + 1
        assert attempt(owner_credentials["password"]) == 200


def test_password_change_ends_other_sessions(db_engine, owner_credentials, owner_client):
    with owner_client() as one, owner_client() as two:
        new = secrets.token_urlsafe(20)
        assert one.post("/auth/password", json={"current": "wrong", "new": new}).status_code == 403
        assert one.post("/auth/password", json={"current": owner_credentials["password"], "new": "short"}).status_code == 422
        assert one.post("/auth/password", json={"current": owner_credentials["password"], "new": new}).is_success
        assert one.get("/auth/me").is_success and two.get("/auth/me").status_code == 401
        assert one.post("/auth/login", json=owner_credentials).status_code == 401
        assert one.post("/auth/login", json=dict(owner_credentials, password=new)).is_success


def test_removed_member_loses_access_at_once_and_expired_sessions_go(db_engine, owner_credentials, owner_client):
    with owner_client() as owner, TestClient(create_app(db_engine)) as member:
        uid = account(member)
        owner.post("/auth/memberships", json={"user_id": uid, "role": "manager"}).raise_for_status()
        member.post("/auth/restaurant", json={"restaurant_id": 1}).raise_for_status()
        assert member.get("/orders").is_success and member.get("/auth/memberships").status_code == 403
        people = owner.get("/auth/memberships").json()
        assert {p["role"] for p in people} == {"owner", "manager"} and set(people[0]) == {"user_id", "username", "role"}
        assert member.delete(f"/auth/memberships/{uid}").status_code == 403
        mine = next(p["user_id"] for p in people if p["role"] == "owner")
        assert owner.delete(f"/auth/memberships/{mine}").status_code == 404  # an owner cannot be locked out
        assert owner.delete(f"/auth/memberships/{uid}").is_success and member.get("/orders").status_code == 403
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE auth_sessions SET expires_at=now()-interval '1 second' WHERE user_id=%s", (uid,))
        assert member.get("/auth/me").status_code == 401
        owner.post("/auth/login", json=owner_credentials).raise_for_status()
        with db_engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT count(*) FROM auth_sessions WHERE user_id=%s", (uid,)).scalar_one() == 0


def test_oversized_and_unmeasured_requests_are_refused(db_engine):
    with TestClient(create_app(db_engine)) as client:
        assert client.post("/auth/login", content=b"x" * 4_000_001).status_code == 413
        assert client.post("/auth/login", content=iter([b"{}"])).status_code == 413
        assert client.get("/health").headers["X-Content-Type-Options"] == "nosniff"


def test_database_outage_is_reported_without_details(caplog):
    engine = create_engine("postgresql+psycopg://private_user:private_pw@127.0.0.1:1/private_db", connect_args={"connect_timeout": 2})
    with TestClient(create_app(engine)) as client, caplog.at_level(logging.DEBUG):
        assert client.get("/health").status_code == 200  # alive, but not ready
        answers = [client.get("/health/ready"), client.get("/orders", headers={"Authorization": "Bearer " + "x" * 43}),
                   client.post("/auth/login", json={"username": "a", "password": "b"})]
        assert [a.status_code for a in answers] == [503] * 3
    assert "private" not in " ".join(a.text for a in answers) + " ".join(r.getMessage() for r in caplog.records if r.name == "root")


def test_connections_recover_after_the_server_drops_them(db_engine, monkeypatch):
    from app.db import database_engine
    engine = database_engine()
    assert engine.pool._pre_ping
    with engine.connect() as conn:
        pid = conn.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
    with db_engine.connect() as conn:
        conn.exec_driver_sql("SELECT pg_terminate_backend(%s)", (pid,))
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT 1").scalar_one() == 1
    engine.dispose()


@pytest.mark.parametrize("models,status", [(["qwen2.5:3b", "nomic-embed-text:latest"], "ok"), (["qwen2.5:3b"], "degraded"), (None, "unavailable")])
def test_diagnostics(db_engine, owner_client, monkeypatch, models, status):
    def tags(self, path, payload=None):
        if models is None:
            raise ProviderError(503, "http://secret-host refused")
        return {"models": [{"name": m} for m in models]}
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:3b")
    monkeypatch.setattr(Ollama, "request", tags)
    with owner_client() as client:
        def parts():
            return {c["name"]: c for c in client.get("/diagnostics").json()["components"]}
        found = parts()
        assert found["Language model"]["status"] == status and found["Database"]["status"] == "ok" and found["Monitoring worker"]["status"] == "off"
        assert "secret-host" not in str(found)
        client.put("/monitor/config", json=dict(enabled=True)).raise_for_status()
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE monitor_config SET next_run=now()-interval '10 minutes'")
        assert parts()["Monitoring worker"]["status"] == "unavailable"
        ready = client.get("/health/ready", headers={"Authorization": ""})
        assert ready.json() == {"status": "ready"}
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE alembic_version SET version_num='0008'")
        assert client.get("/health/ready").status_code == 503 and parts()["Database"]["status"] == "degraded"
        client.headers.pop("Authorization")
        assert client.get("/diagnostics").status_code == 401


def test_revision_matches_the_newest_migration():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from app.db import ROOT
    assert ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini"))).get_current_head() == diagnostics.REVISION


def test_upgrade_from_the_released_schema_keeps_every_row():
    """0008 is v0.10.0. Existing orders stay as they are and gain no invented times."""
    from uuid import uuid4
    from alembic import command
    from alembic.config import Config
    from app.db import ROOT, database_engine
    schema, admin = "test_arora_" + uuid4().hex, database_engine()
    engine = database_engine(connect_args={"options": f"-csearch_path={schema} -carora.restaurant_id=1"})
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        def rows(conn):
            names = conn.exec_driver_sql("SELECT tablename FROM pg_tables WHERE schemaname=%s AND tablename<>'alembic_version' ORDER BY 1", (schema,)).scalars().all()
            return {n: sorted(map(str, conn.exec_driver_sql(f"SELECT * FROM {n}").all())) for n in names}
        with engine.begin() as conn:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0008")
            before = rows(conn)
            command.upgrade(cfg, "0009")
            after = rows(conn)
        assert {k: after[k] for k in before} == before
        assert {k: v for k, v in after.items() if k not in before} == {"tenant_order_events": [], "tenant_inventory_movements": [], "tenant_order_log": []}
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


def test_each_request_is_logged_with_its_time_and_without_its_contents(db_engine, caplog):
    with caplog.at_level(logging.INFO, "uvicorn.error"), TestClient(create_app(db_engine)) as client:
        client.get("/orders/123?question=secret")
        client.post("/auth/login", json={"username": "somebody", "password": "a wrong password"})
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("request ")]
    assert re.fullmatch(r"request POST /auth/login 401 \d+ ms", lines[-1]) and len(lines) == 2
    assert not re.search("secret|somebody|123|wrong", " ".join(lines))


def test_pilot_metrics_query(db_engine, owner_client):
    """docs/pilot_metrics.sql must run on the current schema and count only what was recorded."""
    with owner_client() as client:
        order = client.post("/orders", json={"items": [{"menu_id": 3, "quantity": 1}]}).json()["order_id"]
        for status in ("preparing", "completed"):
            assert client.patch(f"/orders/{order}/status", json={"status": status}).status_code == 200
    sql = re.sub(r"^--.*$", "", (ROOT / "docs" / "pilot_metrics.sql").read_text(encoding="utf-8"), flags=re.M)
    today = local_today()
    for name, value in {"restaurant": 1, "since": today, "until": today, "tz": TIMEZONE}.items():
        sql = sql.replace(f":'{name}'", f"'{value}'")
    with db_engine.connect() as conn:
        raw = conn.connection.driver_connection
        for statement in filter(str.strip, sql.split(";")[1:3]):
            rows = raw.execute(statement).fetchall()
    found = {metric: (value, records) for metric, value, records in rows}
    assert found["preparation, mean minutes"][1] == 1 and found["wait before start, longest"][1] == 1
    assert found["recommendations approved, percent of reviewed"] == (None, 0)
