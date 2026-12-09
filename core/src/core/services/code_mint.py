"""Mint reel-funnel codes — the generator behind ADR-024.

The scheme the PO chose: pure-random numeric codes, VARIABLE length starting at 3 digits, growing one digit at
a time as the space fills, no leading zeros, one global namespace. This module is the only place that knows
those rules; everything else just asks for "a fresh code".

Why variable length is not merely cosmetic: with no leading zeros a length-L band holds 9·10^(L-1) codes, so
the catalogue starts on short 3-4 digit codes (easy to type off a reel) and only lengthens as it must. Growth
happens at ~80% fill — the point where reject-and-retry stays cheap (1/(1-0.8) = 5 draws worst case) while the
codes stay as short as possible.

Uniqueness is enforced by the table's global UNIQUE(code); a colliding draw simply loses the insert and we
draw again. So this never produces a duplicate — the only cost of a full band is retries, which the 80%
threshold bounds.
"""

from __future__ import annotations

import random

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.models.codes import CodePlatform, ContentCode

# Start here; grow without bound. 3 digits = 900 codes, enough for the first ~150 films-per-platform.
MIN_DIGITS = 3
# Move to the next length once a band is this full. Keeps the worst-case retry at 1/(1-0.8)=5 draws while
# holding codes to the shortest length that still has comfortable room.
GROW_AT = 0.80
# Per-draw retry ceiling inside one band — a guard against a pathological run, never hit under GROW_AT.
_MAX_DRAWS = 40


def _band_size(digits: int) -> int:
    """How many no-leading-zero codes a length has: 10^d − 10^(d−1) = 9·10^(d−1)."""
    return int(9 * 10 ** (digits - 1))


def _band_bounds(digits: int) -> tuple[int, int]:
    """Inclusive numeric range for a length with no leading zero (3 → 100..999)."""
    return 10 ** (digits - 1), 10**digits - 1


async def _band_fill(db: AsyncSession, digits: int) -> int:
    """How many AUTO codes of exactly this length already exist.

    Counts by string length so it is dialect-portable (no leading zeros means length == digit count). Custom
    codes are excluded: they are not drawn from the numeric bands, so they must not push a band toward growth.
    """
    stmt = select(func.count(ContentCode.id)).where(
        ContentCode.is_custom.is_(False),
        func.length(ContentCode.code) == digits,
    )
    return int((await db.execute(stmt)).scalar_one())


async def _current_digits(db: AsyncSession) -> int:
    """The shortest length still under the growth threshold — where new codes are minted.

    Walks up from MIN_DIGITS: a band that is ≥80% full is "closed" and we try the next. The loop is bounded by
    the catalogue size (each step needs 0.8·9·10^(d-1) codes to advance), so it terminates well before any
    absurd length.
    """
    digits = MIN_DIGITS
    while await _band_fill(db, digits) >= GROW_AT * _band_size(digits):
        digits += 1
    return digits


async def mint_auto_code(db: AsyncSession, content_id: int, platform: CodePlatform) -> ContentCode:
    """Return the film's AUTO code for a platform, minting one if it does not exist yet.

    Idempotent by (content_id, platform): calling it twice returns the SAME code, which makes the backfill
    re-runnable and a double-tap harmless. A fresh mint draws random numbers in the current length band and
    relies on the global UNIQUE(code) to reject collisions — on collision it simply draws again.

    The caller owns the transaction; this flushes but does not commit, so several platforms can be minted in
    one unit of work.
    """
    existing = (
        await db.execute(
            select(ContentCode).where(
                ContentCode.content_id == content_id,
                ContentCode.platform == platform,
                ContentCode.is_custom.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    digits = await _current_digits(db)
    low, high = _band_bounds(digits)

    for _ in range(_MAX_DRAWS):
        candidate = str(random.randint(low, high))  # noqa: S311
        try:
            # The row is created and flushed INSIDE the SAVEPOINT: on a UNIQUE clash the savepoint rollback
            # discards the pending insert cleanly, so there is nothing to expunge and the caller's session
            # stays usable for the next draw.
            async with db.begin_nested():
                row = ContentCode(
                    content_id=content_id, code=candidate, platform=platform, is_custom=False
                )
                db.add(row)
                await db.flush()
            return row
        except IntegrityError:
            # Either the code collided globally, or another mint filled this (film, platform) slot. If the slot
            # is now filled we are done (idempotent); otherwise it was a pure code collision — redraw, and
            # re-resolve the length in case the band crossed the threshold meanwhile.
            slot = (
                await db.execute(
                    select(ContentCode).where(
                        ContentCode.content_id == content_id,
                        ContentCode.platform == platform,
                        ContentCode.is_custom.is_(False),
                    )
                )
            ).scalar_one_or_none()
            if slot is not None:
                return slot
            digits = await _current_digits(db)
            low, high = _band_bounds(digits)

    raise RuntimeError(
        f"could not mint a unique code after {_MAX_DRAWS} draws at {digits} digits — space near full"
    )


async def mint_all_platforms(db: AsyncSession, content_id: int) -> dict[CodePlatform, str]:
    """Ensure the film has an AUTO code on every platform; return platform → code. Caller commits."""
    return {p: (await mint_auto_code(db, content_id, p)).code for p in CodePlatform}


def is_valid_custom_code(code: str) -> bool:
    """A custom vanity code must carry a non-digit.

    That single rule keeps custom codes in a namespace DISJOINT from the numeric auto codes: a pure-digit
    string is always an auto code, an anything-else string is always custom, so the two can never contend for
    the same value (ADR-024 #7). Whitespace-only or empty is rejected.
    """
    stripped = code.strip()
    return bool(stripped) and not stripped.isdigit()


async def add_custom_code(
    db: AsyncSession, content_id: int, code: str, platform: CodePlatform = CodePlatform.DIRECT
) -> ContentCode | None:
    """Attach an admin-chosen vanity code (TITANIK, TIK-TITANIK). Returns the row, or None if invalid/taken.

    Rejected when the code has no non-digit (would invade the auto namespace) or is already used anywhere —
    the global UNIQUE spans auto and custom alike, so a vanity code cannot shadow a real numeric one.
    """
    normalized = code.strip()
    if not is_valid_custom_code(normalized):
        return None
    try:
        async with db.begin_nested():
            row = ContentCode(
                content_id=content_id, code=normalized, platform=platform, is_custom=True
            )
            db.add(row)
            await db.flush()
    except IntegrityError:
        return None  # already taken (by any film, auto or custom) — the global UNIQUE spans both
    return row
