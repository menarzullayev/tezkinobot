def test_media_models_present() -> None:
    from core.db.models.media import Cartoon, Episode, MediaContent, MediaFile, Movie, Series

    assert MediaContent.__tablename__ == "mediacontent"
    assert Movie.__tablename__ == "movies"
    assert Series.__tablename__ == "series"
    assert Cartoon.__tablename__ == "cartoons"
    assert MediaFile.__tablename__ == "media_files"
    assert Episode.__tablename__ == "episodes"


def test_out_classes_absent() -> None:
    import core.db.models.media as m

    for forbidden in ("Rating", "SearchHistory", "Tag"):
        assert not hasattr(m, forbidden), f"OUT class {forbidden} leaked into core media"


def test_mediacontent_out_relationships_stripped() -> None:
    from core.db.models.media import MediaContent

    for forbidden in ("ratings", "search_history", "tags"):
        assert not hasattr(MediaContent, forbidden), f"OUT relationship {forbidden} not stripped"
    # IN relationships kept
    assert hasattr(MediaContent, "episodes")
    assert hasattr(MediaContent, "media_files")
