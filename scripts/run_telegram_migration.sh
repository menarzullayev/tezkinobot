#!/usr/bin/env bash
# Long-running Telegram storage migration (resume-safe). See docs/process/telegram-migration-ops.md
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
ENV_FILE="${TEZKINO_ENV:-$REPO/platform/backend/.env}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi
export API_BASE="${API_BASE:-http://127.0.0.1:8100}"
LOG_DIR="${TELEGRAM_MIGRATE_LOG_DIR:-$REPO/data/migration/telegram/logs}"
mkdir -p "$LOG_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
LOG="$LOG_DIR/batch-$STAMP.log"
exec >>"$LOG" 2>&1
echo "=== telegram migration start $(date -Is) pid=$$ ==="
echo "api=$API_BASE limit=${MIGRATE_LIMIT:-10571} allow_transcode=${MIGRATE_ALLOW_TRANSCODE:-1}"
EXTRA=()
if [[ "${MIGRATE_ALLOW_TRANSCODE:-1}" == "1" ]]; then
  EXTRA+=(--allow-transcode)
fi
python3 "$REPO/scripts/batch_telegram_migrate.py" \
  --api-base "$API_BASE" \
  run \
  --limit "${MIGRATE_LIMIT:-10571}" \
  --resume \
  --sleep "${MIGRATE_SLEEP_SEC:-3}" \
  "${EXTRA[@]}"
echo "=== telegram migration end $(date -Is) exit=$? ==="
