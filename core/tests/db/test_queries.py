def test_query_modules_import() -> None:
    from core.db.queries import episode_queries, media_file_queries, media_queries
    from core.db.utils.query_utils import normalize_search_query

    assert callable(media_queries.search_media_content_by_title)
    assert callable(media_queries.get_media_content_by_numeric_id)
    assert callable(episode_queries.get_all_episodes_for_series)
    assert callable(media_file_queries.get_media_files_for_content)
    assert normalize_search_query("  Hello   World ") == "hello world"


def test_queries_audit_decoupled() -> None:
    """Audit helper'lari core query namespace'iga import qilinmaydi (import-level cut)."""
    from core.db.queries import media_queries
    from core.db.utils import query_utils

    for mod in (media_queries, query_utils):
        for forbidden in (
            "handle_query_exception",
            "add_audit_log_transactional",
            "add_audit_log_independent",
        ):
            assert not hasattr(mod, forbidden), f"{forbidden} imported into {mod.__name__}"
    # aiogram/fastapi purity is enforced authoritatively by tests/test_import_purity.py (subprocess).
