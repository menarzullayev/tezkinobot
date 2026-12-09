"""Telegram membership check (MTProto client, circuit breaker)."""

from __future__ import annotations


def _is_active_member(member: object) -> bool:
    """Pyrogram `ChatMember`'ni "hozir a'zo" bool'iga o'giradi. LEFT/BANNED/noma'lum → a'zo emas."""
    from pyrogram.enums import ChatMemberStatus  # lazy: pyrogram'ni import paytida talab qilmaslik

    status = getattr(member, "status", None)
    if status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER):
        return True
    if status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


async def default_membership_check(channel_id: int, telegram_id: int) -> bool:
    """Standart a'zolik tekshiruvi — `tg_client.get_chat_member` orqali. Fail-closed:

    client uzilgan → RuntimeError (gate JOIN_CHANNEL'ga o'giradi); a'zo bo'lmagan foydalanuvchi pyrogram
    `UserNotParticipant` raise qiladi (gate ushlaydi → a'zo emas). Bu funksiya faqat interpretatsiya qiladi;
    fail-closed qaror gate'da (`ChannelMembershipGate.evaluate`).

    Chaqiruv `resilient_call` bilan o'raladi (Quick-win #3b): O'TKINCHI xato (tarmoq/vaqtinchalik RPC) qisqa
    backoff bilan qayta uriniladi. Bu XAVFSIZLIKNI ZAIFLASHTIRMAYDI — `UserNotParticipant` (aniq "a'zo emas")
    qayta urinilmaydi va breaker'ni ochmaydi; barcha urinishlar tugasa yoki breaker ochiq bo'lsa xato ko'tariladi
    → gate DENY qiladi (fail-closed). Qayta urinish faqat o'tkinchi noto'g'ri-deny'ni yumshatadi, allow'ga aylantirmaydi.
    """
    from app.infrastructure.telegram import (
        mark_flood_wait,
        tg_client,
    )  # lazy: gate'ni import qilish uchun client pool qurish shart emas
    from app.infrastructure.tg_resilience import membership_breaker, resilient_call

    if not getattr(tg_client, "is_connected", False):
        raise RuntimeError("telegram client not connected")

    async def _call() -> object:
        return await tg_client.get_chat_member(channel_id, telegram_id)

    member = await resilient_call(
        _call,
        call_class="get_chat_member",
        breaker=membership_breaker,
        on_flood=lambda secs: mark_flood_wait(tg_client, secs),
    )
    return _is_active_member(member)
