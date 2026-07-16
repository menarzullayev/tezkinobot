#!/usr/bin/env bash
# Python fayllarni ruff bilan format qiladi; ruff yo'q bo'lsa yoki xato bo'lsa — jim o'tadi.
command -v ruff >/dev/null 2>&1 || exit 0
ruff format . >/dev/null 2>&1 || true
exit 0
