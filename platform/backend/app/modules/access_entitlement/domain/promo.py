"""Pure promo rules: result types, errors and code normalisation. No I/O."""

from __future__ import annotations
import enum


class PromoStatus(str, enum.Enum):
    """Kod holati — `redeem` va `lookup` uchun umumiy natija vokabulyari (DB'da saqlanmaydi)."""

    VALID = "valid"  # faqat lookup: ishlatishga tayyor
    REDEEMED = "redeemed"  # redeem: hozir muvaffaqiyatli ishlatildi
    ALREADY_REDEEMED = "already_redeemed"  # redeem: bu foydalanuvchi allaqachon ishlatgan (idempotent)
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"  # max_uses to'ldi
    NOT_FOUND = "not_found"
    INACTIVE = "inactive"


class PromoCodeError(Exception):
    """PromoCode domeni bazaviy xatosi."""


class DuplicatePromoCodeError(PromoCodeError):
    """Bunday `code` allaqachon mavjud (unique buzilishi)."""


def _normalize_code(code: str) -> str:
    """Kodni normalizatsiya qiladi: trim + UPPERCASE — qidiruv/saqlash case-insensitive bo'lishi uchun."""
    return code.strip().upper()
