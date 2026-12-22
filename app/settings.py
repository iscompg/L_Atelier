"""Deployment settings read from the environment, and the checks that a production start must pass.

APP_ENV             development (default) or production
ALLOW_REGISTRATION  false (default) or true. When true, anyone who can reach the API can create an account; it still has no restaurant until
                    an owner or administrator gives it access, or an administrator approves its restaurant request.
"""
import os

TRUE = {"1", "true", "yes", "on"}


def environment():
    return os.getenv("APP_ENV", "development").strip().lower()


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
    return found


def check_start(engine):
    """In production, refuse to start with an unsafe setting. Elsewhere the problems only appear in /diagnostics."""
    if environment() != "production":
        return
    with engine.connect() as conn:
        found = problems(conn)
    if found:
        raise RuntimeError("Unsafe production settings: " + " ".join(found))
