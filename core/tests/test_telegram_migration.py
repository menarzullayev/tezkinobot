"""Tests for telegram migration helpers."""

import json
import sqlite3
import tempfile
from pathlib import Path

from core.services.telegram_migration.inventory import list_candidates
from core.services.telegram_migration.proxy_urls import is_dead_proxy_url, pick_proxy_variants
from core.services.telegram_migration.state import JobRecord, JobStatus, StateStore


def test_dead_proxy_url() -> None:
    assert is_dead_proxy_url("https://vikingfile.com/foo.mp4")
    assert not is_dead_proxy_url("https://fayllar1.ru/foo.mp4")


def test_pick_proxy_variants_skips_dead() -> None:
    raw = json.dumps(
        {"720p-2": "https://vikingfile.com/x.mp4", "480p-2": "https://fayllar1.ru/y.mp4"}
    )
    assert pick_proxy_variants(raw) == {"480p": "https://fayllar1.ru/y.mp4"}


def test_state_store_roundtrip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.jsonl"
        store = StateStore(path)
        rec = JobRecord(tezkino_id="as-1", status=JobStatus.DONE, title="T")
        store.save(rec)
        loaded = store.get("as-1")
        assert loaded is not None
        assert loaded.status == JobStatus.DONE
        assert store.summary()["done"] == 1


def test_inventory_filters_proxy() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "t.db"
        con = sqlite3.connect(db)
        con.execute(
            """
            CREATE TABLE public_titles (
                tezkino_id TEXT, title TEXT, source_type TEXT,
                stream_url TEXT, stream_variants TEXT, telegram_variants TEXT,
                is_active INTEGER
            )
            """
        )
        con.execute(
            "INSERT INTO public_titles VALUES (?,?,?,?,?,?,?)",
            (
                "as-1",
                "Film",
                "proxy",
                None,
                json.dumps({"720p-2": "https://fayllar1.ru/a.mp4"}),
                None,
                1,
            ),
        )
        con.execute(
            "INSERT INTO public_titles VALUES (?,?,?,?,?,?,?)",
            ("as-2", "Dead", "proxy", "https://vikingfile.com/x.mp4", None, None, 1),
        )
        con.commit()
        con.close()
        items = list_candidates(db)
        assert len(items) == 1
        assert items[0].tezkino_id == "as-1"


def test_cleanup_delete_file() -> None:
    from core.services.telegram_migration.cleanup import delete_file

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "480p.mp4"
        p.write_bytes(b"x" * 1024)
        delete_file(p)
        assert not p.exists()
        delete_file(p)  # idempotent


def test_inventory_without_telegram_variants_column() -> None:
    """Works on platform DB before alembic 0020."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "legacy.db"
        con = sqlite3.connect(db)
        con.execute(
            """
            CREATE TABLE public_titles (
                tezkino_id TEXT, title TEXT, source_type TEXT,
                stream_url TEXT, stream_variants TEXT, is_active INTEGER
            )
            """
        )
        con.execute(
            "INSERT INTO public_titles VALUES (?,?,?,?,?,?)",
            (
                "as-9",
                "Legacy",
                "proxy",
                None,
                json.dumps({"480p-2": "https://fayllar1.ru/z.mp4"}),
                1,
            ),
        )
        con.commit()
        con.close()
        items = list_candidates(db)
        assert len(items) == 1
        assert items[0].tezkino_id == "as-9"
