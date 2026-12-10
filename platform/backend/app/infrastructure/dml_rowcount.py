"""Affected-row count of an UPDATE/DELETE.

SQLAlchemy annotates ``session.execute`` as ``Result``, which has no ``rowcount``. For DML the runtime object is a
``CursorResult`` that always carries it, so the cast only narrows the static type; nothing changes at runtime.
"""

from typing import Any, cast

from sqlalchemy import CursorResult
from sqlalchemy.engine import Result


def dml_rowcount(result: Result[Any]) -> int:
    return cast(CursorResult[Any], result).rowcount
