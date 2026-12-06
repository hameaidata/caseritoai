#!/usr/bin/env bash
# =============================================================================
# [v2] Activa la caché de CloudFront SOLO para lo público e igual para todos.
#
# Uso (AWS CloudShell o cualquier bash con AWS CLI y permisos de admin sobre
# CloudFront). Sube este archivo a CloudShell (Actions → Upload file):
#   bash cloudfront_cache.sh                    # plan: muestra qué cambiaría, no toca nada
#   bash cloudfront_cache.sh aplicar            # crea la política (si falta) + el behavior
#   bash cloudfront_cache.sh verificar          # prueba X-Cache Miss → Hit en /planes
#   bash cloudfront_cache.sh revertir ~/cf-respaldo-AAAA-MM-DD-HHMMSS.json
#
# [APRENDE] Qué hace y por qué:
#   1. Crea una CACHE POLICY "caseritoai-respeta-origen" con DefaultTTL = 0.
#      Significa: "no cachees nada, SALVO que el backend lo pida con
#      Cache-Control: s-maxage=N". Así el backend (que sabe qué es público)
#      decide, y CloudFront nunca guarda por su cuenta un dato privado.
#      La clave de caché NO incluye headers, cookies ni query strings: todos
#      los usuarios comparten la misma copia (correcto solo para lo público).
#   2. Agrega un CACHE BEHAVIOR para /api/v1/suscripcion/planes (el único
#      endpoint público e igual para todos) que usa esa política. El behavior
#      por defecto (*) NO se toca: el resto de la API sigue sin caché.
#   3. Guarda un respaldo de la configuración para poder revertir.
# =============================================================================
set -euo pipefail

DIST="${DIST:-E2MM6GHUPO6D78}"
DOMINIO="${DOMINIO:-https://caseritoai.hameraidata.com}"
RUTA="/api/v1/suscripcion/planes"
NOMBRE_POLITICA="caseritoai-respeta-origen"
MODO="${1:-plan}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

verde() { printf '\033[32m%s\033[0m\n' "$*"; }
amarillo() { printf '\033[33m%s\033[0m\n' "$*"; }
rojo() { printf '\033[31m%s\033[0m\n' "$*"; }

politica_config() {
cat <<'JSON'
{
  "Name": "caseritoai-respeta-origen",
  "Comment": "CaseritoAI: cachea SOLO lo que el backend marca con Cache-Control s-maxage. Sin header = no cachea.",
  "DefaultTTL": 0,
  "MinTTL": 0,
  "MaxTTL": 3600,
  "ParametersInCacheKeyAndForwardedToOrigin": {
    "EnableAcceptEncodingGzip": true,
    "EnableAcceptEncodingBrotli": true,
    "HeadersConfig": {"HeaderBehavior": "none"},
    "CookiesConfig": {"CookieBehavior": "none"},
    "QueryStringsConfig": {"QueryStringBehavior": "none"}
  }
}
JSON
}

id_politica() {
  aws cloudfront list-cache-policies --type custom \
    --query "CachePolicyList.Items[?CachePolicy.CachePolicyConfig.Name=='${NOMBRE_POLITICA}'].CachePolicy.Id" --output text
}

# Transforma la configuración: agrega (o actualiza) el behavior de /planes.
transformar() {  # $1 = config actual (con ETag), $2 = id de política, $3 = salida
python3 - "$1" "$2" "$3" "$RUTA" <<'PY'
import json, sys
actual, politica, salida, ruta = sys.argv[1:5]
d = json.load(open(actual))["DistributionConfig"]
origen = d["DefaultCacheBehavior"]["TargetOriginId"]
nuevo = {
    "PathPattern": ruta,
    "TargetOriginId": origen,
    "ViewerProtocolPolicy": "redirect-to-https",
    "AllowedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"],
                       "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]}},
    "Compress": True,
    "CachePolicyId": politica,
    "SmoothStreaming": False,
    "FieldLevelEncryptionId": "",
    "TrustedSigners": {"Enabled": False, "Quantity": 0},
    "TrustedKeyGroups": {"Enabled": False, "Quantity": 0},
    "LambdaFunctionAssociations": {"Quantity": 0},
    "FunctionAssociations": {"Quantity": 0},
}
items = [b for b in (d.get("CacheBehaviors") or {}).get("Items", []) or [] if b["PathPattern"] != ruta]
previo = [b for b in (d.get("CacheBehaviors") or {}).get("Items", []) or [] if b["PathPattern"] == ruta]
items.insert(0, nuevo)  # los behaviors se evalúan en orden: el más específico primero
d["CacheBehaviors"] = {"Quantity": len(items), "Items": items}
json.dump(d, open(salida, "w"))
if previo and previo[0].get("CachePolicyId") == politica:
    print("SIN_CAMBIOS")
else:
    print(("ACTUALIZA" if previo else "AGREGA") + f" behavior {ruta} → origen {origen}, política {politica}")
    print(f"El behavior por defecto (*) NO cambia: sigue con caché {d['DefaultCacheBehavior'].get('CachePolicyId')}")
    print(f"Behaviors adicionales: {len(items) - 1} → {len(items)}" if not previo else f"Behaviors adicionales: {len(items)}")
PY
}

etag_de() { python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['ETag'])" "$1"; }

verificar() {
  echo "== Verificando caché en ${DOMINIO}${RUTA}"
  for i in 1 2 3; do
    h=$(curl -s -m 10 -o /dev/null -D - "${DOMINIO}${RUTA}" | tr -d '\r' || true)
    printf '  intento %s: %-28s age=%-4s cache-control=%s\n' "$i" \
      "$(echo "$h" | grep -i '^x-cache:' | cut -d' ' -f2-)" \
      "$(echo "$h" | grep -i '^age:' | cut -d' ' -f2)" \
      "$(echo "$h" | grep -i '^cache-control:' | cut -d' ' -f2-)"
    sleep 1
  done
  echo "  [APRENDE] Esperado con la v2 desplegada: 1° Miss (o Hit si ya estaba), luego 'Hit from cloudfront' con age creciente."
  echo "           Si cache-control sale vacío o 'no-store', el backend aún es v1: CloudFront NO cachea (DefaultTTL=0). Es seguro."
  echo "== Control: un endpoint privado NUNCA debe dar Hit"
  curl -s -o /dev/null -D - "${DOMINIO}/api/v1/auth/me" | tr -d '\r' | grep -iE '^x-cache:|^cache-control:' | sed 's/^/  /' || true
}

case "$MODO" in
  plan|aplicar)
    POL="$(id_politica)"
    if [ -z "$POL" ] || [ "$POL" = "None" ]; then
      if [ "$MODO" = aplicar ]; then
        politica_config > "$TMP/pol.json"
        POL=$(aws cloudfront create-cache-policy --cache-policy-config "file://$TMP/pol.json" --query "CachePolicy.Id" --output text)
        verde "Política ${NOMBRE_POLITICA} creada: $POL"
      else
        amarillo "Se CREARÍA la cache policy ${NOMBRE_POLITICA} (DefaultTTL 0, MaxTTL 3600, gzip+brotli, sin headers/cookies/query en la clave)"
        POL="(nueva-politica)"
      fi
    else
      echo "Política ${NOMBRE_POLITICA} ya existe: $POL"
    fi
    aws cloudfront get-distribution-config --id "$DIST" > "$TMP/actual.json"
    RESUMEN=$(transformar "$TMP/actual.json" "$POL" "$TMP/nuevo.json")
    echo "$RESUMEN"
    if [ "$RESUMEN" = "SIN_CAMBIOS" ]; then verde "Ya estaba aplicado. Nada que hacer."; exit 0; fi
    if [ "$MODO" = plan ]; then amarillo "Plan solamente. Para aplicar: bash $0 aplicar"; exit 0; fi
    RESPALDO=~/cf-respaldo-$(date +%F-%H%M%S).json
    cp "$TMP/actual.json" "$RESPALDO"
    echo "Respaldo guardado en $RESPALDO"
    aws cloudfront update-distribution --id "$DIST" --distribution-config "file://$TMP/nuevo.json" \
      --if-match "$(etag_de "$TMP/actual.json")" --query "Distribution.Status" --output text
    echo "Propagando a todos los edges (5-15 min)…"
    aws cloudfront wait distribution-deployed --id "$DIST"
    verde "Desplegado."
    verificar
    echo "Para revertir: bash $0 revertir $RESPALDO"
    ;;
  verificar)
    verificar
    ;;
  revertir)
    ARCH="${2:?Indica el archivo de respaldo: bash $0 revertir ~/cf-respaldo-....json}"
    python3 -c "import json,sys;json.dump(json.load(open(sys.argv[1]))['DistributionConfig'],open(sys.argv[2],'w'))" "$ARCH" "$TMP/rev.json"
    aws cloudfront get-distribution-config --id "$DIST" > "$TMP/actual.json"
    aws cloudfront update-distribution --id "$DIST" --distribution-config "file://$TMP/rev.json" \
      --if-match "$(etag_de "$TMP/actual.json")" --query "Distribution.Status" --output text
    aws cloudfront wait distribution-deployed --id "$DIST"
    verde "Revertido a $ARCH. (La cache policy se conserva; bórrala con: aws cloudfront delete-cache-policy --id <ID> --if-match <ETag>)"
    ;;
  *)
    rojo "Modo desconocido: $MODO (usa plan | aplicar | verificar | revertir ARCHIVO)"; exit 1 ;;
esac
