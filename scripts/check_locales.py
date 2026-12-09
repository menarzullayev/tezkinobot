#!/usr/bin/env python3
"""Bot i18n coverage + drift check (ADR-019 §6) — standalone CLI mirror of tests/test_i18n_coverage.py.

For every supported locale `.po`:
  * FAIL on a malformed `.po` (parse error) or msgid DRIFT (a key uz doesn't have, or a uz key missing);
  * WARN on untranslated (empty) msgstrs — an untranslated key renders the slug placeholder (no uz fallback,
    PO 2026-07-19), so this is reported, not blocked.

Exit code 0 = OK (warnings allowed), 1 = drift/malformed.

Usage:  python3 scripts/check_locales.py
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_BACKEND = os.path.join(_ROOT, "platform", "backend")
for _p in (_BACKEND, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if f"{_p}/core/src" not in sys.path:
        sys.path.insert(0, f"{_p}/core/src")

from app.presentation.bot import i18n  # noqa: E402
from babel.messages.pofile import read_po  # noqa: E402


def main() -> int:
    reference = i18n.DEFAULT_LOCALE
    reference_ids = i18n.po_message_ids(reference)
    failed = False

    for locale in sorted(i18n.SUPPORTED_LOCALES):
        po = i18n._locale_dir(locale) / i18n._PO_NAME
        try:
            with po.open("rb") as fh:
                catalog = read_po(fh, abort_invalid=True)
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL {locale}: malformed .po ({exc})")
            failed = True
            continue

        ids = {m.id for m in catalog if m.id}
        drift = ids - reference_ids
        missing = reference_ids - ids
        if drift:
            print(
                f"FAIL {locale}: msgids not in uz reference (drift): {sorted(map(str, drift))}"
            )
            failed = True
        if missing and locale != reference:
            print(
                f"FAIL {locale}: msgids missing vs uz reference: {sorted(map(str, missing))}"
            )
            failed = True

        total = untranslated = 0
        for message in catalog:
            if not message.id:
                continue
            total += 1
            string = message.string
            translated = (
                any(string) if isinstance(string, (list, tuple)) else bool(string)
            )
            if not translated:
                untranslated += 1
        if untranslated and locale != reference:
            print(
                f"warn {locale}: {untranslated}/{total} untranslated (renders the slug placeholder)"
            )
        elif locale == reference:
            print(f"ok   {locale}: reference, {total} keys")
        else:
            print(f"ok   {locale}: {total}/{total} translated")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
