"""LIKE / ILIKE pattern escaping. Pure string helper: no framework, no app imports."""


def escape_like(value: str) -> str:
    """Escape special LIKE/ILIKE characters to prevent SQL injection."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
