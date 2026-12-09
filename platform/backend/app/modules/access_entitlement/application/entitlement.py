"""Gate classes and the entitlement service. Ports are injected; no I/O here."""

from __future__ import annotations
import abc
import logging
import math
import time
from collections.abc import Callable
from app.config import get_settings
from app.modules.access_entitlement.domain.entitlement import (
    AccessPolicy,
    Decision,
    EntitlementContext,
    GrantReader,
    MembershipChecker,
    RequiredAction,
)


logger = logging.getLogger(__name__)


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
        is_member: MembershipChecker,
        rate_limiter: MembershipRateLimiter | None = None,
    ) -> None:
        # channel_id None → evaluate paytida settings'dan o'qiladi (deploy config, ADR-011 §18.3).
        self._channel_id = channel_id
        self._is_member = is_member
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


class EntitlementService:
    """Access-policy bo'yicha mos gate'ga dispatch qiladi (ADR-003 seam realized).

    Oqim: `POST /v1/ticket → EntitlementService.evaluate → (allow) sign`. Noma'lum/konfiguratsiyalanmagan
    policy → fail-closed deny. Gate'lar konstruktordan inject qilinishi mumkin (test/config uchun).
    """

    def __init__(self, gates: dict[AccessPolicy, Gate]) -> None:
        self._gates = gates

    async def evaluate(self, ctx: EntitlementContext) -> Decision:
        gate = self._gates.get(ctx.access_policy)
        if gate is None:  # policy uchun gate yo'q → fail-closed
            logger.warning("Entitlement deny: no gate for policy %r (content_id=%s)", ctx.access_policy, ctx.content_id)
            return Decision.denied("unknown_policy")
        return await gate.evaluate(ctx)
