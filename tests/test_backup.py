"""scripts/backup.py without a database: retention, checksums and the refusal to write inside the repository."""
from datetime import datetime, timezone

import pytest

from scripts import backup


def test_retention_keeps_recent_and_minimum(tmp_path):
    stamps = ["20261101_010000", "20261110_010000", "20261201_010000", "20261220_010000", "20261222_010000"]
    for stamp in stamps:
        (tmp_path / f"latelier_arora_{stamp}.dump").write_bytes(b"x")
        (tmp_path / f"latelier_arora_{stamp}.sha256").write_text("x")
    (tmp_path / "latelier_demo_20200101_010000.dump").write_bytes(b"other database")
    (tmp_path / "notes.txt").write_text("not an archive")
    now = datetime(2026, 12, 23, tzinfo=timezone.utc)
    assert backup.retention(tmp_path, "latelier_arora", 30, 2, now, dry_run=True) == [f"latelier_arora_{s}.dump" for s in stamps[:2]]
    assert len(list(tmp_path.iterdir())) == 12  # a dry run removes nothing
    assert backup.retention(tmp_path, "latelier_arora", 1, 4, now) == ["latelier_arora_20261101_010000.dump"]  # the newest 4 stay
    assert not (tmp_path / "latelier_arora_20261101_010000.sha256").exists()
    assert (tmp_path / "latelier_demo_20200101_010000.dump").exists() and (tmp_path / "notes.txt").exists()


def test_checksum_and_repository_refusal(tmp_path, capsys):
    (tmp_path / "a").write_bytes(b"abc")
    assert backup.sha256(tmp_path / "a") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    with pytest.raises(SystemExit):
        backup.main(["--database", "x", "--dir", str(backup.ROOT / "backups")])
    assert "outside the repository" in capsys.readouterr().err
