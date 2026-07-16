"""core-owned foydalanuvchi identity (ADR-003 D3).

Ozg'in identity: telegram_id (PK) + find/watch/resume/favorites uchun kerakli minimal maydonlar.
Legacy User'ning OUT qismlari OLIB TASHLANGAN: `status`/`permission_level` (OUT enum), `referrer_id`,
`error_link_complaint_unix`, 9 ta OUT relationship (subscriptions/transactions/notifications/feedbacks/
ratings/preferences/audit_logs/user_activities/search_history) va `get_localized_text`.
`favorites`/`resume_positions` relationship'lari Task 7'da qo'shiladi.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from core.db.models.base import AuditMixin, Base


class User(Base, AuditMixin):
    """Foydalanuvchi identity (core-owned, telegram_id PK)."""

    __tablename__ = "users"
    __table_args__ = {"comment": "Foydalanuvchi identity (core-owned)"}

    telegram_id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False, comment="Telegram foydalanuvchi IDsi (PK)."
    )
    first_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="Ism.")
    last_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="Familiya.")
    username: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True, comment="Telegram username.")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="Foydalanuvchi faolmi.")
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
        comment="Oxirgi faollik vaqti (UTC).",
    )

    def __repr__(self) -> str:
        return f"<User(telegram_id={self.telegram_id}, username='{self.username or 'N/A'}')>"
