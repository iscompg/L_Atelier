from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from app.db import ROOT, database_engine


@pytest.fixture(autouse=True)
def open_registration(monkeypatch):
    """Most tests register throwaway accounts. Registration is off by default; tests of that default remove this setting."""
    monkeypatch.setenv("ALLOW_REGISTRATION", "true")
    # Tests sign in and call the assistant far faster than a person; tests of the limits set their own.
    monkeypatch.setenv("RATE_LIMITS", "off")


def make_restaurant(engine, client, name="Second"):
    """A restaurant owned by the client's account, created as a platform administrator would, with the client switched to it."""
    uid = client.get("/auth/me").json()["id"]
    with engine.begin() as conn:
        rid = conn.exec_driver_sql("INSERT INTO restaurants(name,location,cuisine,operating_hours) VALUES (%s,'Pune','Cafe','9-5') RETURNING id", (name,)).scalar_one()
        conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,'owner')", (uid, rid))
    client.post("/auth/restaurant", json={"restaurant_id": rid}).raise_for_status()
    return rid


@pytest.fixture
def add_restaurant():
    return make_restaurant


@pytest.fixture
def db_engine():
    schema = "test_arora_" + uuid4().hex
    admin = database_engine()
    engine = database_engine(connect_args={"options": f"-csearch_path={schema} -carora.restaurant_id=1"})
    with admin.begin() as conn:
        conn.exec_driver_sql(f"CREATE SCHEMA {schema}")
    try:
        with engine.begin() as conn:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as conn:
            conn.exec_driver_sql(f"DROP SCHEMA {schema} CASCADE")
        admin.dispose()


@pytest.fixture
def owner_credentials(db_engine):
    import secrets
    from app.auth import Credentials, bootstrap
    data = {"username":"test_owner", "password":secrets.token_urlsafe(32)}
    with db_engine.begin() as conn:
        bootstrap(conn, Credentials(**data))
    return data


@pytest.fixture
def owner_client(db_engine, owner_credentials):
    from contextlib import contextmanager
    from fastapi.testclient import TestClient
    from app.main import create_app

    @contextmanager
    def open_client(**kwargs):
        with TestClient(create_app(db_engine), **kwargs) as client:
            response = client.post("/auth/login", json=owner_credentials)
            response.raise_for_status()
            client.headers["Authorization"] = "Bearer " + response.json()["access_token"]
            yield client
    return open_client
