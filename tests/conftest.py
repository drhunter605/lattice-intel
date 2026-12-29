"""Shared pytest fixtures. Every test gets an isolated SQLite database."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    import backend.db as db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "lattice-test.db")
    db.init_db()
    return db
