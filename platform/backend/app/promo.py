"""Platform-owned PromoCode domain — funnel discovery + attribution + film-routing (ADR-010 §18.1).

Promo kodlar (masalan Instagram reel'dagi `38124`) funnel'ning kirish nuqtasi: discovery + attribution +
filmga yo'naltirish. ADR-010 §18.1 qarori bo'yicha bu ALOHIDA `PromoCode` domeni (katalog `numeric_id`ni
qayta ishlatish EMAS) — attribution + kampaniya + muddat + per-kod analytics kod-metadatasini talab qiladi.

Bu PLATFORM store'ga tegishli (ADR-003: core payment/promo-agnostic qoladi). `user_ref` = `telegram_id`
(platform bo'ylab foydalanuvchi identifikatori, `auth_sessions`/`login_codes` bilan bir xil — cross-store FK
qo'yilmaydi, core alohida store). `content_id` = katalog `numeric_id` (public routing kodi, by-code endpoint
resolve qiladigan qiymat).

Legacy pattern: standalone async funksiyalar + session inject. Farq: `create_promo_code`/`redeem` o'z
tranzaksiyasini yopadi (commit qiladi) — atomiklik va idempotentlik kafolati uchun; `lookup` faqat o'qiydi.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .time_utils import as_naive_utc, utcnow


# ----------------------------------------------------------------------------- models


class PromoCode(Base):
    """Marketing promo kodi — funnel attribution birligi (reel → kod → filmga yo'naltirish)."""

    __tablename__ = "promo_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Normalizatsiya: trim + UPPERCASE (`_normalize_code`) — qidiruv case-insensitive.
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    # Katalog `numeric_id` (public routing kodi) — cross-store, enforced FK yo'q (core alohida store, ADR-004).
    content_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    campaign: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # masalan "instagram", "tiktok"
    max_uses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # None = cheksiz
    uses_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)  # naive UTC
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    redemptions: Mapped[List["PromoRedemption"]] = relationship(
        back_populates="promo_code", cascade="all, delete-orphan"
    )


class PromoRedemption(Base):
    """Attribution yozuvi: kim (user_ref) qaysi kodni qachon ishlatgani. Idempotent (kod,user) bo'yicha."""

    __tablename__ = "promo_redemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    promo_code_id: Mapped[int] = mapped_column(
        ForeignKey("promo_codes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Platform foydalanuvchi identifikatori = telegram_id (auth_sessions/login_codes bilan bir xil).
    user_ref: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    content_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # redemption paytidagi routing target
    redeemed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    promo_code: Mapped["PromoCode"] = relationship(back_populates="redemptions")

    # Idempotentlik: bir foydalanuvchi bir kodni bir marta — DB darajasida kafolat (concurrent race'ni ham yopadi).
    __table_args__ = (UniqueConstraint("promo_code_id", "user_ref", name="uq_promo_redemption_code_user"),)


# ----------------------------------------------------------------------------- result types


class PromoStatus(str, enum.Enum):
    """Kod holati — `redeem` va `lookup` uchun umumiy natija vokabulyari (DB'da saqlanmaydi)."""

    VALID = "valid"  # faqat lookup: ishlatishga tayyor
    REDEEMED = "redeemed"  # redeem: hozir muvaffaqiyatli ishlatildi
    ALREADY_REDEEMED = "already_redeemed"  # redeem: bu foydalanuvchi allaqachon ishlatgan (idempotent)
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"  # max_uses to'ldi
    NOT_FOUND = "not_found"
    INACTIVE = "inactive"


@dataclass
class RedeemResult:
    """`redeem` natijasi."""

    status: PromoStatus
    promo_code: Optional[PromoCode] = None
    redemption: Optional[PromoRedemption] = None

    @property
    def ok(self) -> bool:
        """Access berildimi? (yangi yoki avvalgi idempotent redemption)."""
        return self.status in (PromoStatus.REDEEMED, PromoStatus.ALREADY_REDEEMED)


@dataclass
class LookupResult:
    """`lookup` natijasi — redeem qilmasdan validlik + routing (preview/yo'naltirish uchun)."""

    status: PromoStatus
    promo_code: Optional[PromoCode] = None

    @property
    def valid(self) -> bool:
        """Kod hozir ishlatishga yaroqlimi (aktiv, muddati o'tmagan, to'lmagan)?"""
        return self.status == PromoStatus.VALID

    @property
    def content_id(self) -> Optional[int]:
        """Kod yo'naltiradigan katalog `numeric_id` (bo'lsa)."""
        return self.promo_code.content_id if self.promo_code is not None else None


# ----------------------------------------------------------------------------- errors


class PromoCodeError(Exception):
    """PromoCode domeni bazaviy xatosi."""


class DuplicatePromoCodeError(PromoCodeError):
    """Bunday `code` allaqachon mavjud (unique buzilishi)."""


# ----------------------------------------------------------------------------- helpers


def _normalize_code(code: str) -> str:
    """Kodni normalizatsiya qiladi: trim + UPPERCASE — qidiruv/saqlash case-insensitive bo'lishi uchun."""
    return code.strip().upper()


async def _find_redemption(db: AsyncSession, promo_code_id: int, user_ref: int) -> Optional[PromoRedemption]:
    return (
        await db.execute(
            select(PromoRedemption).where(
                PromoRedemption.promo_code_id == promo_code_id,
                PromoRedemption.user_ref == user_ref,
            )
        )
    ).scalar_one_or_none()


# ----------------------------------------------------------------------------- service


async def create_promo_code(
    db: AsyncSession,
    *,
    code: str,
    content_id: Optional[int] = None,
    campaign: Optional[str] = None,
    source: Optional[str] = None,
    max_uses: Optional[int] = None,
    expires_at: Optional[datetime] = None,
    is_active: bool = True,
) -> PromoCode:
    """Yangi promo kod yaratadi. Uniquelikni tekshiradi (IntegrityError → `DuplicatePromoCodeError`).

    Tranzaksiyani o'zi yopadi (commit). `expires_at` — naive yoki tz-aware bo'lishi mumkin; naive-UTC'ga
    keltiriladi (`as_naive_utc`), aks holda tz-aware qiymat Postgres INSERT'ini buzadi (SQLite'da jimgina
    tzinfo tushib qoladi — green-on-SQLite/broken-on-Postgres).
    """
    normalized = _normalize_code(code)
    if not normalized:
        raise PromoCodeError("Promo kodi bo'sh bo'lishi mumkin emas.")
    if max_uses is not None and max_uses < 1:
        raise PromoCodeError("max_uses musbat bo'lishi kerak (yoki cheksiz uchun None).")

    promo = PromoCode(
        code=normalized,
        content_id=content_id,
        campaign=campaign,
        source=source,
        max_uses=max_uses,
        expires_at=as_naive_utc(expires_at),
        is_active=is_active,
    )
    db.add(promo)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise DuplicatePromoCodeError(f"Promo kod allaqachon mavjud: {normalized}") from exc
    await db.commit()
    await db.refresh(promo)
    return promo


async def lookup(db: AsyncSession, code: str) -> LookupResult:
    """Kodni redeem qilmasdan tekshiradi (preview/routing). Faqat o'qiydi."""
    normalized = _normalize_code(code)
    promo = (await db.execute(select(PromoCode).where(PromoCode.code == normalized))).scalar_one_or_none()
    if promo is None:
        return LookupResult(PromoStatus.NOT_FOUND)
    if not promo.is_active:
        return LookupResult(PromoStatus.INACTIVE, promo_code=promo)
    if promo.expires_at is not None and promo.expires_at <= utcnow():
        return LookupResult(PromoStatus.EXPIRED, promo_code=promo)
    if promo.max_uses is not None and promo.uses_count >= promo.max_uses:
        return LookupResult(PromoStatus.EXHAUSTED, promo_code=promo)
    return LookupResult(PromoStatus.VALID, promo_code=promo)


async def redeem(
    db: AsyncSession,
    code: str,
    user_ref: int,
    content_id: Optional[int] = None,
) -> RedeemResult:
    """Kodni ishlatadi + attribution yozadi. Idempotent (bir user × bir kod = bitta redemption).

    Oqim: aktiv/muddat tekshiruvi → mavjud redemption bo'lsa idempotent success → aks holda `uses_count`ni
    ATOMIK shartli inkrement (`WHERE max_uses IS NULL OR uses_count < max_uses`) bilan bitta "use"ni band qiladi
    (race'da faqat bittasi yutadi) → redemption yozadi. Concurrent dublikat unique constraint bilan ushlanadi
    (increment ham rollback qilinadi → over-count yo'q). Tranzaksiyani o'zi yopadi.

    `content_id` berilmasa kodning o'z `content_id`si attribution'ga yoziladi.
    """
    normalized = _normalize_code(code)
    promo = (await db.execute(select(PromoCode).where(PromoCode.code == normalized))).scalar_one_or_none()
    if promo is None:
        return RedeemResult(PromoStatus.NOT_FOUND)
    promo_id = promo.id
    if not promo.is_active:
        return RedeemResult(PromoStatus.INACTIVE, promo_code=promo)
    if promo.expires_at is not None and promo.expires_at <= utcnow():
        return RedeemResult(PromoStatus.EXPIRED, promo_code=promo)

    # Idempotent tez-yo'l: bu foydalanuvchi allaqachon ishlatgan → count'ni oshirmasdan success.
    existing = await _find_redemption(db, promo_id, user_ref)
    if existing is not None:
        return RedeemResult(PromoStatus.ALREADY_REDEEMED, promo_code=promo, redemption=existing)

    routed_content = content_id if content_id is not None else promo.content_id

    # Bitta "use"ni atomik band qilish — race'da faqat bittasi 1 qatorni yangilaydi.
    claim = await db.execute(
        update(PromoCode)
        .where(PromoCode.id == promo_id)
        .where(or_(PromoCode.max_uses.is_(None), PromoCode.uses_count < PromoCode.max_uses))
        .values(uses_count=PromoCode.uses_count + 1)
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount == 0:
        # Use band qilinmadi. Ikki sabab: (a) max_uses haqiqatan to'lgan, YOKI (b) concurrent race — bu
        # foydalanuvchi oxirgi use'ni allaqachon band qilib bo'lgan, lekin yuqoridagi fast-path SELECT eskirgan
        # snapshot ko'rgan (winner hali commit qilmagan edi). Rollback'dan keyin qayta tekshiramiz: mavjud
        # redemption bo'lsa idempotent ALREADY_REDEEMED (sequential yo'l bilan izchil), EXHAUSTED faqat aks holda.
        await db.rollback()
        fresh = await db.get(PromoCode, promo_id)
        prior = await _find_redemption(db, promo_id, user_ref)
        if prior is not None:
            return RedeemResult(PromoStatus.ALREADY_REDEEMED, promo_code=fresh, redemption=prior)
        return RedeemResult(PromoStatus.EXHAUSTED, promo_code=fresh)

    redemption = PromoRedemption(promo_code_id=promo_id, user_ref=user_ref, content_id=routed_content)
    db.add(redemption)
    try:
        await db.flush()
    except IntegrityError:
        # Concurrent dublikat (bir user ikki marta bir vaqtda) — inkrement ham rollback bo'ladi (over-count yo'q).
        await db.rollback()
        fresh = await db.get(PromoCode, promo_id)
        prior = await _find_redemption(db, promo_id, user_ref)
        return RedeemResult(PromoStatus.ALREADY_REDEEMED, promo_code=fresh, redemption=prior)

    await db.commit()
    await db.refresh(promo)
    await db.refresh(redemption)
    return RedeemResult(PromoStatus.REDEEMED, promo_code=promo, redemption=redemption)
