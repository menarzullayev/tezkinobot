# Lessons Learned

Institutional knowledge from correctness/security incidents. Newest first.

## 2026-07-17 — DB-flexible core: enum + FTS bugs hid behind a DDL-only CI

Context: core made DB-agnostic (Postgres/SQLite). A code review found HIGH-severity Postgres-only bugs
that all local + CI gates missed. Root cause: **the gates exercised DDL only, never a single ORM DML
round-trip on the real target DB.**

1. **DDL round-trip ≠ verified.** `alembic upgrade→downgrade→upgrade` proves the schema builds/reverses,
   but says nothing about whether the ORM can actually **insert/read/query** against it. A migration and
   its models can build fine yet be mutually incompatible. → Always add an **ORM insert→read→search** smoke
   on the real target dialect (`scripts/pg_orm_smoke.py` + `core/tests/test_orm_roundtrip.py`).

2. **SQLAlchemy `Enum` persists the member NAME, not `.value`.** `SQLEnum(MyEnum)` stores `'MOVIE'`, but our
   migration + `content_type: str` DTO use the lowercase `.value` `'movie'`. On Postgres native enums the
   ORM insert then fails (`invalid input value for enum`). Fix: `values_callable=lambda e: [m.value for m in e]`.
   The ORM and the migration MUST agree on the stored representation.

3. **FTS regconfig must be a literal, not a bound param.** `func.to_tsvector(lang_param, …)` renders the
   regconfig as `%(param)s`; a functional GIN index built with a literal `'pg_catalog.english'` can never
   match it (→ seq scan), and `to_tsvector(text_param, …)` can fail resolution. Use a fixed literal that
   exactly matches the index expression. Verify with `EXPLAIN` (force `enable_seqscan=off`).

4. **NULL breaks concatenated FTS.** `title || ' ' || description` is NULL when `description` is NULL, so the
   row is invisible to both the index and the query. Use `COALESCE(description,'')` in **both**, and keep the
   fallback (ILIKE) branch searching the same columns so results don't diverge by dialect.

5. **Don't couple the FTS text-search config to a content field.** Using the `language` filter value as the
   regconfig means `language='uz'` → `text search configuration "uz" does not exist`. Keep the regconfig
   fixed/whitelisted, decoupled from row data.

6. **`alembic check` is not a usable core drift gate here.** On Postgres it floods on column comments the
   hand-written baseline omits + the non-reflectable functional FTS index. The ORM round-trip smoke is the
   stronger, reliable gate for core. (Platform's `alembic check` is clean — no comments/functional indexes.)

7. **Naive vs aware datetime is a per-store contract.** Platform `DateTime` columns are naive; core uses
   `DateTime(timezone=True)`. Each is internally consistent, but mixing an aware value into a naive comparison
   raises `TypeError`. When platform modules start consuming core, normalize at the boundary. `utcnow()`
   (naive) preserved platform semantics without the `datetime.utcnow()` deprecation.

8. **Non-empty "safe-looking" secret defaults fail open.** `jwt_secret="change-me-in-production"` boots and
   "works", so a misconfigured prod silently accepts forged tokens. Prefer fail-closed (empty default +
   startup guard) — added a production `model_validator`.

Process note: three parallel review agents (security/integration/reviewer) ran on the session diff; the
adversarial code review is what caught #1–#5. Delegated review is worth its cost on correctness-critical DB work.
