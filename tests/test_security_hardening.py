"""Phase 10A.4: row-level security (migration 0011), request limits, /health and the host check.

The suite normally connects as the schema's owner, which row-level security does not filter. The `restricted` engine works
as a separate role with every row privilege on the schema, as latelier_app had before roles.sql narrowed them, so these
tests show what the database itself refuses. Requests one after another share one pooled connection; the worker, which needs a second connection for its snapshot, gets one extra.
"""
import json
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError

from app import limits, settings
from app.auth import Credentials, new_user
from app.db import database_engine
from app.llm.ollama import Ollama
from app.main import create_app
from app.monitor_worker import tick

RLS_TABLES = 29


def schema_of(engine):
    with engine.connect() as conn:
        return conn.exec_driver_sql("SELECT current_schema()").scalar_one()


@pytest.fixture
def restricted(db_engine):
    schema, role = schema_of(db_engine), "test_rls_" + secrets.token_hex(4)
    with db_engine.begin() as conn:
        conn.exec_driver_sql(f"CREATE ROLE {role} NOLOGIN")
        for grant in (f"GRANT USAGE ON SCHEMA {schema}, public TO {role}",
                      f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {schema} TO {role}",
                      f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {schema} TO {role}",
                      f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA {schema} TO {role}"):
            conn.exec_driver_sql(grant)
    engine = database_engine(connect_args={"options": f"-csearch_path={schema},public"}, pool_size=1, max_overflow=1)

    @event.listens_for(engine, "connect")
    def become(dbapi, _):
        with dbapi.cursor() as cursor:
            cursor.execute(f"SET ROLE {role}")
        dbapi.commit()
    try:
        yield engine
    finally:
        engine.dispose()
        with db_engine.begin() as conn:
            conn.exec_driver_sql(f"DROP OWNED BY {role}")
            conn.exec_driver_sql(f"DROP ROLE {role}")


@pytest.fixture
def second(db_engine):
    """Restaurant 2 with its own orders and stock, whose identifiers collide with restaurant 1's."""
    with db_engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO restaurants(name) VALUES ('Second')")
        conn.exec_driver_sql("""INSERT INTO tenant_inventory(id,ingredient,unit,quantity,reorder_level,restaurant_id)
            VALUES (1,'Private paneer','kg',5,1,2)""")
        conn.exec_driver_sql("INSERT INTO tenant_orders VALUES (3,'private','pending',2),(99,'private','pending',2)")
    return 2


def counts(conn, table="tenant_orders"):
    return dict(conn.exec_driver_sql(f"SELECT restaurant_id, count(*) FROM {table} GROUP BY 1").all())


def test_policies_cover_every_restaurant_table(db_engine):
    from app.knowledge_index import provision
    with db_engine.begin() as conn:
        provision(conn)  # creates kb_chunk, with its policy
    with db_engine.connect() as conn:
        rows = conn.exec_driver_sql("""SELECT c.relname, c.relrowsecurity, EXISTS(SELECT FROM pg_policy p WHERE p.polrelid=c.oid)
            FROM pg_class c JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='restaurant_id'
            WHERE c.relnamespace=current_schema()::regnamespace AND c.relkind='r'""").all()
    protected = {name for name, enabled, policy in rows if enabled and policy}
    # The accounts and platform tables are read before a restaurant is chosen, by sign-in and the platform pages.
    assert {name for name, *_ in rows} - protected == {"auth_sessions", "restaurant_memberships", "invitations",
                                                       "restaurant_requests", "platform_audit"}
    assert len(protected) == RLS_TABLES


def test_missing_context_shows_nothing_and_refuses_writes(restricted, db_engine, second):
    with db_engine.connect() as conn:
        assert counts(conn)[1] > 0 and counts(conn)[2] == 2
    with restricted.connect() as conn:
        for table in ("tenant_orders", "orders", "tenant_inventory", "monitor_config", "agent_memory", "kb_document"):
            assert conn.exec_driver_sql(f"SELECT count(*) FROM {table}").scalar_one() == 0, table
        assert conn.exec_driver_sql("UPDATE tenant_orders SET status='cancelled'").rowcount == 0
        assert conn.exec_driver_sql("DELETE FROM tenant_inventory").rowcount == 0
        conn.rollback()
        with pytest.raises(DBAPIError, match="row-level security"):
            conn.exec_driver_sql("INSERT INTO tenant_orders VALUES (500,'x','pending',2)")
        conn.rollback()
    with db_engine.connect() as conn:
        assert counts(conn)[2] == 2


def test_selected_restaurant_cannot_reach_another(restricted, db_engine, second):
    with db_engine.connect() as conn:
        mine = counts(conn)[1]
    with restricted.connect() as conn:
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','1',true)")
        assert counts(conn) == {1: mine}  # a direct base-table query, without any WHERE clause
        assert conn.exec_driver_sql("SELECT count(*) FROM tenant_inventory WHERE restaurant_id=2").scalar_one() == 0
        assert conn.exec_driver_sql("UPDATE tenant_orders SET status='cancelled' WHERE restaurant_id=2").rowcount == 0
        assert conn.exec_driver_sql("DELETE FROM tenant_orders WHERE restaurant_id=2").rowcount == 0
        for statement in ("INSERT INTO tenant_orders VALUES (501,'x','pending',2)",  # forged owner on insert
                          "UPDATE tenant_orders SET restaurant_id=2 WHERE id=(SELECT min(id) FROM tenant_orders)"):  # moving a row out
            savepoint = conn.begin_nested()
            with pytest.raises(DBAPIError):
                conn.exec_driver_sql(statement)
            savepoint.rollback()
        conn.rollback()
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','2 OR true',true)")
        with pytest.raises(DBAPIError):  # a malformed value fails the query instead of matching
            conn.exec_driver_sql("SELECT count(*) FROM tenant_orders").scalar_one()
        conn.rollback()
    with db_engine.connect() as conn:
        assert counts(conn)[2] == 2


def test_context_does_not_outlive_its_transaction(restricted):
    with restricted.begin() as conn:
        pid = conn.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','1',true)")
        assert conn.exec_driver_sql("SELECT count(*) FROM tenant_orders").scalar_one() > 0
    with restricted.begin() as conn:  # the same pooled connection, as the next request would get it
        assert conn.exec_driver_sql("SELECT pg_backend_pid()").scalar_one() == pid
        assert conn.exec_driver_sql("SELECT coalesce(current_setting('arora.restaurant_id',true),'')").scalar_one() == ""
        assert conn.exec_driver_sql("SELECT count(*) FROM tenant_orders").scalar_one() == 0


def test_api_requests_alternate_on_one_connection(restricted, db_engine, owner_credentials, second):
    other = {"username": "second_owner", "password": secrets.token_urlsafe(24)}
    with db_engine.begin() as conn:
        uid = new_user(conn, Credentials(**other))
        conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,2,'owner')", (uid,))
        expected = {rid: {r[0] for r in conn.exec_driver_sql("SELECT ingredient FROM tenant_inventory WHERE restaurant_id=%s", (rid,))} for rid in (1, 2)}
    with TestClient(create_app(restricted)) as first, TestClient(create_app(restricted)) as owner2:
        for client, creds in ((first, owner_credentials), (owner2, other)):
            client.headers["Authorization"] = "Bearer " + client.post("/auth/login", json=creds).json()["access_token"]
        stock = lambda client: {row["ingredient"] for row in client.get("/inventory").json()}
        for _ in range(3):
            assert stock(first) == expected[1] and stock(owner2) == expected[2] == {"Private paneer"}
        # Choosing a restaurant without a membership is refused, so the context is never set to it.
        assert owner2.post("/auth/restaurant", json={"restaurant_id": 1}).status_code == 403
        assert stock(owner2) == expected[2]
    with TestClient(create_app(restricted)) as anonymous:
        assert anonymous.get("/orders").status_code == 401


def test_worker_finds_due_restaurants_only_through_the_claim(restricted, db_engine, owner_client, monkeypatch):
    monkeypatch.setattr(Ollama, "chat", lambda self, messages, schema: json.dumps({"action": schema["properties"]["action"]["enum"][0]}))
    with owner_client() as client:
        client.put("/monitor/config", json={"enabled": True, "cooldown_seconds": 30, "staffing": {"Pastry": 2}}).raise_for_status()
    with db_engine.begin() as conn:
        conn.exec_driver_sql("UPDATE monitor_config SET next_run=now()-interval '1 second'")
    with restricted.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM monitor_config").scalar_one() == 0
    assert tick(restricted)  # claimed, scanned and rescheduled as the restricted role
    assert not tick(restricted)
    with db_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT next_run>now() FROM monitor_config WHERE restaurant_id=1").scalar_one()
        failed = conn.exec_driver_sql("SELECT detail FROM monitor_audit WHERE restaurant_id=1 AND event='scan_failed'").scalars().all()
        assert failed == []


def test_residual_risk_the_application_role_may_choose_any_restaurant(restricted, second):
    """Recorded in docs/security.md: the database cannot tell a forged context from a checked one."""
    with restricted.connect() as conn:
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id','2',true)")
        assert conn.exec_driver_sql("SELECT count(*) FROM tenant_orders").scalar_one() == 2


def test_request_limits(db_engine, owner_client, monkeypatch):
    monkeypatch.setenv("RATE_LIMITS", "login=2/60,ai=1/60")
    with TestClient(create_app(db_engine)) as client:
        wrong = {"username": "nobody", "password": "not-the-password"}
        assert [client.post("/auth/login", json=wrong).status_code for _ in range(2)] == [401, 401]
        refused = client.post("/auth/login", json=wrong, headers={"Authorization": "Bearer " + secrets.token_urlsafe(32)})
        assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 0 and refused.json()["detail"].startswith("Too many")
    with owner_client() as client:
        assert client.post("/ai/chat", json={}).status_code == 422  # counted, though invalid
        assert client.post("/ai/chat", json={}).status_code == 429
        assert client.get("/menu").is_success  # other requests are not limited


def test_limit_settings(db_engine, monkeypatch):
    assert limits.parse("off") == {} and limits.parse("") == limits.DEFAULTS
    assert limits.parse("ai=5/10")["ai"] == (5, 10) and limits.parse("ai=5/10")["login"] == limits.DEFAULTS["login"]
    for bad in ("ai=0/10", "chat=1/1", "ai=1"):
        with pytest.raises(ValueError):
            limits.parse(bad)
    assert limits.category("GET", "/ai/chat") is None and limits.category("GET", "/knowledge/search") == "ai"
    assert limits.category("POST", "/setup/imports/inventory/commit") == "upload"
    assert limits.category("POST", "/monitor/proposals/7/review") == "simulation"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    with db_engine.connect() as conn:
        monkeypatch.setenv("RATE_LIMITS", "off")
        assert any("Request limits are turned off" in p for p in settings.problems(conn))
        monkeypatch.setenv("RATE_LIMITS", "ai=x")
        assert any("RATE_LIMITS" in p for p in settings.problems(conn))


def test_health_names_the_instance_and_hosts_are_checked(db_engine, monkeypatch):
    with TestClient(create_app(db_engine)) as client:
        assert client.get("/health").json() == {"status": "ok", "mode": "development", "environment": "development"}
    monkeypatch.setenv("LATELIER_INSTANCE", "demo")
    with TestClient(create_app(db_engine)) as client:
        assert client.get("/health").json()["mode"] == "demo"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("LATELIER_INSTANCE")
    assert settings.instance() == "live"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ALLOWED_HOSTS", "latelier.example.com")
    with TestClient(create_app(db_engine)) as client:
        assert client.get("/health").status_code == 400
        assert client.get("/health", headers={"Host": "latelier.example.com"}).status_code == 200


def test_console_password_reset_ends_every_administrator_session(db_engine, owner_credentials):
    from app.platform import create_admin, reset_admin_password
    admin = {"username": "platform_admin", "password": secrets.token_urlsafe(18)}
    with db_engine.begin() as conn:
        create_admin(conn, Credentials(**admin))
    with TestClient(create_app(db_engine)) as client:
        tokens = [client.post("/auth/login", json=admin).json()["access_token"] for _ in range(2)]
        assert client.get("/platform/restaurants", headers={"Authorization": "Bearer " + tokens[0]}).is_success
        new = secrets.token_urlsafe(18)
        with db_engine.begin() as conn:
            assert reset_admin_password(conn, Credentials(username="PLATFORM_ADMIN", password=new)) == 2
            with pytest.raises(ValueError, match="No platform administrator"):  # owners and other accounts are not reset here
                reset_admin_password(conn, Credentials(username=owner_credentials["username"], password=new))
            with pytest.raises(ValueError, match="12 characters"):
                reset_admin_password(conn, Credentials(username="platform_admin", password="short"))
            logged = conn.exec_driver_sql("SELECT detail FROM platform_audit WHERE action='admin_password_reset'").scalars().all()
        assert logged == [{"via": "console", "sessions_ended": 2}]
        assert all(client.get("/platform/restaurants", headers={"Authorization": "Bearer " + t}).status_code == 401 for t in tokens)
        assert client.post("/auth/login", json=admin).status_code == 401
        assert client.post("/auth/login", json={**admin, "password": new}).is_success
