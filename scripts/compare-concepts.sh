#!/usr/bin/env bash
# Tezkino — uchala frontend konseptini birdan ishga tushiradi.
#   A «Afisha» → http://localhost:5181
#   B «Kod»    → http://localhost:5182
#   C «Arxiv»  → http://localhost:5183
# Ctrl+C uchalasini ham to'xtatadi.

set -uo pipefail

ROOT=/home/nsn/Telegram/tezkinobot
# Haqiqiy JSON API. tezkino.bugvector.uz faqat SPA'ni beradi (u /api/* ga index.html qaytaradi).
API=https://api.bugvector.uz

declare -A PORTS=( [a]=5181 [b]=5182 [c]=5183 )
declare -A NAMES=( [a]="A «Afisha»" [b]="B «Kod»" [c]="C «Arxiv»" )

pids=()
cleanup() { echo; echo "To'xtatilmoqda…"; kill "${pids[@]}" 2>/dev/null; wait 2>/dev/null; }
trap cleanup INT TERM EXIT

for k in a b c; do
    app="$ROOT/.claude/worktrees/concept-$k/platform/cinema"
    if [[ ! -d "$app" ]]; then
        echo "!! ${NAMES[$k]} — worktree topilmadi: $app"
        continue
    fi
    ( cd "$app" && VITE_PROXY_TARGET="$API" npm run dev -- --port "${PORTS[$k]}" --strictPort ) \
        >"/tmp/tezkino-concept-$k.log" 2>&1 &
    pids+=($!)
    echo "${NAMES[$k]}  →  http://localhost:${PORTS[$k]}   (log: /tmp/tezkino-concept-$k.log)"
done

echo
echo "Uchala server ko'tarilmoqda. To'xtatish uchun Ctrl+C."
wait
