"""Paid-grant reader backed by the platform database."""

from __future__ import annotations


def _numeric_content_ref(content_id: str) -> int | None:
    """Ticket kontekstining public content id'sini (tezkino_id) ledger'ning numeric katalog id'siga best-effort
    o'giradi. SP3: faqat decimal tezkino_id o'giriladi; to'liq custom_code→numeric_id katalog resolve'i Stars
    webhook (SP4) bilan keladi — u grant'ni to'lagan aniq numeric_id'ga bog'laydi. Numeric bo'lmagan id → None →
    PayPerFilmGate fail-closed (filmni identifikatsiya qila olmasa grant tekshirib bo'lmaydi)."""
    try:
        return int(content_id)
    except TypeError, ValueError:
        return None


async def _default_grant_reader(telegram_id: int, scope: str, content_ref: str) -> bool:
    """Production grant-reader — O'Z platforma sessiyasini ochadi (`notification_jobs` kabi) va JONLI grant o'qiydi.
    `default_gates()` paid gate'larga ulaydi. Fail-closed qaror CHAQIRUVCHIda (gate har qanday xatoda deny qiladi).
    Lazy import gate modulini import paytida DB'siz saqlaydi (sof/unit-testable, `default_membership_check` kabi)."""
    from app.infrastructure.database import async_session  # lazy: gate importida engine qurish shart emas
    from .entitlement_grants import SCOPE_FILM, has_active_grant

    content_id = _numeric_content_ref(content_ref) if scope == SCOPE_FILM else None
    if scope == SCOPE_FILM and content_id is None:
        return False  # resolve bo'lmaydigan film id → grant mos kelmaydi (fail closed)
    async with async_session() as db:
        return await has_active_grant(db, telegram_id, scope, content_id)
