"""Pure access rules: policies, decisions, the gate interface and the membership rate limiter. No I/O."""

from __future__ import annotations

import abc
import enum
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


logger = logging.getLogger(__name__)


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


# (channel_id, telegram_id) -> a'zomi? Inject qilinadi → gate real Telegram'siz unit-testable.
MembershipChecker = Callable[[int, int], Awaitable[bool]]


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


# (telegram_id, scope, content_ref) -> viewer holds an active grant? Inject qilinadi → gate real DB'siz
# unit-testable (MembershipChecker naqshi). `content_ref` = ctx.content_id (public tezkino_id) — reader uni film
# scope uchun katalog numeric_id'ga o'giradi, premium (broad) scope uchun e'tiborsiz qoldiradi.
GrantReader = Callable[[int, str, str], Awaitable[bool]]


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
