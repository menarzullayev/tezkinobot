"""core DB qatlami — o'z registry'si (Base/MetaData), modellar, query'lar, session.

`sqlite_compat` shu yerda import qilinadi: u Engine **klassiga** connect-listener bog'laydi, ya'ni core'ning
o'z engine'i ham, platformaning alohida core-store engine'i ham (`platform/backend/app/core_store.py` o'z
`create_async_engine`ini quradi), testlardagi vaqtinchalik engine'lar ham bir xil xatti-harakatga ega bo'ladi:
FK majburlash + Unicode `lower`. `core.db` ni import qilish kifoya — alohida chaqiruv kerak emas.
"""

from core.db import sqlite_compat as sqlite_compat  # noqa: F401 — import = listener'ni armlash
