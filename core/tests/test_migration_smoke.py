"""Baseline migratsiya struktura testi (Postgres'siz).

To'liq `upgrade → downgrade → upgrade` round-trip — Postgres-CI DoD (`definition-of-done.md`).
Bu yerda: migratsiya to'g'ri shakllanganini (9 jadval, enum CREATE/DROP TYPE, FTS indeks) va
modul import qilinib upgrade/downgrade callable ekanini tekshiramiz.
"""

import importlib.util
import pathlib

MIG = pathlib.Path("core/alembic/versions/0001_core_baseline.py")


def test_migration_source_wellformed():
    src = MIG.read_text(encoding="utf-8")
    for tbl in (
        "users",
        "mediacontent",
        "movies",
        "series",
        "cartoons",
        "media_files",
        "episodes",
        "favorites",
        "resume",
    ):
        assert f'create_table(\n        "{tbl}"' in src or f'create_table("{tbl}"' in src, f"missing create_table {tbl}"
    # enum TYPE create + drop (CONSTITUTION §4)
    assert "media_content_type_enum" in src and "movie_file_type_enum" in src
    assert "media_content_type.create(" in src and "media_content_type.drop(" in src
    assert "movie_file_type.create(" in src and "movie_file_type.drop(" in src
    # FTS funksional GIN indeks qo'lda + drop
    assert "ix_mediacontent_fts" in src
    assert "to_tsvector" in src
    assert 'postgresql_using="gin"' in src
    assert 'drop_index("ix_mediacontent_fts"' in src


def test_migration_module_callables():
    spec = importlib.util.spec_from_file_location("core_baseline_0001", MIG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(mod.upgrade) and callable(mod.downgrade)
    assert mod.revision == "0001_core_baseline"
    assert mod.down_revision is None
