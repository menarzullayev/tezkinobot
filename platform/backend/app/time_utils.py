"""Naive-UTC time helper.

Platform `DateTime` columns are naive (no `timezone=True`), and login-code expiries are compared against
"now" as naive datetimes. `datetime.utcnow()` is deprecated (Python 3.12) but its naive-UTC semantics are
exactly what this schema needs. `utcnow()` here preserves that behavior without the deprecation:
compute an aware UTC instant, then strip tzinfo. Mixing aware datetimes into these naive comparisons would
raise ``TypeError`` — so this stays naive on purpose.
"""

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Current UTC time as a naive datetime — drop-in replacement for the deprecated ``datetime.utcnow()``."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
