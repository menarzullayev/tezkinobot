"""core/ ORM asosi — o'z DeclarativeBase/MetaData registry'si (ADR-003 D1).

Legacy `app.db.models.Base` va `platform/backend` Base'dan MUSTAQIL: IN modellar shu
Base'ni meros oladi va core.metadata'ga ro'yxatga tushadi. Baseline migratsiya
`target_metadata = core Base.metadata`.
"""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Barcha core domain modellarining asosiy klassi (core-owned registry)."""


class AuditMixin:
    """Umumiy audit maydonlari. `created_by`/`updated_by` core-owned `users.telegram_id`'ga FK."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        comment="Yozuv yaratilgan vaqt (UTC)",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
        comment="Oxirgi yangilanish vaqti (UTC)",
    )
    created_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.telegram_id", ondelete="SET NULL"),
        nullable=True,
        comment="Yozuvni yaratgan foydalanuvchi telegram_id",
    )
    updated_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.telegram_id", ondelete="SET NULL"),
        nullable=True,
        comment="Yozuvni oxirgi tahrirlagan foydalanuvchi telegram_id",
    )
