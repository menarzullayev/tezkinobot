def test_mediacontent_read_validates():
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
