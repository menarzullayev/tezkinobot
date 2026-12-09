# Bot i18n — gettext/`.po` (ADR-019)

Bot UI copy is a gettext catalog, one `.po` per language under
`platform/backend/app/presentation/bot/locales/<code>/LC_MESSAGES/bot.po`. `uz` is the complete reference; ru/en/kk are fully
translated. **No uz fallback** (PO 2026-07-19): a key untranslated in the selected locale renders the SLUG (the key
itself) as a visible placeholder, NOT the uz text — so gaps are surfaced, not masked. Loader + `t()` live in
`app/presentation/bot/i18n.py`.

## The load-bearing details (non-obvious)

- **msgid = symbolic dotted key** (`login.code_used`), msgstr = the translation. This is why the ~247
  `t("key")` call sites never change — they are keys, not English source strings.
- **Empty msgstr must be ABSENT from the `.mo` for the slug to show.** Python `gettext` returns a catalog value
  even when it is `""` — so a kept-but-empty entry would render `""` (a blank message), not the slug. GNU `msgfmt`
  drops empty entries; Babel's `write_mo` drops empty *singulars* **but keeps empty plural forms**. So
  `i18n._compile_po` deletes every empty-translation message (singular *and* all-empty plural) before `write_mo`;
  then a missing key makes gettext echo the msgid → the slug. If you ever swap the compile step, keep this filter.
- **Unknown-key detection vs slug.** gettext echoes the msgid when a key is found in no catalog. `t()` raises
  `KeyError` only when the returned text equals the key **and** the key is not in the uz reference set
  (`_REFERENCE_KEYS`). A key that IS in the reference but untranslated in this locale echoes the msgid too → that
  is the intended SLUG placeholder (no raise). Do not "simplify" this to `text == key`.
- **No fallback chain.** `reload()` deliberately does NOT `add_fallback(uz)` — resolution is: selected locale's
  translation, else the slug (uz reference is complete, so uz never shows a slug). `_translation_for` still maps an
  *unknown locale* (not in the catalog set) to uz.
- **Locale comes from a contextvar**, `current_locale`, set per update by `LocaleMiddleware` (registered as an
  OUTER middleware on message/callback/pre_checkout so it wraps the funnel's auth middleware). `t()` reads it; no
  call site passes a locale. Default is always uz (anonymous / first contact) — **no auto `language_code`
  detection** (ADR-019: Telegram app language is often English, which would mis-detect).
- **`.mo` is a build artifact** (git-ignored). The loader auto-compiles `.po → .mo` at import when the `.mo` is
  missing or older than the `.po`, so dropping a new/edited `.po` and restarting just works. Prod may pre-compile.

## Per-user language

`User.language` (String(8), **nullable, ORM-default `'uz'`, NO server_default** → `alembic check` clean; NULL
reads as uz). Migration `0012_user_language`. `/language` command (`app/presentation/bot/usersettings.py`) shows one button
per `SUPPORTED_LOCALES`; button label = `t("language.native_name", locale=<that locale>)` so a new `.po` that
fills `language.native_name` auto-appears. `bot_common.resolve_user_locale` / `set_user_language` own the DB.

Naming gotcha: the settings router file is `usersettings.py`, **not** `settings.py` — `app/presentation/bot/__init__.py`
binds a module-level `settings = get_settings()` (the config object), which would shadow a `settings` submodule so
`from app.presentation.bot import settings` returns the config, not the router.

## Adding a language

`scripts/new_locale.sh <code>` scaffolds `locales/<code>/LC_MESSAGES/bot.po` (uz msgids, empty msgstrs, CLDR
plural header via Babel). Fill the msgstrs. `scripts/check_locales.py` (and `tests/test_i18n_coverage.py`) fail on
msgid drift / malformed `.po` and WARN on untranslated coverage. Plural-Forms per language: uz/en/kk 2-form
(`n != 1`), ru 3-form.
