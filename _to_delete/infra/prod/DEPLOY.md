> **[v2] OBSOLETO.** Despliegue antiguo en Hetzner/Caddy, ya no se usa. Producción corre en AWS Lambda (ver `README_DEPLOY.md`). Se conserva solo como referencia.

# Guía de Despliegue — CaseritoAI en Hetzner

**Costo total:** ~$5.50/mes  
**Servidor:** Hetzner CX22 (2 vCPU AMD, 4GB RAM, 40GB SSD)  
**Stack:** Docker Compose + Caddy (HTTPS automático) + PostgreSQL + Redis

---

## 1. Crear el servidor en Hetzner

1. Ir a [hetzner.com/cloud](https://www.hetzner.com/cloud) → crear cuenta
2. **New Server:**
   - Location: **Falkenstein** (FIN o FSN — sin costo extra)
   - Image: **Ubuntu 22.04**
   - Type: **CX22** (€3.79/mes — 2 vCPU, 4GB RAM)
   - SSH Key: agregar tu clave pública (recomendado)
   - Firewall: crear nuevo → abrir puertos **22, 80, 443**
3. Anotar la **IP pública** del servidor

---

## 2. Configurar DNS en Cloudflare

1. Ir a tu dominio en Cloudflare → DNS → Add Record:
   - Type: **A**
   - Name: `api` (o el subdominio que uses)
   - IPv4: la IP de Hetzner
   - Proxy: **desactivado (nube gris)** — necesario para que Caddy obtenga el certificado SSL
2. Esperar 2-5 minutos para que propague

> Después de obtener el certificado, puedes activar el proxy de Cloudflare para protección DDoS adicional. Cambia SSL/TLS mode a **"Full (strict)"** en Cloudflare antes de activarlo.

---

## 3. Configurar el servidor (primera vez)

```bash
# Conectarse al servidor
ssh root@<IP_DEL_SERVIDOR>

# Actualizar el sistema
apt update && apt upgrade -y

# Instalar Docker
curl -fsSL https://get.docker.com | sh

# Instalar Docker Compose plugin
apt install -y docker-compose-plugin git

# Verificar instalación
docker --version
docker compose version

# Crear directorio de trabajo
mkdir -p /opt/caseritoai /opt/backups/caseritoai

# Clonar el repositorio
cd /opt
git clone https://github.com/TU_USUARIO/caseritoai.git
cd caseritoai
```

---

## 4. Configurar variables de entorno

```bash
# Copiar la plantilla
cp infra/prod/.env.prod.example infra/prod/.env.prod

# Editar con los valores reales
nano infra/prod/.env.prod

# Generar SECRET_KEY segura:
python3 -c "import secrets; print(secrets.token_hex(32))"
```

---

## 5. Construir e iniciar los servicios

```bash
cd /opt/caseritoai

# Construir la imagen del backend
docker build -t caseritoai-api:latest ./backend

# Iniciar todos los servicios
docker compose -f infra/prod/docker-compose.prod.yml --env-file infra/prod/.env.prod up -d

# Ver que todo esté corriendo
docker compose -f infra/prod/docker-compose.prod.yml ps

# Ver logs en tiempo real
docker compose -f infra/prod/docker-compose.prod.yml logs -f
```

---

## 6. Correr las migraciones de base de datos

```bash
docker compose -f infra/prod/docker-compose.prod.yml --env-file infra/prod/.env.prod \
  run --rm api alembic upgrade head
```

---

## 7. Configurar backup automático diario

```bash
# Dar permisos de ejecución
chmod +x /opt/caseritoai/infra/prod/backup.sh
chmod +x /opt/caseritoai/infra/prod/deploy.sh

# Agregar al crontab (backup a las 3am todos los días)
crontab -e
# Agregar esta línea:
# 0 3 * * * /opt/caseritoai/infra/prod/backup.sh >> /var/log/caseritoai-backup.log 2>&1
```

---

## 8. Configurar monitoreo gratuito

1. Ir a [uptimerobot.com](https://uptimerobot.com) → crear cuenta gratuita
2. Add New Monitor:
   - Monitor Type: **HTTPS**
   - URL: `https://api.caseritoai.pe/health`
   - Monitoring Interval: **5 minutes**
3. Alert Contact: tu email o número de WhatsApp
4. Recibirás alerta si el servidor cae

---

## 9. Actualizar la app en producción

Cada vez que hagas cambios al backend:

```bash
# En el servidor
cd /opt/caseritoai
bash infra/prod/deploy.sh
```

El script hace automáticamente: git pull → build → migraciones → reinicio.

---

## Comandos útiles

```bash
# Ver logs del backend
docker compose -f infra/prod/docker-compose.prod.yml logs -f api

# Reiniciar solo el backend (sin rebuild)
docker compose -f infra/prod/docker-compose.prod.yml restart api

# Conectarse a PostgreSQL
docker compose -f infra/prod/docker-compose.prod.yml exec db psql -U caseritoai caseritoai

# Ver uso de memoria
docker stats --no-stream

# Hacer backup manual
bash /opt/caseritoai/infra/prod/backup.sh

# Restaurar backup
gunzip -c /opt/backups/caseritoai/db_FECHA.sql.gz | \
  docker compose -f infra/prod/docker-compose.prod.yml exec -T db \
  psql -U caseritoai caseritoai
```

---

## Resumen de costos mensuales

| Servicio | Proveedor | Costo |
|---|---|---|
| VPS CX22 | Hetzner | €3.79 (~$4.10) |
| Dominio .pe | Namecheap | $1.25 (pagado anual) |
| SSL/CDN/DNS | Cloudflare | $0 |
| Email | Resend | $0 (hasta 3k/mes) |
| Monitoreo | UptimeRobot | $0 |
| Backups | Local en VPS | $0 |
| OpenAI | Por negocio | $0 para ti |
| **Total** | | **~$5.35/mes** |
