"""Access adapters: Telegram membership check, DB grant reader, gate wiring and the entitlement service."""

from __future__ import annotations

import logging

from app.config import get_settings
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    Decision,
    EntitlementContext,
    FreePublicGate,
    Gate,
    GrantReader,
    MembershipChecker,
    MembershipRateLimiter,
    RequiredAction,
    membership_rate_limiter,
)


logger = logging.getLogger(__name__)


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


class ChannelMembershipGate(Gate):
    """Konfiguratsiyalangan kanalda a'zolik talab qiladi — DAVRIY (har `evaluate`da, cache yo'q; ADR-010 §18.3).

    Viewer yo'q → LOGIN. Kanal konfiguratsiyalanmagan → fail-closed deny. A'zolik tekshiruvi inject qilinadi
    (`is_member`) → real Telegram'siz unit-testable. Fail-closed: tekshiruv raise qilsa (user noma'lum, client
    uzilgan, har qanday Telegram xatosi) → JOIN_CHANNEL (a'zo emas deb qaraladi) + log. Xatoda hech qachon allow.
    """

    def __init__(
        self,
        *,
        channel_id: int | None = None,
        is_member: MembershipChecker | None = None,
        rate_limiter: MembershipRateLimiter | None = None,
    ) -> None:
        # channel_id None → evaluate paytida settings'dan o'qiladi (deploy config, ADR-011 §18.3).
        self._channel_id = channel_id
        self._is_member = is_member or default_membership_check
        # None → per-viewer throttle o'chirilgan (unit-test uchun yalang'och gate). `default_gates()` shared
        # singleton'ni ulaydi → production gate himoyalangan; inject qilish testga cooldown'ni deterministik
        # boshqarish imkonini beradi (ADR-016).
        self._rate_limiter = rate_limiter

    def _resolve_channel_id(self) -> int:
        if self._channel_id is not None:
            return self._channel_id
        return get_settings().entitlement_channel_id

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        if ctx.viewer is None:
            return Decision.denied("viewer_required", RequiredAction.LOGIN)

        # ADR-023 #5/#10: sotilgan slotlar bo'lsa — ularning HAMMASI talab qilinadi; bo'lmasa eski yagona
        # kanal. Chaqiruvchi ro'yxatni allaqachon shu viewer uchun kesib bergan (max 3, `gate_slots.assign`).
        channels = tuple(ctx.required_channels) or ((self._resolve_channel_id(),) if self._resolve_channel_id() else ())
        if not channels:  # 0 / unset → fail-closed
            logger.warning("CHANNEL_GATED deny: entitlement channel not configured (content_id=%s)", ctx.content_id)
            return Decision.denied("channel_not_configured", RequiredAction.JOIN_CHANNEL)

        # ADR-016 pre-guard: per-viewer cooldown `get_chat_member`GA YETGUNCHA — bitta spammer verify tugmasini
        # qayta-bosib shared membership breaker'ni ocholmasin (self-DoS). Fail-closed saqlanadi: throttle deny
        # qiladi (wait hint bilan), hech qachon allow qilmaydi. Anonim/LOGIN yo'li bunga yetib kelmaydi (yuqorida
        # viewer is None → LOGIN qaytadi), FREE_PUBLIC esa boshqa gate — limiter'siz.
        if self._rate_limiter is not None:
            wait = self._rate_limiter.check(ctx.viewer.telegram_id)
            if wait is not None:
                return Decision.throttled(wait)

        # QISQA TUTASHUV: birinchi "a'zo emas" da to'xtaydi. Bu tejamkorlik emas, himoya — har kanal bitta
        # `get_chat_member`, va rad etish (funnel'dagi eng ko'p uchraydigan natija) shu tufayli N emas, 1 ta
        # chaqiruvga tushadi. Faqat TO'LIQ o'tgan viewer N ta chaqiruvni to'laydi.
        for channel_id in channels:
            try:
                member = await self._is_member(channel_id, ctx.viewer.telegram_id)
            except Exception as exc:
                logger.warning(
                    "CHANNEL_GATED membership check failed (channel=%s, tg=%s): %s",
                    channel_id,
                    ctx.viewer.telegram_id,
                    exc,
                )
                return Decision.denied("membership_check_failed", RequiredAction.JOIN_CHANNEL)

            if not member:
                decision = Decision.denied("not_a_member", RequiredAction.JOIN_CHANNEL)
                decision.blocking_channel = channel_id
                return decision
        return Decision.allowed()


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


class _GrantGate(Gate):
    """Paid gate'lar uchun umumiy tana (ADR-018 build step 3). Inject qilingan grant-reader JONLI, muddati o'tmagan
    grant bersagina (viewer + film content) ALLOW. Har bosqichda fail-closed: viewer yo'q → LOGIN; reader yo'q
    (opt-in, default None → deny-stub) → deny; reader False yoki raise qilsa → deny. Read-path'ni ulash paid
    content'ni JONLI QILMAYDI — grant faqat `entitlement_grants.apply_paid_transaction` (faqat SP4 Stars webhook
    chaqiradi) orqali paydo bo'ladi, shu sababli u paytgacha `has_active_grant` False qaytaradi → deny.
    """

    _scope: str
    _deny_reason: str
    _deny_action: RequiredAction

    def __init__(self, *, grant_reader: GrantReader | None = None) -> None:
        # None → grant-read o'chirilgan (yalang'och gate = deny-stub; SP1 rate_limiter default None naqshi).
        self._grant_reader = grant_reader

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        if ctx.viewer is None:  # identifikatsiyalangan viewer yo'q → grant tekshirib bo'lmaydi (fail-closed)
            return Decision.denied("viewer_required", RequiredAction.LOGIN)
        if self._grant_reader is None:  # reader ulanmagan → deny-stub (mavjud xatti-harakat saqlanadi)
            return Decision.denied(self._deny_reason, self._deny_action)
        try:
            granted = await self._grant_reader(ctx.viewer.telegram_id, self._scope, ctx.content_id)
        except Exception as exc:
            logger.warning(
                "%s grant read failed (tg=%s, content=%s): %s",
                type(self).__name__,
                ctx.viewer.telegram_id,
                ctx.content_id,
                exc,
            )
            return Decision.denied(self._deny_reason, self._deny_action)
        if granted:
            return Decision.allowed()
        return Decision.denied(self._deny_reason, self._deny_action)


class PremiumGate(_GrantGate):
    """Premium obuna gate'i (ADR-018). JONLI premium grant'ga ega viewer'ni (broad, content-agnostic) allow qiladi.
    Reader yo'q → deny PREMIUM_REQUIRED (SP2-gacha deny-stub xatti-harakati saqlanadi)."""

    _scope = "premium"  # entitlement_grants.SCOPE_PREMIUM bilan bir xil
    _deny_reason = "premium_required"
    _deny_action = RequiredAction.PREMIUM_REQUIRED


class PayPerFilmGate(_GrantGate):
    """Bir martalik sotib olish gate'i (ADR-018). SHU filmga JONLI grant'ga ega viewer'ni allow qiladi. Reader
    yo'q → deny PURCHASE_REQUIRED (deny-stub saqlanadi)."""

    _scope = "film"  # entitlement_grants.SCOPE_FILM bilan bir xil
    _deny_reason = "purchase_required"
    _deny_action = RequiredAction.PURCHASE_REQUIRED


def default_gates() -> dict[AccessPolicy, Gate]:
    """Standart policy → gate map. Yangi policy qo'shish = shu map'ga bitta yozuv."""
    return {
        AccessPolicy.FREE_PUBLIC: FreePublicGate(),
        # Shared limiter (ADR-016) → verify-spam bitta spammer'dan shared breaker'ni himoya qiladi.
        AccessPolicy.CHANNEL_GATED: ChannelMembershipGate(rate_limiter=membership_rate_limiter),
        # ADR-018 step 3: paid gate'lar JONLI grant ledger'ini o'qiydi. HOZIR ulash XAVFSIZ — grant faqat
        # entitlement_grants.apply_paid_transaction orqali paydo bo'ladi (uni faqat SP4 credential-gated Stars
        # webhook chaqiradi), shu sababli u paytgacha has_active_grant hamma uchun False → deny. Read-path'ni
        # ulash paid content'ni JONLI qilmaydi: SP4 + real credential'lardan oldin hech qanday paid ticket mint
        # qilinmaydi (grant yo'q → deny).
        AccessPolicy.PREMIUM: PremiumGate(grant_reader=_default_grant_reader),
        AccessPolicy.PAY_PER_FILM: PayPerFilmGate(grant_reader=_default_grant_reader),
    }


class EntitlementService:
    """Access-policy bo'yicha mos gate'ga dispatch qiladi (ADR-003 seam realized).

    Oqim: `POST /v1/ticket → EntitlementService.evaluate → (allow) sign`. Noma'lum/konfiguratsiyalanmagan
    policy → fail-closed deny. Gate'lar konstruktordan inject qilinishi mumkin (test/config uchun).
    """

    def __init__(self, gates: dict[AccessPolicy, Gate] | None = None) -> None:
        self._gates = gates if gates is not None else default_gates()

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        gate = self._gates.get(ctx.access_policy)
        if gate is None:  # policy uchun gate yo'q → fail-closed
            logger.warning("Entitlement deny: no gate for policy %r (content_id=%s)", ctx.access_policy, ctx.content_id)
            return Decision.denied("unknown_policy")
        return await gate.evaluate(ctx)
