#!/usr/bin/env bash
# EP-4 cron entrypoint: trigger continue-watching reminders.
#
# Delivery happens INSIDE the running app process (that's where the pyrogram bot client is connected), so this
# cron simply POSTs to the ADMIN_TOKEN-gated in-app endpoint rather than sending itself. As of reliability
# quick-win #4 that POST now ENQUEUES a durable notification job (returns immediately with {"status":"enqueued"})
# and an in-process worker delivers it restart-safely — so a slow/large run no longer risks a curl timeout or a
# lost trigger. Schedule e.g. daily:
#
#   0 10 * * *  ADMIN_TOKEN=<token> /home/nsn/Telegram/tezkinobot/scripts/run_reminders.sh >> /var/log/tezkino-reminders.log 2>&1
#
# Env: ADMIN_TOKEN (required), TEZKINO_API (default http://127.0.0.1:8020), REMINDER_STALE_DAYS (default 3).
set -euo pipefail

BASE="${TEZKINO_API:-http://127.0.0.1:8020}"
TOKEN="${ADMIN_TOKEN:?ADMIN_TOKEN env required}"
STALE="${REMINDER_STALE_DAYS:-3}"

curl -fsS -X POST "${BASE}/api/admin/notify/run-reminders?stale_days=${STALE}" \
  -H "Authorization: Bearer ${TOKEN}"
echo
