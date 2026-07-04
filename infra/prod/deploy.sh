#!/bin/bash
# deploy.sh — Despliegue de CaseritoAI en Hetzner (un comando)
# Ejecutar desde el servidor: bash deploy.sh
#
# Primera vez: sigue el DEPLOY.md paso a paso antes de este script.
# Actualizaciones posteriores: solo ejecuta este script.

set -euo pipefail

REPO_DIR="/opt/caseritoai"
COMPOSE_FILE="infra/prod/docker-compose.prod.yml"
ENV_FILE="infra/prod/.env.prod"
IMAGE_NAME="caseritoai-api:latest"
BACKEND_DIR="$REPO_DIR/backend"

echo "────────────────────────────────────────────"
echo "  CaseritoAI — Deploy $(date '+%Y-%m-%d %H:%M')"
echo "────────────────────────────────────────────"

# ── 1. Actualizar código ───────────────────────────────────────────────────
echo "[1/5] Actualizando código..."
cd "$REPO_DIR"
git pull origin main

# ── 2. Construir imagen del backend ───────────────────────────────────────
echo "[2/5] Construyendo imagen Docker del backend..."
docker build \
  --tag "$IMAGE_NAME" \
  --file "$BACKEND_DIR/Dockerfile" \
  --no-cache \
  "$BACKEND_DIR"

# ── 3. Aplicar migraciones de base de datos ───────────────────────────────
echo "[3/5] Aplicando migraciones..."
docker compose \
  -f "$COMPOSE_FILE" \
  --env-file "$ENV_FILE" \
  run --rm api \
  alembic upgrade head

# ── 4. Reiniciar servicios con rolling restart ─────────────────────────────
echo "[4/5] Reiniciando servicios..."
docker compose \
  -f "$COMPOSE_FILE" \
  --env-file "$ENV_FILE" \
  up -d --remove-orphans

# ── 5. Verificar estado ────────────────────────────────────────────────────
echo "[5/5] Verificando estado..."
sleep 5
docker compose \
  -f "$COMPOSE_FILE" \
  --env-file "$ENV_FILE" \
  ps

# Health check simple
DOMAIN=$(grep "^DOMAIN=" "$ENV_FILE" | cut -d= -f2)
HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "https://$DOMAIN/health" || echo "error")

if [ "$HTTP_STATUS" = "200" ]; then
  echo ""
  echo "✅ Deploy exitoso — https://$DOMAIN está respondiendo"
else
  echo ""
  echo "⚠️  Health check retornó $HTTP_STATUS — revisa los logs:"
  echo "   docker compose -f $COMPOSE_FILE logs --tail=50 api"
fi

echo "────────────────────────────────────────────"
