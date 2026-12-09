"""The default core DB path follows the repository layout, not the module's depth.

The module moved two folders deeper with the src layout (core/src/core/services). Its default DB path must still
point at <repo>/platform/backend/data/core.db, and a shallow copy of the module must import without IndexError.
"""

import importlib.util
import sqlite3
from pathlib import Path

from core.services import toon_caption_meta

REPO = Path(__file__).resolve().parents[2]
SRC_MODULE = Path(toon_caption_meta.__file__)


def test_default_db_is_under_the_repository_platform_backend() -> None:
    assert toon_caption_meta.DEFAULT_CORE_DB == REPO / "platform/backend/data/core.db"


def test_shallow_copy_imports_without_index_error(tmp_path: Path) -> None:
    shallow = tmp_path / "app" / "core" / "services" / "toon_caption_meta.py"
    shallow.parent.mkdir(parents=True)
    shallow.write_bytes(SRC_MODULE.read_bytes())
    # The module's own imports (core.constants, core.services.toon_caption) resolve through the installed package.
    spec = importlib.util.spec_from_file_location("shallow_toon_caption_meta", shallow)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.DEFAULT_CORE_DB.name == "core.db"


def test_platform_codes_come_from_a_temporary_core_db(tmp_path: Path) -> None:
    db = tmp_path / "core.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE content_codes (content_id INTEGER, platform TEXT, code TEXT, is_custom INTEGER)"
    )
    con.execute("INSERT INTO content_codes VALUES (7, 'direct', 'ABC123', 0)")
    con.execute("INSERT INTO content_codes VALUES (7, 'instagram', 'IG777', 0)")
    con.execute("INSERT INTO content_codes VALUES (7, 'youtube', 'CUSTOM', 1)")
    con.commit()
    con.close()
    codes = toon_caption_meta.load_platform_codes(db, 7)
    assert codes == {"code": "ABC123", "code_ig": "IG777"}
    assert toon_caption_meta.load_platform_codes(tmp_path / "missing.db", 7) == {}


def test_caption_carries_platform_codes_from_a_temporary_core_db(tmp_path: Path) -> None:
    db = tmp_path / "core.db"
    con = sqlite3.connect(db)
    con.execute(
        "CREATE TABLE content_codes (content_id INTEGER, platform TEXT, code TEXT, is_custom INTEGER)"
    )
    con.execute("INSERT INTO content_codes VALUES (7, 'direct', 'ABC123', 0)")
    con.commit()
    con.close()
    film = {"id": 7, "numeric_id": 7, "title": "Test", "content_type": "movie", "custom_code": None}
    caption = toon_caption_meta.build_storage_caption(
        film, quality="720p", file_size=1000, duration_sec=60, core_db=db, msg_id=1
    )
    assert "ABC123" in caption
