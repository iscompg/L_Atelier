from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from app.db import ROOT, database_engine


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
