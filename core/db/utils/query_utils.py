"""core query yordamchilari — legacy `query_utils`'dan FAQAT toza qismlar (ADR-003).

Legacy `handle_query_exception`/`add_audit_log_transactional` OLIB TASHLANGAN (audit OUT). `get_object_or_none`
audit error-path'siz sodda versiyada. Xatolar bare `raise` bilan yuqoriga chiqadi.
"""

import re
from typing import Any, Optional, Type

from sqlalchemy.ext.asyncio import AsyncSession


def normalize_search_query(query: str) -> str:
    """Qidiruv so'rovini normallashtiradi (kichik harf, trim, bo'shliqlarni siqish)."""
    normalized = query.lower().strip()
    return re.sub(r"\s+", " ", normalized)


async def get_object_or_none(session: AsyncSession, model: Type[Any], pk_value: Any) -> Optional[Any]:
    """PK bo'yicha obyekt yoki None (legacy'dagi audit error-path'siz)."""
    return await session.get(model, pk_value)
