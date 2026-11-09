#!/usr/bin/env bash
#
# CHDPU — to'liq zaxira: PostgreSQL bazasi + yuklangan fayllar (apistorage).
# Har yangilanish (deploy) OLDIDAN ishga tushiring. TZ item 13.
#
# Foydalanish (server, repo ildizidan):
#   ./infra/scripts/backup.sh
#
# Sozlash (env orqali, ixtiyoriy):
#   BACKUP_DIR       — zaxiralar papkasi (default: /srv/chdpu/backups)
#   RETENTION_DAYS   — necha kun saqlash (default: 14)
#   COMPOSE_FILE     — compose fayl (default: infra/compose/docker-compose.prod.yml)
#   ENV_FILE         — .env fayl (default: .env.prod)
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$REPO_ROOT/infra/compose/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-$REPO_ROOT/.env.prod}"
BACKUP_DIR="${BACKUP_DIR:-/srv/chdpu/backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

# POSTGRES_* ni .env.prod dan o'qiymiz (bo'lsa) — compose bilan bir xil qiymatlar.
if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi
PG_USER="${POSTGRES_USER:-chdpu}"
PG_DB="${POSTGRES_DB:-chdpu}"

dc() { docker compose -f "$COMPOSE_FILE" "$@"; }

TS="$(date +%Y-%m-%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"
DB_FILE="$BACKUP_DIR/chdpu_db_${TS}.dump"
STORAGE_FILE="$BACKUP_DIR/chdpu_storage_${TS}.tar.gz"

echo "[1/3] PostgreSQL zaxirasi -> $DB_FILE"
# -Fc: custom format (pg_restore bilan tiklanadi, siqilgan)
dc exec -T postgres pg_dump -U "$PG_USER" -d "$PG_DB" -Fc >"$DB_FILE"

echo "[2/3] Yuklangan fayllar zaxirasi -> $STORAGE_FILE"
dc exec -T api tar czf - -C /app storage >"$STORAGE_FILE"

echo "[3/3] ${RETENTION_DAYS} kundan eski zaxiralarni tozalash"
find "$BACKUP_DIR" -maxdepth 1 -name 'chdpu_db_*.dump' -mtime +"$RETENTION_DAYS" -delete
find "$BACKUP_DIR" -maxdepth 1 -name 'chdpu_storage_*.tar.gz' -mtime +"$RETENTION_DAYS" -delete

echo "Tayyor:"
echo "  DB:      $DB_FILE ($(du -h "$DB_FILE" | cut -f1))"
echo "  Storage: $STORAGE_FILE ($(du -h "$STORAGE_FILE" | cut -f1))"
