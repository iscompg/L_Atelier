"""Read-only fingerprints of a database, to prove that an upgrade kept every existing row (Phase 10A).

    python scripts/upgrade_check.py fingerprint --database latelier_arora --out D:\\Backups\\latelier\\before.json
    python scripts/upgrade_check.py compare before.json after.json

A fingerprint holds, for every table in the public schema, its row count and an MD5 of all its rows in a fixed order, plus the
migration revision and the number of restaurants, users and memberships. It holds no row contents, but keep it with the backup.
The connection is opened read-only, so taking a fingerprint can never change the database. `compare` fails when any table of
the first fingerprint is missing or different in the second; tables that exist only in the second are listed as new.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fingerprint(database):
    os.environ["DB_NAME"] = database  # takes precedence over .env
    from app.db import database_engine
    engine = database_engine(connect_args={"options": "-c default_transaction_read_only=on"})
    try:
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SHOW transaction_read_only").scalar() == "on"
            return snapshot(lambda statement: conn.exec_driver_sql(statement))
    finally:
        engine.dispose()


def snapshot(q):
    """The fingerprint of whatever q (a function that runs one statement and returns a result with .scalar(), .scalars()
    and .one()) can see. Take it as the tables' owner or a superuser: row-level security (migration 0011) hides rows
    from other roles."""
    names = q("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY 1").scalars().all()
    tables = {n: dict(zip(("rows", "md5"), q(f'SELECT count(*), md5(coalesce(string_agg(t::text, \'|\' ORDER BY t::text), \'\')) FROM public."{n}" t').one()))
              for n in names}
    revision = q("SELECT version_num FROM alembic_version").scalar() if "alembic_version" in names else None
    counts = {k: q(f"SELECT count(*) FROM public.{k}").scalar() for k in ("restaurants", "users", "restaurant_memberships") if k in names}
    return {"database": q("SELECT current_database()").scalar(), "taken_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "revision": revision, "counts": counts, "tables": tables}


def compare(before, after):
    """Problems (an empty list means every earlier table is unchanged) and the tables that are new."""
    problems = [f"{n}: missing" if n not in after["tables"] else f"{n}: {before['tables'][n]['rows']} rows before, {after['tables'][n]['rows']} after, contents differ"
                for n in before["tables"] if after["tables"].get(n) != before["tables"][n] and n != "alembic_version"]
    return problems, sorted(set(after["tables"]) - set(before["tables"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    take = sub.add_parser("fingerprint")
    take.add_argument("--database", required=True)
    take.add_argument("--out", required=True)
    check = sub.add_parser("compare")
    check.add_argument("before")
    check.add_argument("after")
    args = parser.parse_args(argv)
    if args.command == "fingerprint":
        result = fingerprint(args.database)
        Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(f"{result['database']}: revision {result['revision']}, {len(result['tables'])} tables, "
              f"{sum(t['rows'] for t in result['tables'].values())} rows, {result['counts']}")
        return 0
    before, after = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.before, args.after))
    problems, new = compare(before, after)
    print(f"{before['database']} (revision {before['revision']}) -> {after['database']} (revision {after['revision']})")
    print(f"unchanged: {len(before['tables']) - len(problems) - ('alembic_version' in before['tables'])} tables; new: {', '.join(new) or 'none'}")
    for p in problems:
        print("DIFFERENT", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
