import os
from pathlib import Path

from sqlalchemy import URL, create_engine

ROOT = Path(__file__).resolve().parents[1]


def database_engine(**options):
    from app.settings import load_environment
    load_environment()  # the same file and precedence as the settings (app/settings.py)
    url = URL.create(
        "postgresql+psycopg", username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"], host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]), database=os.environ["DB_NAME"],
    )
    # A restarted server must not leave dead connections in the pool, and an unreachable one must fail in seconds.
    connect = {"connect_timeout": 5, "application_name": "latelier", **options.pop("connect_args", {})}
    return create_engine(url, hide_parameters=True, connect_args=connect, **{"pool_pre_ping": True, "pool_timeout": 10, **options})
