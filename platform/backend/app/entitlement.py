"""Platform-owned EntitlementService — watch-boundary access gate (ADR-011).

`EntitlementService.evaluate(context) -> Decision` decides watch access at the PLAY/ticket boundary
(`POST /v1/ticket`). Catalog browsing stays public (ADR-009) — this gates ONLY ticket issuance.

Bu qatlam PLATFORM'ga tegishli: `core` payment/entitlement-agnostic qoladi (ADR-003 — API → EntitlementService
→ core). Har kontentga access-policy biriktiriladi (per-title, ADR-011) va policy'ga mos gate tanlanadi.
Gate'lar pluggable (ADR-010): yangi gate qo'shish = map'ga bitta yozuv.

Default = FREE_PUBLIC → hozirgi anonim oqim saqlanadi (nol behavior-change). CHANNEL_GATED viewer identity +
kanal-a'zolikni talab qiladi (davriy tekshiruv, ADR-010 §18.3). PREMIUM / PAY_PER_FILM (ADR-018) inject qilingan
grant-reader orqali JONLI grant o'qiydi (JWT flag EMAS — clawback/expiry uchun): active grant bo'lsa allow, aks
holda deny. Reader inject qilinmasa (default None) → deny-stub saqlanadi. MUHIM: read-path'ni ulash paid
content'ni JONLI qilmaydi — grant faqat `entitlement_grants.apply_paid_transaction` orqali paydo bo'ladi (uni
esa faqat SP4 Stars webhook chaqiradi), shuning uchun credential'lar ulanmaguncha `has_active_grant` hamma uchun
False → deny.

Fail-closed dizayn: noma'lum policy, konfiguratsiyalanmagan kanal, uzilgan Telegram client yoki har qanday
Telegram xatosi → DENY. Xatoda hech qachon allow qilinmaydi.
"""

from __future__ import annotations

import abc
import enum
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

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


# ----------------------------------------------------------------------------- ADR-018 policy classification

# Policies that BIND the ticket to the verified viewer (ADR-018 §a). FREE_PUBLIC stays anonymous → legacy
# `id:exp` payload (external stream-proxy signer, byte-identical two-way door); these get the viewer-bound
# `id:exp:tid` payload + a shorter TTL so only the entitled viewer can mint the ticket.
BOUND_POLICIES = frozenset({AccessPolicy.CHANNEL_GATED, AccessPolicy.PREMIUM, AccessPolicy.PAY_PER_FILM})

# PAID tiers — subject to the proxy-source VETO (ADR-018 §a′): paid content must NEVER be served via a
# `source_type='proxy'` 302 to a raw public crawl URL (that bypasses every ticket control). CHANNEL_GATED is a
# free-tier gate, so it is NOT paid — a proxy source is acceptable for it (same trust model as FREE_PUBLIC).
PAID_POLICIES = frozenset({AccessPolicy.PREMIUM, AccessPolicy.PAY_PER_FILM})


def is_viewer_bound(policy: AccessPolicy) -> bool:
    """True → the ticket must be viewer-bound (ADR-018 §a). FREE_PUBLIC → False (legacy anonymous ticket)."""
    return policy in BOUND_POLICIES


def is_paid(policy: AccessPolicy) -> bool:
    """True → a paid tier (PREMIUM/PAY_PER_FILM). Used by the proxy-source VETO (ADR-018 §a′)."""
    return policy in PAID_POLICIES


def policy_allows_source(policy: AccessPolicy, source_type: str) -> bool:
    """ADR-018 §a′ VETO: paid content (PREMIUM/PAY_PER_FILM) must NEVER be backed by a `proxy` source, which
    302-redirects to a raw PUBLIC URL and bypasses the ticket. Every other policy↔source combination is fine.

    Callers MUST fail-closed when this returns False (reject at the register/policy-set boundary and deny at
    play time). Any future ingest path that sets `source_type='proxy'` MUST call this before attaching a policy.
    """
    return not (is_paid(policy) and source_type == "proxy")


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
    viewer: ViewerIdentity | None = None
    # ADR-023 #5/#10: sotilgan gate slotlari (chat_id ro'yxati) — CHAQIRUVCHI hal qiladi.
    # Gate DB'siz qoladi (shu sabab bu yerda ro'yxat, so'rov emas): slot inventari va rotatsiya
    # `app.gate_slots` da, chaqiruvchi esa sessiyaga ega. Bo'sh → eski xatti-harakat
    # (`ENTITLEMENT_CHANNEL_ID`), ya'ni o'zgarish additiv va regressiyasiz.
    required_channels: tuple[int, ...] = ()


@dataclass
class Decision:
    """Gate qarori: ruxsat, sabab va (deny bo'lsa) client bajarishi kerak bo'lgan harakat.

    `retry_after` faqat rate-limited pre-check'da (ADR-016) o'rnatiladi — throttled deny (client N soniyadan
    keyin qayta urinadi). Bu ham DENY (fail-closed), allow'ga aylanmaydi.
    """

    allow: bool
    reason: str = ""
    required_action: RequiredAction | None = None
    retry_after: int | None = None
    # ADR-023 #5/#10: WHICH channel stopped them. With sold slots the gate no longer checks the channel the
    # deny used to advertise, so without this the client shows a join button for a chat that is not verified —
    # the viewer joins it, retries, and is refused forever. The caller maps this back to that slot's invite.
    blocking_channel: int | None = None

    @classmethod
    def allowed(cls) -> Decision:
        return cls(allow=True)

    @classmethod
    def denied(cls, reason: str, action: RequiredAction | None = None) -> Decision:
        return cls(allow=False, reason=reason, required_action=action)

    @classmethod
    def throttled(cls, retry_after: int, reason: str = "rate_limited") -> Decision:
        """Rate-limited pre-check (ADR-016): Telegram'ga TEGMASDAN deny — client `retry_after` soniyadan keyin
        qayta urinsin. Baribir deny (fail-closed) — hech qanday ticket berilmaydi."""
        return cls(allow=False, reason=reason, retry_after=retry_after)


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


# ----------------------------------------------------------------------------- re-check rate limit


_MEMBERSHIP_RECHECK_MIN_INTERVAL = 6.0  # seconds — cooldown between two membership re-checks for one viewer


class MembershipRateLimiter:
    """Per-`telegram_id` minimum-interval guard on the CHANNEL_GATED membership re-check (ADR-016).

    Mini-App "Tekshirish" (verify) tugmasi `POST /v1/ticket`ni qayta chaqiradi va har CHANNEL_GATED miss
    `get_chat_member`ga uradi — u esa MODULE-LEVEL circuit breaker'ni (`tg_resilience.membership_breaker`)
    baham ko'radi. 5 ketma-ket FloodWait o'sha breaker'ni ochadi va BARCHA foydalanuvchilar uchun 30s
    fail-close qiladi (self-DoS). Bitta spammer verify'ni bosishi shu shared breaker'ni ocholmasin uchun bu
    pre-guard bir xil `telegram_id`ning qisqa cooldown ichidagi qayta-tekshiruvini `get_chat_member`GA
    YETGUNCHA rad etadi.

    Deny'ni HECH QACHON allow'ga aylantirmaydi: `check` faqat "davom et" yoki "N soniya kut" deydi — bu
    fail-closed gate oldidagi pre-guard, throttled javob baribir hech qanday ticket bermaydi.

    SINGLE-REPLICA farazi: timestamp map SHU process xotirasida yashaydi. Platforma bitta backend process
    ishlatadi — u MTProto pool + shared breaker'ga egalik qiladi (ADR-006), shuning uchun shared store (Redis)
    shart emas. N replika bo'lsa bu guard per-replica bo'ladi (attacker N× budjet oladi), lekin breaker ham
    per-replica — bog'lanish saqlanadi; o'shanda guard shared store'ga ko'chirilishi kerak.

    Chegaralangan: monotonic timestamplar, map `max_entries`dan oshsa lazy tozalanadi (avval cooldown o'tgan
    stale yozuvlar, keyin eng eskilari) — shuning uchun distinct id'lar toshqini uni cheksiz o'stira olmaydi.
    """

    def __init__(
        self,
        *,
        min_interval: float = _MEMBERSHIP_RECHECK_MIN_INTERVAL,
        max_entries: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._min_interval = min_interval
        self._max_entries = max_entries
        self._clock = clock  # inject qilinadi → real sleep'siz deterministik test
        self._last: dict[int, float] = {}

    def check(self, telegram_id: int) -> int | None:
        """`None` → bu viewer `get_chat_member`ga davom etsin (urinish qayd etiladi); aks holda qayta urinishdan
        oldin kutiladigan butun soniya. Monotonic soat — devor-soati sakrashlaridan himoyalangan.

        Faqat DAVOM etilganda timestamp yoziladi: cooldown oynasi oxirgi HAQIQIY tekshiruvdan o'lchanadi, shuning
        uchun throttled urinishlar cooldown'ni cheksiz uzaytirmaydi (legitim ikki-bosishni ochlantirmaydi)."""
        now = self._clock()
        last = self._last.get(telegram_id)
        if last is not None:
            elapsed = now - last
            if elapsed < self._min_interval:
                return max(1, math.ceil(self._min_interval - elapsed))
        self._maybe_evict(now)
        self._last[telegram_id] = now
        return None

    def reset(self, telegram_id: int) -> None:
        """The viewer's membership just changed (a join): their next check must be fresh, not throttled."""
        self._last.pop(telegram_id, None)

    def _maybe_evict(self, now: float) -> None:
        """Lazy tozalash — faqat map max_entries'ga yetganda (odatiy yo'l O(1))."""
        if len(self._last) < self._max_entries:
            return
        cutoff = now - self._min_interval
        for tid in [t for t, ts in self._last.items() if ts <= cutoff]:
            del self._last[tid]  # cooldown o'tgan → endi hech kimni throttle qilmaydi
        if len(self._last) >= self._max_entries:  # hali fresh distinct id toshqini → eng eskilarini tashla
            overflow = len(self._last) - self._max_entries + 1
            for tid, _ts in sorted(self._last.items(), key=lambda kv: kv[1])[:overflow]:
                del self._last[tid]


# Shared limiter for the production gate (module-level singleton — state persists across requests, mirrors the
# shared breaker). Bare gates in unit tests omit it (throttle disabled) or inject a fresh one.
membership_rate_limiter = MembershipRateLimiter()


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
        channel_id: int | None = None,
        is_member: MembershipChecker | None = None,
        rate_limiter: MembershipRateLimiter | None = None,
    ) -> None:
        # channel_id None → evaluate paytida settings'dan o'qiladi (deploy config, ADR-011 §18.3).
        self._channel_id = channel_id
        self._is_member = is_member or _default_membership_check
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


# (telegram_id, scope, content_ref) -> viewer holds an active grant? Inject qilinadi → gate real DB'siz
# unit-testable (MembershipChecker naqshi). `content_ref` = ctx.content_id (public tezkino_id) — reader uni film
# scope uchun katalog numeric_id'ga o'giradi, premium (broad) scope uchun e'tiborsiz qoldiradi.
GrantReader = Callable[[int, str, str], Awaitable[bool]]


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
    Lazy import gate modulini import paytida DB'siz saqlaydi (sof/unit-testable, `_default_membership_check` kabi)."""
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


# ----------------------------------------------------------------------------- service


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


def parse_access_policy(value: str | None) -> AccessPolicy | None:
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
