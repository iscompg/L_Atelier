"""Phase 10A: the upgrade fingerprint comparison and the console command that creates administrators."""
import subprocess
import sys

from app.db import ROOT
from scripts.upgrade_check import compare


def fp(**tables):
    return {"database": "x", "revision": "0009", "tables": {n: {"rows": r, "md5": m} for n, (r, m) in tables.items()}}


def test_an_unchanged_upgrade_passes_and_lists_new_tables():
    before = fp(orders=(7, "a"), users=(2, "b"), alembic_version=(1, "v9"))
    after = fp(orders=(7, "a"), users=(2, "b"), alembic_version=(1, "v10"), platform_admins=(0, "c"))
    assert compare(before, after) == ([], ["platform_admins"])


def test_a_changed_or_missing_table_fails():
    before = fp(orders=(7, "a"), users=(2, "b"))
    problems, _ = compare(before, fp(orders=(6, "z")))
    assert problems == ["orders: 7 rows before, 6 after, contents differ", "users: missing"]
    assert compare(before, fp(orders=(7, "changed"), users=(2, "b")))[0]  # same count, other contents


def test_create_admin_needs_an_interactive_terminal():
    r = subprocess.run([sys.executable, "-m", "app.platform", "create-admin"], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "Run this from an interactive terminal." in r.stderr and "Traceback" not in r.stderr
