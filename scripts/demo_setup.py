"""A separate demonstration database with two synthetic restaurants and one account per role. Never touches the configured database.

    python scripts/demo_setup.py [--database latelier_demo] [--credentials PATH]

What it does, every time (it is idempotent):
- refuses to run when APP_ENV=production, or when the target is the database named in .env (DB_NAME);
- creates the demonstration database on the same server if it does not exist, and migrates it to the latest version;
- restaurant 1 (seeded by the migrations with synthetic data) is named "Demo Bistro A (synthetic)"; "Demo Cafe B (synthetic)" is created with a
  small synthetic menu, stock, recipes, stations and team the first time;
- creates the demonstration accounts if missing, gives every one a new random password, ends their sessions and sets their access;
- writes usernames, roles, restaurants and passwords to a credentials file outside the repository, readable only by the current user.

Run the demonstration API against it with DB_NAME=<database> (see docs/demo.md). Nothing here is a real restaurant record.
"""
import argparse
import os
import secrets
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env", interpolate=False)

A, B = "Demo Bistro A (synthetic)", "Demo Cafe B (synthetic)"
# username, role, restaurant ("A", "B" or None), description
ACCOUNTS = [
    ("demo_admin", "platform_admin", None, "Platform Administrator"),
    ("demo_owner_a", "owner", "A", "Owner of Restaurant A"),
    ("demo_manager_a", "manager", "A", "Manager of Restaurant A"),
    ("demo_kitchen_a", "kitchen_staff", "A", "Kitchen staff of Restaurant A"),
    ("demo_waiter_a", "service_staff", "A", "Waiter (service staff) of Restaurant A"),
    ("demo_owner_b", "owner", "B", "Owner of Restaurant B"),
    ("demo_manager_b", "manager", "B", "Manager of Restaurant B"),
    ("demo_outsider", None, None, "Signed-in account with no restaurant"),
]
B_DATA = {
    "kitchen_stations": ("id,name,capacity", [(1, "Espresso bar", 2), (2, "Bakery oven", 1)]),
    "menu": ("id,name,price_paise,prep_minutes", [(1, "Cappuccino", 18000, 4), (2, "Butter croissant", 15000, 6), (3, "Banana bread", 16000, 5)]),
    "menu_stations": ("menu_id,station_id", [(1, 1), (2, 2), (3, 2)]),
    "inventory": ("id,ingredient,unit,quantity,reorder_level", [(1, "Coffee beans", "kg", 1.5, 2), (2, "Milk", "litre", 12, 5), (3, "Flour", "kg", 9, 4), (4, "Butter", "kg", 1, 1.5)]),
    "recipe_quantities": ("menu_id,ingredient_id,quantity", [(1, 1, 0.02), (1, 2, 0.15), (2, 3, 0.08), (2, 4, 0.04), (3, 3, 0.1), (3, 4, 0.03)]),
    "staff": ("id,name,role,available", [(1, "Barista (synthetic)", "chef", 1), (2, "Baker (synthetic)", "chef", 1), (3, "Server (synthetic)", "waiter", 1)]),
}


def guard(database):
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        raise SystemExit("Refused: APP_ENV=production. The demonstration setup is for local development only.")
    if database == os.environ["DB_NAME"]:
        raise SystemExit(f"Refused: {database} is the configured database in .env. Choose a separate demonstration database.")
    if not database.replace("_", "").isalnum():
        raise SystemExit("Use letters, digits and underscores for the database name.")


def ensure_database(database):
    from sqlalchemy import create_engine
    from app.db import database_engine
    configured = database_engine()
    maint = create_engine(configured.url.set(database="postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True)
    configured.dispose()
    with maint.connect() as conn:
        if not conn.exec_driver_sql("SELECT 1 FROM pg_database WHERE datname=%s", (database,)).first():
            conn.exec_driver_sql(f'CREATE DATABASE "{database}"')
            print("Created database", database)
    maint.dispose()


def credential_file(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"L'Atelier demonstration accounts, written {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Synthetic data only; not the live database.",
             "Passwords change every time scripts/demo_setup.py runs.", ""]
    lines += [f"{u:<16} {p:<26} {desc}" + (f" -> {r}" if r else "") for u, p, desc, r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name == "nt":  # only the current Windows user may read it
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{os.environ['USERNAME']}:F"], check=True, capture_output=True)
    else:
        path.chmod(0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--database", default="latelier_demo")
    parser.add_argument("--credentials", default=str(Path.home() / "latelier-demo" / "credentials.txt"))
    args = parser.parse_args()
    guard(args.database)
    if Path(args.credentials).resolve().is_relative_to(ROOT):
        raise SystemExit("Refused: keep the credentials file outside the repository.")
    ensure_database(args.database)
    os.environ["DB_NAME"] = args.database
    from alembic import command
    from alembic.config import Config
    from app import knowledge_index
    from app.auth import Credentials, hasher, new_user
    from app.db import database_engine
    from app.platform import create_admin

    engine = database_engine()
    assert engine.url.database == args.database
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        knowledge_index.provision(conn)
        conn.exec_driver_sql("UPDATE restaurants SET name=%s, location='Demo city', cuisine='Indian (synthetic)', operating_hours='11:00-23:00' WHERE id=1", (A,))
        b = conn.exec_driver_sql("SELECT id FROM restaurants WHERE name=%s", (B,)).scalar()
        if b is None:
            b = conn.exec_driver_sql("INSERT INTO restaurants(name,location,cuisine,operating_hours) VALUES (%s,'Demo city','Cafe (synthetic)','08:00-18:00') RETURNING id", (B,)).scalar_one()
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id', %s, true)", (str(b),))
        if not conn.exec_driver_sql("SELECT count(*) FROM menu").scalar_one():
            for table, (columns, rows) in B_DATA.items():
                marks = ",".join(["%s"] * len(columns.split(",")))
                for row in rows:
                    conn.exec_driver_sql(f"INSERT INTO {table}({columns}) VALUES ({marks})", row)
        restaurants = {"A": 1, "B": b}
        written = []
        for username, role, where, desc in ACCOUNTS:
            password = secrets.token_urlsafe(18)
            uid = conn.exec_driver_sql("SELECT id FROM users WHERE username=%s", (username,)).scalar()
            if uid is None:
                uid = create_admin(conn, Credentials(username=username, password=password)) if role == "platform_admin" else new_user(conn, Credentials(username=username, password=password))
            else:
                conn.exec_driver_sql("UPDATE users SET password_hash=%s WHERE id=%s", (hasher.hash(password), uid))
            conn.exec_driver_sql("DELETE FROM auth_sessions WHERE user_id=%s", (uid,))
            conn.exec_driver_sql("DELETE FROM restaurant_memberships WHERE user_id=%s", (uid,))
            if where:
                conn.exec_driver_sql("INSERT INTO restaurant_memberships VALUES (%s,%s,%s)", (uid, restaurants[where], role))
            written.append((username, password, desc, {"A": A, "B": B}.get(where)))
    credential_file(Path(args.credentials), written)
    print(f"Demonstration database {args.database} is ready: {A} (id 1) and {B} (id {b}), {len(written)} accounts.")
    print(f"Credentials: {args.credentials} (readable by the current user only).")


if __name__ == "__main__":
    main()
