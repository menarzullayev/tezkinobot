#!/usr/bin/env bash
# scripts/new_locale.sh <locale-code> — scaffold a new bot UI translation (ADR-019 bot i18n).
#
# Copies every msgid from the uz reference (`locales/uz/LC_MESSAGES/bot.po`) into
# `locales/<code>/LC_MESSAGES/bot.po` with EMPTY msgstrs for a translator to fill. Until translated, every empty
# msgstr falls back to uz at runtime (the loader compiles + chains the fallback), so the bot keeps working.
#
# Usage:  scripts/new_locale.sh tr        # scaffold Turkish
#         scripts/new_locale.sh <code>    # any code — a `.po` is all a new language needs (100+ scale)
set -euo pipefail

CODE="${1:-}"
if [[ -z "$CODE" ]]; then
  echo "usage: scripts/new_locale.sh <locale-code>   e.g. scripts/new_locale.sh tr" >&2
  exit 2
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCALES_DIR="$SCRIPT_DIR/../platform/backend/app/presentation/bot/locales"

python3 - "$CODE" "$LOCALES_DIR" <<'PY'
import os
import sys

from babel.messages.catalog import Catalog
from babel.messages.pofile import read_po

code, locales_dir = sys.argv[1], sys.argv[2]

ref_po = os.path.join(locales_dir, "uz", "LC_MESSAGES", "bot.po")
with open(ref_po, "rb") as fh:
    reference = read_po(fh)

# Plural-Forms + nplurals: use Babel's CLDR data for a known code; fall back to the generic 2-form otherwise
# (the translator adjusts the header for their language).
try:
    meta = Catalog(locale=code)
    plural_forms = meta.plural_forms
    nplurals = meta.num_plurals
except Exception:  # noqa: BLE001 — unknown/synthetic code: scaffold anyway with a generic plural header
    plural_forms = "nplurals=2; plural=(n != 1);"
    nplurals = 2
    print(f"note: '{code}' is not a known CLDR locale — using a generic 2-form plural; adjust Plural-Forms.",
          file=sys.stderr)


def po_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")


out = []
out.append(f"# Tezkino bot UI — {code} skeleton. TODO: translate (empty msgstr -> uz fallback).")
out.append("# msgid = symbolic dotted key (call sites unchanged); msgstr = translation.")
out.append('msgid ""')
out.append('msgstr ""')
out.append('"Project-Id-Version: tezkino-bot 1.0\\n"')
out.append('"Report-Msgid-Bugs-To: \\n"')
out.append(f'"Language: {code}\\n"')
out.append('"MIME-Version: 1.0\\n"')
out.append('"Content-Type: text/plain; charset=UTF-8\\n"')
out.append('"Content-Transfer-Encoding: 8bit\\n"')
out.append(f'"Plural-Forms: {plural_forms}\\n"')

prev_group = None
for message in reference:
    if not message.id:
        continue
    if isinstance(message.id, (list, tuple)):
        singular, plural = message.id[0], message.id[1]
        out.append("")
        out.append(f'msgid "{po_escape(singular)}"')
        out.append(f'msgid_plural "{po_escape(plural)}"')
        for i in range(nplurals):
            out.append(f'msgstr[{i}] ""')
        continue
    group = message.id.split(".", 1)[0]
    if group != prev_group:
        out.append("")
        prev_group = group
    out.append(f'msgid "{po_escape(message.id)}"')
    out.append('msgstr ""')

dest = os.path.join(locales_dir, code, "LC_MESSAGES", "bot.po")
if os.path.exists(dest):
    print(f"refusing to overwrite existing {dest}", file=sys.stderr)
    sys.exit(1)
os.makedirs(os.path.dirname(dest), exist_ok=True)
with open(dest, "w", encoding="utf-8") as fh:
    fh.write("\n".join(out) + "\n")
print(f"scaffolded {dest} ({sum(1 for m in reference if m.id)} msgids, empty). Translate the msgstrs.")
PY
