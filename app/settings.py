"""Deployment settings read from the environment, and the checks that a production start must pass.

APP_ENV             development (default) or production
ALLOW_REGISTRATION  false (default) or true. When true, anyone who can reach the API can create an account; it still has no restaurant until
                    an owner or administrator gives it access, or an administrator approves its restaurant request.
LATELIER_INSTANCE   live, demo, rehearsal or development, shown by /health. Default: live in production, development otherwise.
ALLOWED_HOSTS       comma-separated host names the API answers for (for example latelier.example.com,127.0.0.1). When set,
                    any other Host header gets 400. Unset: no check (development and the test suite).
RATE_LIMITS         request limits, see app/limits.py. "off" is refused in production.
LATELIER_ENV_FILE   the settings file to read; default .env in the repository root.

The file is read when this module is first imported, before app/main.py builds the app, chooses its middleware and decides
whether to publish the API documentation. Variables already set in the process always win over the file.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def env_file():
    return Path(os.getenv("LATELIER_ENV_FILE") or ROOT / ".env")


def load_environment():
    """Read the settings file without overriding variables set in the process. Safe to call more than once."""
    load_dotenv(env_file(), interpolate=False, override=False)


load_environment()

from app import limits  # noqa: E402

TRUE = {"1", "true", "yes", "on"}


def environment():
    return os.getenv("APP_ENV", "development").strip().lower()


INSTANCES = ("live", "demo", "rehearsal", "development")


def instance():
    return os.getenv("LATELIER_INSTANCE", "live" if environment() == "production" else "development").strip().lower()


def allowed_hosts():
    return [h.strip() for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h.strip()]


def registration_open():
    return os.getenv("ALLOW_REGISTRATION", "false").strip().lower() in TRUE


def problems(conn):
    """Settings that are unsafe once people outside a trusted network can reach the API. Reads only."""
    found = []
    if registration_open():
        found.append("Public registration is open. Set ALLOW_REGISTRATION=false.")
    role = conn.exec_driver_sql("""SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls,
        has_database_privilege(current_user,current_database(),'CREATE') OR has_schema_privilege(current_user,'public','CREATE')
        FROM pg_roles WHERE rolname=current_user""").one()
    if role[0]:
        found.append("The database role is a superuser or can create roles or databases. Use the application role in deploy/postgres/roles.sql.")
    elif role[1]:
        found.append("The database role can create objects. Use the application role in deploy/postgres/roles.sql; run migrations with the migration role.")
    if environment() not in ("development", "production"):
        found.append("APP_ENV must be development or production.")
    if instance() not in INSTANCES:
        found.append("LATELIER_INSTANCE must be live, demo, rehearsal or development.")
    try:
        limits.parse(os.getenv("RATE_LIMITS"))
    except ValueError as exc:
        found.append(str(exc) + ".")
    if environment() == "production" and os.getenv("RATE_LIMITS", "").strip().lower() == "off":
        found.append("Request limits are turned off. Remove RATE_LIMITS=off.")
    return found


def check_start(engine):
    """In production, refuse to start with an unsafe setting. Elsewhere the problems only appear in /diagnostics."""
    if environment() != "production":
        return
    with engine.connect() as conn:
        found = problems(conn)
    if found:
        raise RuntimeError("Unsafe production settings: " + " ".join(found))
