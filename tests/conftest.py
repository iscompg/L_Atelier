from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from app.db import ROOT, database_engine


@pytest.fixture
def db_engine():
    schema = "test_arora_" + uuid4().hex
    admin = database_engine()
    engine = database_engine(connect_args={"options": f"-csearch_path={schema}"})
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
