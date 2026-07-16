"""Baseline migratsiya struktura testi (Postgres'siz).

Bu yerda: migratsiya to'g'ri shakllanganini (9 jadval, dialect-aware enum, FTS indeks) va modul import
qilinib upgrade/downgrade callable ekanini tekshiramiz. To'liq `upgrade → downgrade → upgrade` round-trip
endi SQLite'da `test_migration_roundtrip.py` orqali (dialect-aware baseline; Postgres'da CI da).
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
    # dialect-aware enum'lar: PG'da native ENUM TYPE (create/drop), aks holda VARCHAR+CHECK (§4 + DB-flexible)
    assert "media_content_type_enum" in src and "movie_file_type_enum" in src
    assert "_enum_types(" in src  # dialect-aware helper
    assert 'dialect.name == "postgresql"' in src  # dialekt guard
    assert "mct.create(" in src and "mft.create(" in src  # PG'da TYPE create
    assert "mft.drop(" in src and "mct.drop(" in src  # PG'da TYPE drop (round-trip teskari)
    # FTS funksional GIN indeks — FAQAT Postgres (qo'lda + drop)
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
