"""Platform-owned EntitlementService — watch-boundary access gate (ADR-011).

`EntitlementService.evaluate(context) -> Decision` decides watch access at the PLAY/ticket boundary
(`POST /v1/ticket`). Catalog browsing stays public (ADR-009) — this gates ONLY ticket issuance.

Bu qatlam PLATFORM'ga tegishli: `core` payment/entitlement-agnostic qoladi (ADR-003 — API → EntitlementService
→ core). Har kontentga access-policy biriktiriladi (per-title, ADR-011) va policy'ga mos gate tanlanadi.
Gate'lar pluggable (ADR-010): yangi gate qo'shish = map'ga bitta yozuv.

Default = FREE_PUBLIC → hozirgi anonim oqim saqlanadi (nol behavior-change). CHANNEL_GATED viewer identity +
kanal-a'zolikni talab qiladi (davriy tekshiruv, ADR-010 §18.3). PREMIUM / PAY_PER_FILM hozircha stub —
§18.4 / §18.7 hal bo'lguncha deny qiladi.

Fail-closed dizayn: noma'lum policy, konfiguratsiyalanmagan kanal, uzilgan Telegram client yoki har qanday
Telegram xatosi → DENY. Xatoda hech qachon allow qilinmaydi.
"""

from __future__ import annotations

import abc
import enum
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from .config import get_settings

logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------------- vocabulary


class AccessPolicy(str, enum.Enum):
    """Per-title tomosha-access darvozasi (platform store'da saqlanadi, ADR-011)."""

    FREE_PUBLIC = "free_public"  # anonim o'ynaydi (ADR-009 saqlanadi) — default
    CHANNEL_GATED = "channel_gated"  # viewer + kanal-a'zolik talab qiladi (ADR-010 bepul-tier gate)
    PREMIUM = "premium"  # Premium obuna talab qiladi (§18.4 kutilmoqda)
    PAY_PER_FILM = "pay_per_film"  # bir martalik to'lov talab qiladi (§18.7 kutilmoqda)


class RequiredAction(str, enum.Enum):
    """Deny sababiga qarab client bajarishi kerak bo'lgan harakat (403 payload'ida uzatiladi)."""

    LOGIN = "login"  # viewer identity yo'q — avval tasdiqlangan telegram_id kerak
    JOIN_CHANNEL = "join_channel"  # kanalga a'zo bo'lish kerak (yoki a'zolik tasdiqlanmadi)
    PREMIUM_REQUIRED = "premium_required"  # Premium obuna kerak
    PURCHASE_REQUIRED = "purchase_required"  # filmni sotib olish kerak


# ----------------------------------------------------------------------------- context / result


@dataclass
class ViewerIdentity:
    """Oldindan TASDIQLANGAN tomoshabin identifikatori (mini-app `initData` / JWT'dan).

    Faqat verified identity keladi — endpoint client-supplied id'ga ishonmaydi (ADR-011 §4). `is_premium`
    kelajak uchun placeholder; premium mantig'i shu ADR'da IMPLEMENT QILINMAYDI (§18.4 kutilmoqda).
    """

    telegram_id: int
    is_premium: bool = False


@dataclass
class EntitlementContext:
    """`evaluate` uchun kirish: qaysi kontent, qaysi policy, kim (agar tasdiqlangan bo'lsa)."""

    content_id: str
    access_policy: AccessPolicy
    viewer: Optional[ViewerIdentity] = None


@dataclass
class Decision:
    """Gate qarori: ruxsat, sabab va (deny bo'lsa) client bajarishi kerak bo'lgan harakat."""

    allow: bool
    reason: str = ""
    required_action: Optional[RequiredAction] = None

    @classmethod
    def allowed(cls) -> "Decision":
        return cls(allow=True)

    @classmethod
    def denied(cls, reason: str, action: Optional[RequiredAction] = None) -> "Decision":
        return cls(allow=False, reason=reason, required_action=action)


# ----------------------------------------------------------------------------- membership checker


# (channel_id, telegram_id) -> a'zomi? Inject qilinadi → gate real Telegram'siz unit-testable.
MembershipChecker = Callable[[int, int], Awaitable[bool]]


def _is_active_member(member: object) -> bool:
    """Pyrogram `ChatMember`'ni "hozir a'zo" bool'iga o'giradi. LEFT/BANNED/noma'lum → a'zo emas."""
    from pyrogram.enums import ChatMemberStatus  # lazy: pyrogram'ni import paytida talab qilmaslik

    status = getattr(member, "status", None)
    if status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.MEMBER):
        return True
    if status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


async def _default_membership_check(channel_id: int, telegram_id: int) -> bool:
    """Standart a'zolik tekshiruvi — `tg_client.get_chat_member` orqali. Fail-closed:

    client uzilgan → RuntimeError (gate JOIN_CHANNEL'ga o'giradi); a'zo bo'lmagan foydalanuvchi pyrogram
    `UserNotParticipant` raise qiladi (gate ushlaydi → a'zo emas). Bu funksiya faqat interpretatsiya qiladi;
    fail-closed qaror gate'da (`ChannelMembershipGate.evaluate`).

    Chaqiruv `resilient_call` bilan o'raladi (Quick-win #3b): O'TKINCHI xato (tarmoq/vaqtinchalik RPC) qisqa
    backoff bilan qayta uriniladi. Bu XAVFSIZLIKNI ZAIFLASHTIRMAYDI — `UserNotParticipant` (aniq "a'zo emas")
    qayta urinilmaydi va breaker'ni ochmaydi; barcha urinishlar tugasa yoki breaker ochiq bo'lsa xato ko'tariladi
    → gate DENY qiladi (fail-closed). Qayta urinish faqat o'tkinchi noto'g'ri-deny'ni yumshatadi, allow'ga aylantirmaydi.
    """
    from .telegram import mark_flood_wait, tg_client  # lazy: gate'ni import qilish uchun client pool qurish shart emas
    from .tg_resilience import membership_breaker, resilient_call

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


# ----------------------------------------------------------------------------- gates


class Gate(abc.ABC):
    """Bitta access-policy uchun qaror qatlami. `evaluate` doim `Decision` qaytaradi (raise emas)."""

    @abc.abstractmethod
    async def evaluate(self, ctx: EntitlementContext) -> Decision: ...


class FreePublicGate(Gate):
    """Doim allow — anonim ham OK. ADR-009 (public katalog/tomosha) shu bilan saqlanadi."""

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        return Decision.allowed()


class ChannelMembershipGate(Gate):
    """Konfiguratsiyalangan kanalda a'zolik talab qiladi — DAVRIY (har `evaluate`da, cache yo'q; ADR-010 §18.3).

    Viewer yo'q → LOGIN. Kanal konfiguratsiyalanmagan → fail-closed deny. A'zolik tekshiruvi inject qilinadi
    (`is_member`) → real Telegram'siz unit-testable. Fail-closed: tekshiruv raise qilsa (user noma'lum, client
    uzilgan, har qanday Telegram xatosi) → JOIN_CHANNEL (a'zo emas deb qaraladi) + log. Xatoda hech qachon allow.
    """

    def __init__(
        self,
        *,
        channel_id: Optional[int] = None,
        is_member: Optional[MembershipChecker] = None,
    ) -> None:
        # channel_id None → evaluate paytida settings'dan o'qiladi (deploy config, ADR-011 §18.3).
        self._channel_id = channel_id
        self._is_member = is_member or _default_membership_check

    def _resolve_channel_id(self) -> int:
        if self._channel_id is not None:
            return self._channel_id
        return get_settings().entitlement_channel_id

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        if ctx.viewer is None:
            return Decision.denied("viewer_required", RequiredAction.LOGIN)

        channel_id = self._resolve_channel_id()
        if not channel_id:  # 0 / unset → fail-closed
            logger.warning("CHANNEL_GATED deny: entitlement channel not configured (content_id=%s)", ctx.content_id)
            return Decision.denied("channel_not_configured", RequiredAction.JOIN_CHANNEL)

        try:
            member = await self._is_member(channel_id, ctx.viewer.telegram_id)
        except Exception as exc:  # noqa: BLE001 — fail-closed: har qanday xato = a'zo emas
            logger.warning(
                "CHANNEL_GATED membership check failed (channel=%s, tg=%s): %s",
                channel_id,
                ctx.viewer.telegram_id,
                exc,
            )
            return Decision.denied("membership_check_failed", RequiredAction.JOIN_CHANNEL)

        if not member:
            return Decision.denied("not_a_member", RequiredAction.JOIN_CHANNEL)
        return Decision.allowed()


class PremiumGate(Gate):
    """Stub — Premium bundle/narx (§18.4) hal bo'lguncha doim deny."""

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        return Decision.denied("premium_required", RequiredAction.PREMIUM_REQUIRED)


class PayPerFilmGate(Gate):
    """Stub — to'lov provayderi (§18.7) hal bo'lguncha doim deny."""

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        return Decision.denied("purchase_required", RequiredAction.PURCHASE_REQUIRED)


# ----------------------------------------------------------------------------- service


def default_gates() -> dict[AccessPolicy, Gate]:
    """Standart policy → gate map. Yangi policy qo'shish = shu map'ga bitta yozuv."""
    return {
        AccessPolicy.FREE_PUBLIC: FreePublicGate(),
        AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(),
        AccessPolicy.PREMIUM: PremiumGate(),
        AccessPolicy.PAY_PER_FILM: PayPerFilmGate(),
    }


class EntitlementService:
    """Access-policy bo'yicha mos gate'ga dispatch qiladi (ADR-003 seam realized).

    Oqim: `POST /v1/ticket → EntitlementService.evaluate → (allow) sign`. Noma'lum/konfiguratsiyalanmagan
    policy → fail-closed deny. Gate'lar konstruktordan inject qilinishi mumkin (test/config uchun).
    """

    def __init__(self, gates: Optional[dict[AccessPolicy, Gate]] = None) -> None:
        self._gates = gates if gates is not None else default_gates()

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        gate = self._gates.get(ctx.access_policy)
        if gate is None:  # policy uchun gate yo'q → fail-closed
            logger.warning("Entitlement deny: no gate for policy %r (content_id=%s)", ctx.access_policy, ctx.content_id)
            return Decision.denied("unknown_policy")
        return await gate.evaluate(ctx)


def parse_access_policy(value: Optional[str]) -> Optional[AccessPolicy]:
    """Saqlangan string'ni `AccessPolicy`'ga o'giradi.

    None/bo'sh → FREE_PUBLIC (kolonka default'i bilan izchil, nol behavior-change). Noma'lum string →
    None (chaqiruvchi fail-closed deny qiladi).
    """
    if value is None or value == "":
        return AccessPolicy.FREE_PUBLIC
    try:
        return AccessPolicy(value)
    except ValueError:
        return None
