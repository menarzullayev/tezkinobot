"""SQLite ↔ Postgres parity hooks (registered on import).

core is expected to behave the same on SQLite (dev + production today) and Postgres (CI, ADR-004/006). Two
SQLite defaults break that promise in ways that are DATA bugs, not cosmetics, so both are corrected at
connect time:

* **Foreign keys are OFF by default.** Every `ON DELETE CASCADE` in the schema is inert, so deleting a title
  leaves orphan `favorites` / `resume` rows behind while Postgres cascades them. Enforcement is per-connection
  in SQLite, which is why this belongs in a connect hook rather than in the schema.
* **`lower()` is ASCII-only.** `ilike()` compiles to `lower(x) LIKE lower(?)` on SQLite, so a Cyrillic search
  is case-SENSITIVE there and case-insensitive on Postgres. For a catalog carrying Russian titles that is a
  user-visible difference: searching "звёздные" returned nothing while "Звёздные" matched. Overriding the SQL
  function fixes every `ilike()` at once instead of rewriting each query.

The listener is attached to the **Engine class**, not to one engine instance, on purpose: core's own engine
(`core.db.session`), the platform's separate core-store engine
(`platform/backend/app/infrastructure/core_store.py` builds its own `create_async_engine`) and every throwaway test engine
must all get the same behaviour. Importing `core.db` is enough to arm it.

Non-SQLite connections are left completely untouched.
"""

import inspect
import sqlite3
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.util import await_only

_MAX_UNWRAP_DEPTH = 5


def _raw_sqlite_connection(dbapi_connection: Any) -> sqlite3.Connection | None:
    """Unwrap a DBAPI connection down to the real `sqlite3.Connection`, or None if this is not SQLite.

    Under `sqlite+aiosqlite` the object handed to the event is an ``AsyncAdapt_aiosqlite_connection`` wrapping
    an ``aiosqlite.Connection`` wrapping the actual ``sqlite3.Connection``. We identify SQLite by *type*
    (`isinstance`) rather than by driver name, so an unrelated driver can never be probed by accident.
    """
    candidate = dbapi_connection
    for _ in range(_MAX_UNWRAP_DEPTH):
        if isinstance(candidate, sqlite3.Connection):
            return candidate
        for attr in ("driver_connection", "_conn", "connection"):
            nxt = getattr(candidate, attr, None)
            if nxt is not None and nxt is not candidate:
                candidate = nxt
                break
        else:
            return None
    return None


def _unicode_lower(value: Any) -> Any:
    """Unicode-aware `lower()`. Non-str (incl. SQL NULL → None) passes through so NULL stays NULL."""
    return value.lower() if isinstance(value, str) else value


def _unicode_upper(value: Any) -> Any:
    return value.upper() if isinstance(value, str) else value


def _register_case_folding(dbapi_connection: Any) -> None:
    """Install the Unicode `lower`/`upper` overrides on whichever connection object owns them.

    Under aiosqlite `create_function` is a coroutine and the real `sqlite3.Connection` lives in the driver's
    own thread, so it must be awaited rather than called across threads. SQLAlchemy runs this event inside a
    greenlet for async drivers, which is what makes `await_only` legal here. A synchronous sqlite3 driver
    returns None instead, so the same code path covers both.
    """
    driver = getattr(dbapi_connection, "driver_connection", None) or dbapi_connection
    for name, fn in (("lower", _unicode_lower), ("upper", _unicode_upper)):
        # deterministic=True lets SQLite use these inside indexes/constraints; both are pure functions.
        result = driver.create_function(name, 1, fn, deterministic=True)
        if inspect.isawaitable(result):
            await_only(result)


@event.listens_for(Engine, "connect")
def _apply_sqlite_compat(dbapi_connection: Any, connection_record: Any) -> None:
    if _raw_sqlite_connection(dbapi_connection) is None:
        return  # not SQLite — nothing to correct
    # PRAGMA goes through the DBAPI cursor, NOT the unwrapped sqlite3 handle: a sqlite3 connection is
    # thread-affine and aiosqlite keeps it in its own thread, so touching it here raises
    # "SQLite objects created in a thread can only be used in that same thread". The adapter routes for us.
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()
    _register_case_folding(dbapi_connection)
