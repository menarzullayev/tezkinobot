"""Framework-neutral bot helpers — shared by the aiogram command layer.

These carry the bot's business logic (user upsert + core mirror, web/mini-app token minting, promo
redemption, formatting/sanitizing) with NO dependency on aiogram or pyrogram types. The Telegram surface
(keyboards, reply calls) lives in ``app/presentation/bot/*``; this module returns plain data so the same logic could back
any framework (ADR-003: business logic independent of the Telegram library).

Extracted from the former ``app/bot.py`` (pyrogram) during the aiogram-hybrid migration
(docs/superpowers/specs/2026-07-18-aiogram-hybrid-bot-design.md).
"""

import logging
from dataclasses import dataclass
from urllib.parse import quote

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity_auth.infrastructure.tokens import create_access_token
from app.modules.identity_auth.infrastructure.auth_session import get_auth_version
from .config import get_settings
from app.infrastructure.database import async_session
from app.modules.access_entitlement.domain.promo import PromoStatus
from app.modules.access_entitlement.infrastructure.promo import redeem as promo_redeem

settings = get_settings()
logger = logging.getLogger("tezkino.bot")


# ─────────────────────────────── user / identity ───────────────────────────────


async def mint_web_login_token(db: AsyncSession, telegram_id: int) -> str:
    """Mint a web/mini-app access token carrying telegram_id's CURRENT auth_version (SEC2).

    Without the version claim, ``get_current_user`` treats the token as ``ver=0`` and rejects it after any
    logout-all. Passing the live version lets bot-minted links behave like every other session token.
    """
    version = await get_auth_version(db, telegram_id)
    return create_access_token(telegram_id, version=version)


async def build_web_auth_url(telegram_id: int) -> str:
    """Mint a token and build the authenticated web/mini-app entry URL (``/auth?token=...``)."""
    async with async_session() as db:
        token = await mint_web_login_token(db, telegram_id)
    encoded_token = quote(token, safe="")
    return f"{settings.web_base_url}/auth?token={encoded_token}"


# ─────────────────────────────── promo (funnel) ───────────────────────────────


@dataclass
class PromoOutcome:
    """Framework-neutral result of redeeming a funnel promo code.

    ``ok`` → access granted (new or idempotent repeat); the caller shows the ack + Mini-App button.
    Otherwise ``message`` is the one-line reason (no button).
    """

    ok: bool
    message: str
    content_id: int | None = None
    # Why it failed. Callers that must tell "this string is not a code at all" (fall through to search —
    # ADR-023 #9/#15) from "this IS a code but it is spent" (say so; searching would hide a real answer)
    # need the distinction, and `ok=False` alone cannot carry it.
    status: PromoStatus | None = None


async def redeem_promo(code: str, user_ref: int) -> PromoOutcome:
    """Redeem a funnel promo code and return a framework-neutral outcome (Reel→promo funnel, ADR-010 §18.1).

    Attribution is the point: ``promo.redeem`` writes the PromoRedemption row exactly once per (code, user)
    and is idempotent on repeat (ALREADY_REDEEMED). Promo lives in the PLATFORM store.
    """
    async with async_session() as db:
        result = await promo_redeem(db, code, user_ref=user_ref)

    if result.ok:
        ack = "✅ Kod qabul qilindi — tomosha uchun ilovani oching"
        content_id = result.promo_code.content_id if result.promo_code is not None else None
        if content_id is not None:
            # DEFERRED (§18.5): film-specific deep-link routing. For now we only surface the film id.
            ack += f"\nFilm: {content_id}"
        return PromoOutcome(ok=True, message=ack, content_id=content_id, status=result.status)

    if result.status == PromoStatus.EXPIRED:
        return PromoOutcome(ok=False, message="Bu kodning muddati o'tgan.", status=result.status)
    if result.status == PromoStatus.EXHAUSTED:
        return PromoOutcome(ok=False, message="Bu kod chegarasi to'lgan.", status=result.status)
    return PromoOutcome(ok=False, message="Bunday kod topilmadi.", status=result.status)  # NOT_FOUND / INACTIVE
