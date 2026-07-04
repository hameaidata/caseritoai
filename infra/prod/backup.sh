#!/bin/bash
# backup.sh — Backup diario de PostgreSQL
# Configurar como cronjob: crontab -e
#   0 3 * * * /opt/caseritoai/infra/prod/backup.sh >> /var/log/caseritoai-backup.log 2>&1
#
# Guarda los últimos 7 días de backups — suficiente para recuperarse de cualquier error.

set -euo pipefail

REPO_DIR="/opt/caseritoai"
COMPOSE_FILE="$REPO_DIR/infra/prod/docker-compose.prod.yml"
ENV_FILE="$REPO_DIR/infra/prod/.env.prod"
BACKUP_DIR="/opt/backups/caseritoai"
RETENTION_DAYS=7

# Cargar variables de entorno
source "$ENV_FILE" 2>/dev/null || true

FECHA=$(date '+%Y-%m-%d_%H-%M')
ARCHIVO="$BACKUP_DIR/db_$FECHA.sql.gz"

mkdir -p "$BACKUP_DIR"

echo "[$(date '+%Y-%m-%d %H:%M')] Iniciando backup..."

# pg_dump comprimido directamente
docker compose \
  -f "$COMPOSE_FILE" \
  --env-file "$ENV_FILE" \
  exec -T db \
  pg_dump -U "${DB_USER}" "${DB_NAME}" \
  | gzip > "$ARCHIVO"

TAMAÑO=$(du -sh "$ARCHIVO" | cut -f1)
echo "[$(date '+%Y-%m-%d %H:%M')] Backup guardado: $ARCHIVO ($TAMAÑO)"

# Eliminar backups más antiguos que RETENTION_DAYS días
find "$BACKUP_DIR" -name "db_*.sql.gz" -mtime +$RETENTION_DAYS -delete
TOTAL=$(ls "$BACKUP_DIR" | wc -l)
echo "[$(date '+%Y-%m-%d %H:%M')] Backups activos: $TOTAL (últimos $RETENTION_DAYS días)"
