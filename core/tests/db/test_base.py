from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


def test_base_has_own_metadata() -> None:
    from core.db.models.base import Base

    assert issubclass(Base, DeclarativeBase)
    assert isinstance(Base.metadata, MetaData)


def test_audit_mixin_columns() -> None:
    from core.db.models.base import AuditMixin

    for col in ("created_at", "updated_at", "created_by", "updated_by"):
        assert hasattr(AuditMixin, col)
