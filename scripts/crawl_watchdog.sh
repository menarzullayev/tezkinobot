#!/usr/bin/env bash
# Keep AsilMedia crawl running; resumes via progress.json
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/data/asilmedia/watchdog.log"
mkdir -p "$ROOT/data/asilmedia"
echo "$(date -Is) watchdog start" >>"$LOG"
while true; do
  if ! pgrep -f "python3 scripts/crawl_asilmedia.py" >/dev/null 2>&1; then
    echo "$(date -Is) restart crawl" >>"$LOG"
    (
      cd "$ROOT"
      python3 scripts/crawl_asilmedia.py >>"$ROOT/data/asilmedia/crawl.log" 2>&1
      echo "$(date -Is) crawl exited $?" >>"$LOG"
    )
  fi
  sleep 25
done
