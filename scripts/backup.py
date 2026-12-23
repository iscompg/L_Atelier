"""Back up one database: a custom-format archive, its checksum, a restore test, retention, and a status report.

    python scripts/backup.py --database latelier_arora --dir D:\\Backups\\latelier-auto [--restore-test] [--keep-days 30] [--keep-min 7]

Each run:
1. checks free space, then opens a read-only snapshot of the database and runs pg_dump -Fc on exactly that snapshot;
2. writes NAME_YYYYMMDD_HHMMSS.dump and a .sha256 file next to it (sha256sum format), readable by this account only;
3. lists the archive with pg_restore to prove it can be read;
4. with --restore-test, restores it into a new database NAME_restore_YYYYMMDD_HHMMSS and compares every table's row count
   and checksum with the same snapshot (scripts/upgrade_check.py); the test database is removed afterwards unless --keep-restore;
5. applies retention: archives of this database older than --keep-days are removed, but the newest --keep-min always stay,
   and nothing else in the folder is touched (--dry-run-retention only lists them);
6. writes backup_status.json and appends one line to backup.log in the folder. Any failure exits with status 1, so a
   scheduler (Task Scheduler, cron, systemd) reports it; the status file says what failed.

The connection comes from the environment (DB_HOST, DB_PORT, DB_USER, DB_PASSWORD; .env is read without overriding what is
set). The password reaches pg_dump only through PGPASSWORD in its environment, never its command line. Use the backup role
(deploy/postgres/backup_role.sql: SELECT and BYPASSRLS), the tables' owner or a superuser: other roles see no restaurant rows
under row-level security. --restore-test also needs
permission to create databases; a role that is not a superuser also needs --template, naming a template database in which
a superuser has already created pgvector (deploy/postgres/backup_role.sql). PG_BIN may name the folder of pg_dump and pg_restore.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.upgrade_check import compare, snapshot  # noqa: E402
NAME = re.compile(r"^(?P<db>.+)_(?P<stamp>\d{8}_\d{6})\.dump$")


def tool(name):
    folder = os.getenv("PG_BIN")
    return str(Path(folder) / name) if folder else (shutil.which(name) or name)


def restrict(path):
    """Readable and writable by the account running the backup only."""
    if os.name == "nt":
        user = os.environ.get("USERNAME", "")
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F" if path.is_dir() else f"{user}:F"],
                       check=True, capture_output=True)
    else:
        path.chmod(0o700 if path.is_dir() else 0o600)


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def retention(folder, database, keep_days, keep_min, now, dry_run=False):
    """Archives of this database to remove: older than keep_days, never among the newest keep_min. Returns their names."""
    archives = sorted((m["stamp"], p) for p in folder.iterdir() if (m := NAME.match(p.name)) and m["db"] == database)
    cutoff = now - timedelta(days=keep_days)
    old = [p for stamp, p in archives[:max(0, len(archives) - keep_min)]
           if datetime.strptime(stamp, "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc) < cutoff]
    if not dry_run:
        for path in old:
            path.unlink()
            path.with_suffix(".sha256").unlink(missing_ok=True)
    return [p.name for p in old]


def connect(database, **extra):
    import psycopg
    return psycopg.connect(dbname=database, host=os.environ["DB_HOST"], port=os.environ["DB_PORT"], user=os.environ["DB_USER"],
                           password=os.environ["DB_PASSWORD"], connect_timeout=10, **extra)


def run(args):
    folder, now = Path(args.dir), datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%d_%H%M%S")
    archive = folder / f"{args.database}_{stamp}.dump"
    status = {"database": args.database, "started": now.isoformat(timespec="seconds"), "archive": archive.name}
    folder.mkdir(parents=True, exist_ok=True)
    restrict(folder)
    previous = max((p.stat().st_size for p in folder.glob(f"{args.database}_*.dump")), default=0)
    free = shutil.disk_usage(folder).free
    if free < max(args.min_free_mb * 2**20, 2 * previous):
        raise RuntimeError(f"Only {free // 2**20} MB free in {folder}.")
    env = dict(os.environ, PGPASSWORD=os.environ["DB_PASSWORD"], PGCONNECT_TIMEOUT="10")
    common = ["-h", os.environ["DB_HOST"], "-p", os.environ["DB_PORT"], "-U", os.environ["DB_USER"]]
    partial = archive.with_suffix(".partial")
    with connect(args.database, autocommit=True) as source:  # the transaction is opened by hand, so it can export its snapshot
        source.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snap = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
        expected = snapshot(lambda q: Result(source.execute(q)))
        only = ["-n", args.schema] if args.schema else []
        dumped = subprocess.run([tool("pg_dump"), *common, "-d", args.database, *only, "-Fc", "-Z", "6", f"--snapshot={snap}", "-f", str(partial)],
                                env=env, capture_output=True, text=True)
        source.execute("ROLLBACK")
    if dumped.returncode:
        partial.unlink(missing_ok=True)
        raise RuntimeError("pg_dump failed: " + dumped.stderr.strip()[-300:])
    partial.rename(archive)
    restrict(archive)
    checksum = sha256(archive)
    archive.with_suffix(".sha256").write_bytes(f"{checksum}  {archive.name}\n".encode("ascii"))  # LF, as sha256sum -c expects
    restrict(archive.with_suffix(".sha256"))
    listed = subprocess.run([tool("pg_restore"), "--list", str(archive)], capture_output=True, text=True)
    if listed.returncode:
        raise RuntimeError("pg_restore cannot read the archive: " + listed.stderr.strip()[-300:])
    status.update(bytes=archive.stat().st_size, sha256=checksum, revision=expected["revision"], tables=len(expected["tables"]),
                  table_data=sum(" TABLE DATA " in line for line in listed.stdout.splitlines()))
    if args.restore_test:
        status["restore_test"] = restore_test(args, archive, expected, common, env, stamp)
    if args.keep_days:
        status["retention_removed" if not args.dry_run_retention else "retention_would_remove"] = retention(
            folder, args.database, args.keep_days, args.keep_min, now, args.dry_run_retention)
    return status


class Result:
    """Adapts a psycopg cursor to the small interface scripts/upgrade_check.snapshot() uses."""
    def __init__(self, cursor):
        self.rows = cursor.fetchall()

    def scalar(self):
        return self.rows[0][0] if self.rows else None

    def scalars(self):
        return Result.Values([r[0] for r in self.rows])

    def one(self):
        assert len(self.rows) == 1
        return tuple(self.rows[0])

    class Values(list):
        def all(self):
            return list(self)


def restore_test(args, archive, expected, common, env, stamp):
    target = f"{args.database}_restore_{stamp}"
    from psycopg import sql
    with connect("postgres", autocommit=True) as admin:
        template = sql.SQL(" TEMPLATE {}").format(sql.Identifier(args.template)) if args.template else sql.SQL("")
        admin.execute(sql.SQL("CREATE DATABASE {}{}").format(sql.Identifier(target), template))
    try:
        listing = []
        if args.schema:  # a one-schema archive: the new database already has public, and pgvector must exist before the tables
            with connect(target, autocommit=True) as copy:
                copy.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            entries = subprocess.run([tool("pg_restore"), "--list", str(archive)], capture_output=True, text=True, check=True).stdout
            toc = archive.with_suffix(".restore-list")
            toc.write_text("".join(line + "\n" for line in entries.splitlines() if not re.search(r" SCHEMA - public ", line)), encoding="utf-8")
            listing = ["-L", str(toc)]
        restored = subprocess.run([tool("pg_restore"), *common, "-d", target, "--no-owner", "--no-privileges", "--exit-on-error", *listing, str(archive)],
                                  env=env, capture_output=True, text=True)
        if listing:
            Path(listing[1]).unlink()
        if restored.returncode:
            raise RuntimeError("Restore test failed: " + restored.stderr.strip()[-300:])
        with connect(target) as copy:
            actual = snapshot(lambda q: Result(copy.execute(q)))
        problems, new = compare(expected, actual)
        if problems or new:
            raise RuntimeError("Restore test differs: " + "; ".join(problems + [f"{n}: unexpected" for n in new])[:300])
        return {"database": target, "tables_identical": len(expected["tables"]), "kept": args.keep_restore}
    finally:
        if not args.keep_restore:
            drop_database(target)


def drop_database(target, attempts=6, wait=5):
    """Without FORCE: the server stops an autovacuum worker on the new copy by itself, while FORCE would need the right to signal
    it (pg_signal_autovacuum_worker), which the backup role does not have. Retried while another session is still leaving."""
    import psycopg
    from psycopg import sql
    for attempt in range(attempts):
        try:
            with connect("postgres", autocommit=True) as admin:
                admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(target)))
            return
        except psycopg.errors.ObjectInUse:
            if attempt == attempts - 1:
                raise
            time.sleep(wait)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--database", required=True)
    parser.add_argument("--dir", required=True, help="backup folder, outside the repository")
    parser.add_argument("--restore-test", action="store_true")
    parser.add_argument("--template", help="create the restore-test database from this template, which already holds pgvector "
                        "(needed by a backup role that is not a superuser, because pgvector is not a trusted extension)")
    parser.add_argument("--keep-restore", action="store_true", help="keep the restore-test database for inspection")
    parser.add_argument("--keep-days", type=int, default=30, help="0 turns retention off")
    parser.add_argument("--keep-min", type=int, default=7)
    parser.add_argument("--dry-run-retention", action="store_true")
    parser.add_argument("--min-free-mb", type=int, default=1024)
    parser.add_argument("--schema", help="dump only this schema, for example public (needed when backing up as the migration role, which cannot read other schemas)")
    args = parser.parse_args(argv)
    if Path(args.dir).resolve().is_relative_to(ROOT):
        parser.error("Keep backups outside the repository.")
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", interpolate=False)  # never overrides variables already set
    folder = Path(args.dir)
    try:
        status = {"ok": True, **run(args)}
    except Exception as exc:  # reported, never hidden: the scheduler sees exit status 1
        status = {"ok": False, "database": args.database, "error": f"{type(exc).__name__}: {exc}"[:500]}
    status["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if folder.is_dir():
        (folder / "backup_status.json").write_text(json.dumps(status, indent=1), encoding="utf-8")
        with open(folder / "backup.log", "a", encoding="utf-8") as log:
            log.write(json.dumps(status) + "\n")
    print(json.dumps(status, indent=1))
    return 0 if status["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
