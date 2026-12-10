"""Naive-UTC time helper.

Platform `DateTime` columns are naive (no `timezone=True`), and login-code expiries are compared against
"now" as naive datetimes. `datetime.utcnow()` is deprecated (Python 3.12) but its naive-UTC semantics are
exactly what this schema needs. `utcnow()` here preserves that behavior without the deprecation:
compute an aware UTC instant, then strip tzinfo. Mixing aware datetimes into these naive comparisons would
raise ``TypeError`` — so this stays naive on purpose.
"""

from datetime import UTC, datetime
from typing import overload


def utcnow() -> datetime:
    """Current UTC time as a naive datetime — drop-in replacement for the deprecated ``datetime.utcnow()``."""
    return datetime.now(UTC).replace(tzinfo=None)


@overload
def as_naive_utc(value: datetime) -> datetime: ...
@overload
def as_naive_utc(value: None) -> None: ...
def as_naive_utc(value: datetime | None) -> datetime | None:
    """Coerce an optional datetime to naive UTC so it is safe to store in / compare against the platform's
    naive ``DateTime`` columns.

    A tz-aware value assigned to a naive column silently drops tzinfo on SQLite (dev/test) but crashes the
    asyncpg ``INSERT`` on Postgres (prod) — the classic green-on-SQLite/broken-on-Postgres asymmetry. Callers
    that accept a caller-supplied datetime (e.g. a campaign ``expires_at``) should normalize at the boundary
    with this. A naive input is assumed to already be UTC and returned unchanged.
    """
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value
