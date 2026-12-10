"""Funnel promo redemption as a framework-neutral outcome (the Reel to promo funnel, ADR-010 section 18.1).

Moved verbatim from app/bot_common.py (0007 item 2). Promo lives in the platform store; the attribution row is
written once per (code, user) by promo.redeem.
"""

from dataclasses import dataclass

from app.infrastructure.database import async_session
from app.modules.access_entitlement.domain.promo import PromoStatus
from app.modules.access_entitlement.infrastructure.promo import redeem as promo_redeem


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
