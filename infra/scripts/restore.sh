#!/usr/bin/env bash
#
# CHDPU — zaxiradan tiklash (rollback). TZ item 13.
# OGOHLANTIRISH: joriy baza va fayllar USTIGA yoziladi. Avval tekshirib oling.
#
# Foydalanish (server, repo ildizidan):
#   ./infra/scripts/restore.sh /srv/chdpu/backups/chdpu_db_2026-11-09_030000.dump \
#                              /srv/chdpu/backups/chdpu_storage_2026-11-09_030000.tar.gz
# Ikkinchi argument (storage) ixtiyoriy.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
COMPOSE_FILE="${COMPOSE_FILE:-$REPO_ROOT/infra/compose/docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-$REPO_ROOT/.env.prod}"

DB_FILE="${1:?Foydalanish: restore.sh <db.dump> [storage.tar.gz]}"
STORAGE_FILE="${2:-}"
[ -f "$DB_FILE" ] || { echo "Topilmadi: $DB_FILE" >&2; exit 1; }

if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
fi
PG_USER="${POSTGRES_USER:-chdpu}"
PG_DB="${POSTGRES_DB:-chdpu}"

dc() { docker compose -f "$COMPOSE_FILE" "$@"; }

echo "DIQQAT: '$PG_DB' bazasi quyidagidan tiklanadi va joriy ma'lumotlar o'chadi:"
echo "  DB:      $DB_FILE"
[ -n "$STORAGE_FILE" ] && echo "  Storage: $STORAGE_FILE"
printf "Davom etilsinmi? [yes/NO]: "
read -r ans
[ "$ans" = "yes" ] || { echo "Bekor qilindi."; exit 1; }

echo "[1/2] Bazani tiklash"
dc exec -T postgres pg_restore -U "$PG_USER" -d "$PG_DB" --clean --if-exists --no-owner <"$DB_FILE"

if [ -n "$STORAGE_FILE" ]; then
  [ -f "$STORAGE_FILE" ] || { echo "Topilmadi: $STORAGE_FILE" >&2; exit 1; }
  echo "[2/2] Fayllarni tiklash"
  dc exec -T api tar xzf - -C /app <"$STORAGE_FILE"
fi

echo "Tiklash tugadi. API'ni qayta ishga tushiring: docker compose -f \"$COMPOSE_FILE\" restart api"
