"""Honest headline figures for the first screen (ADR-023 #20).

The PO asked for real numbers, and the word "real" is doing the work: a figure that silently means something
else is worse than no figure. This project already shipped one of those — the admin panel's "active 24h"
counted NEW users for months because nothing wrote `last_active`, and it looked plausible precisely because
it was wrong.

So each number here is defined by what it actually counts:

* **titles** — PUBLISHED catalogue rows. Unpublished drafts are not something a viewer can watch, so counting
  them would inflate the one figure that is Tezkino's genuine advantage (competitors carry tens to hundreds;
  @Kinolashamz's whole catalogue is 17 pages).
* **viewers** — registered users, i.e. everyone who ever pressed /start. Not "active", not "online".

Cached, because `/start` is the hottest path in the funnel and these are COUNT(*) over the two largest
tables. Five minutes of staleness is invisible on a figure in the thousands, and it turns per-visitor scans
into one scan per window.

Degrades to None rather than to zero: "9277 films" builds trust, "0 films" destroys it, and a probe failure
must never be able to print the second one.
"""

from __future__ import annotations

import logging
import time
from typing import NamedTuple, Optional

from sqlalchemy import func, select

from ..core_store import core_async_session
from ..database import async_session
from ..models import User

logger = logging.getLogger("tezkino.tgbot.stats")

_TTL_SECONDS = 300.0


class Headline(NamedTuple):
    titles: Optional[int]
    viewers: Optional[int]


_cache: dict[str, object] = {"at": 0.0, "value": Headline(None, None)}


async def _count_published_titles() -> Optional[int]:
    try:
        from core.db.models.media import MediaContent

        async with core_async_session() as core_db:
            stmt = select(func.count(MediaContent.id)).where(MediaContent.is_published.is_(True))
            return int((await core_db.execute(stmt)).scalar_one())
    except Exception:  # noqa: BLE001
        logger.debug("headline: title count unavailable", exc_info=True)
        return None


async def _count_viewers() -> Optional[int]:
    try:
        async with async_session() as db:
            return int((await db.execute(select(func.count(User.id)))).scalar_one())
    except Exception:  # noqa: BLE001
        logger.debug("headline: viewer count unavailable", exc_info=True)
        return None


async def headline(*, force: bool = False) -> Headline:
    """Cached (titles, viewers). Either may be None when its probe failed — render it as absent, never as 0."""
    now = time.monotonic()
    if not force and now - float(_cache["at"]) < _TTL_SECONDS:
        return _cache["value"]  # type: ignore[return-value]

    value = Headline(await _count_published_titles(), await _count_viewers())
    # Keep the previous good value for any probe that just failed: a transient DB blip should not blank a
    # number that was correct 30 seconds ago.
    previous: Headline = _cache["value"]  # type: ignore[assignment]
    merged = Headline(
        value.titles if value.titles is not None else previous.titles,
        value.viewers if value.viewers is not None else previous.viewers,
    )
    _cache["at"] = now
    _cache["value"] = merged
    return merged


def reset_cache() -> None:
    """Test seam — drop the cached figures so the next read hits the database."""
    _cache["at"] = 0.0
    _cache["value"] = Headline(None, None)
