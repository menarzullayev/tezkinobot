def test_mediacontent_read_validates() -> None:
    from core.schemas.content import MediaContentRead

    data = {
        "id": 1,
        "content_type": "movie",
        "numeric_id": 12345,
        "title": "Kalaxari tuzog'i",
        "views_count": 0,
        "language": "uzbek",
        "is_published": True,
    }
    dto = MediaContentRead.model_validate(data)
    assert dto.title == "Kalaxari tuzog'i"
    assert dto.numeric_id == 12345
    assert dto.content_type == "movie"
    # poster_url defaults to None when the record has no poster
    assert dto.poster_url is None


def test_mediacontent_read_exposes_poster_url_never_telegram_file_id() -> None:
    """poster_url is public display metadata (like thumbnail_file_id) → serialized. The raw watch-source
    telegram_file_id stays OUT of every public read DTO (security)."""
    from core.schemas.content import MediaContentRead

    dto = MediaContentRead.model_validate(
        {
            "id": 1,
            "content_type": "movie",
            "numeric_id": 12345,
            "title": "Poster film",
            "views_count": 0,
            "language": "uzbek",
            "is_published": True,
            "poster_url": "https://asilmedia.org/uploads/mini/poster.webp",
            # even if a source object carries a telegram_file_id, the DTO must not surface it
            "telegram_file_id": "SECRET-STREAM-HANDLE",
        }
    )
    assert dto.poster_url == "https://asilmedia.org/uploads/mini/poster.webp"
    assert "poster_url" in dto.model_dump()
    assert not hasattr(dto, "telegram_file_id")
    assert "telegram_file_id" not in dto.model_dump()


def test_admin_dtos_accept_poster_url() -> None:
    from core.schemas.content import MediaContentCreate, MediaContentUpdate

    create = MediaContentCreate(
        content_type="movie",
        numeric_id=1,
        title="X",
        poster_url="https://asilmedia.org/uploads/mini/p.webp",
    )
    assert create.poster_url == "https://asilmedia.org/uploads/mini/p.webp"
    assert MediaContentCreate(content_type="movie", numeric_id=1, title="X").poster_url is None

    update = MediaContentUpdate(poster_url="https://asilmedia.org/uploads/mini/q.webp")
    assert update.poster_url == "https://asilmedia.org/uploads/mini/q.webp"
