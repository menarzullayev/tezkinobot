#!/usr/bin/env bash
# Kunlik Postgres dump (cron: 0 3 * * * /opt/tezkino/backup-postgres.sh)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT/.env.prod}"
OUT_DIR="${BACKUP_DIR:-/var/backups/tezkino}"
KEEP_DAYS="${KEEP_DAYS:-14}"

# shellcheck disable=SC1090
set -a; source "$ENV_FILE"; set +a

mkdir -p "$OUT_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
FILE="$OUT_DIR/tezkino-${STAMP}.sql.gz"

docker compose -f "$ROOT/docker-compose.prod.yml" --env-file "$ENV_FILE" exec -T db \
  pg_dump -U "${POSTGRES_USER}" "${POSTGRES_DB}" | gzip -9 > "$FILE"

# Core store (alohida DB)
if [[ -n "${POSTGRES_DB_CORE:-}" ]]; then
  docker compose -f "$ROOT/docker-compose.prod.yml" --env-file "$ENV_FILE" exec -T db \
    pg_dump -U "${POSTGRES_USER}" "${POSTGRES_DB_CORE}" | gzip -9 > "$OUT_DIR/tezkino-core-${STAMP}.sql.gz"
fi

find "$OUT_DIR" -name 'tezkino-*.sql.gz' -mtime "+$KEEP_DAYS" -delete
echo "Wrote $FILE"
