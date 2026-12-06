> **[v2] DOCUMENTO OBSOLETO (histórico).** Describe un plan con ECS Fargate + RDS + ElastiCache que **nunca fue la arquitectura en producción**. La arquitectura real es AWS Lambda (`caseritoai-api` + `caseritoai-ws`) + CloudFront + Neon + DynamoDB + API Gateway WebSocket: ver `README_DEPLOY.md` y `CHANGELOG_V2.md`.

# Arquitectura AWS — CaseritoAI
## Principio: escalar poco a poco, minimizar costo inicial

---

## Fase 1 — Arranque (0-500 negocios) ~$30-50/mes

```
Internet
   │
   ▼
[Application Load Balancer] ──── free tier eligible
   │
   ▼
[ECS Fargate] — 1 tarea: 0.25 vCPU / 512MB RAM (~$8/mes)
   │              (sube a 2 tareas automático si CPU > 70%)
   ▼
[RDS PostgreSQL t3.micro] ──── ~$15/mes (Multi-AZ: NO en fase 1)
   │
[ElastiCache Redis t3.micro] ── ~$12/mes (para rate limiting)

[S3] ── reportes PDF/Excel ───── pago por uso (~$0.02/mes)
[ECR] ── imágenes Docker ──────── gratis hasta 500MB
```

**Costo estimado Fase 1: ~$35-50/mes**

---

## Fase 2 — Crecimiento (500-5,000 negocios) ~$100-200/mes

```
[ALB]
  │
[ECS Fargate] — Auto-scaling: 1-4 tareas según carga
  │              Desired: 2 tareas (alta disponibilidad)
  ▼
[RDS PostgreSQL t3.small] ── Multi-AZ habilitado
  │
[ElastiCache Redis t3.small]
  │
[S3 + CloudFront] ── CDN para reportes
[CloudWatch] ── alertas y métricas
```

**Costo estimado Fase 2: ~$120-200/mes**

---

## Fase 3 — Escala (5,000+ negocios) ~$400+/mes

```
[Route 53] → [WAF] → [ALB]
                        │
              [ECS Fargate] — 4-10 tareas
                        │
              [RDS PostgreSQL r6g.large] — Multi-AZ + réplica lectura
                        │
              [ElastiCache Redis Cluster]
                        │
              [SQS] ── cola para procesamiento async de voz/IA
              [Lambda] ── procesamiento de reportes pesados
```

---

## Servicios AWS usados y por qué

| Servicio | Rol | Por qué |
|----------|-----|---------|
| ECS Fargate | Ejecutar la API FastAPI | Sin gestionar servidores, auto-scaling |
| RDS PostgreSQL | Base de datos principal | Managed, backups automáticos |
| ElastiCache Redis | Rate limiting, caché de sesiones | Rápido, sin estado en la API |
| S3 | Reportes PDF/Excel | Barato, duradero, escalable |
| ALB | Load balancer | Health checks, HTTPS, distribución |
| ECR | Registro de imágenes Docker | Nativo con ECS |
| CloudWatch | Logs y métricas | Ver errores, alertas de costo |
| Route 53 | DNS | Dominio → ALB |
| ACM | Certificado SSL gratis | HTTPS en ALB |

---

## Variables de entorno en AWS

Usar **AWS Systems Manager Parameter Store** (SSM) para secretos:
- `/caseritoai/prod/OPENAI_API_KEY`
- `/caseritoai/prod/CULQI_SECRET_KEY`
- `/caseritoai/prod/DATABASE_URL`
- `/caseritoai/prod/SECRET_KEY`

ECS lee los parámetros al arrancar cada tarea. **NUNCA** poner secretos en variables de entorno plain text ni en el código.

---

## Despliegue inicial paso a paso

```bash
# 1. Crear repositorio ECR
aws ecr create-repository --repository-name caseritoai-api

# 2. Build y push imagen
docker build -t caseritoai-api ./backend
docker tag caseritoai-api:latest <account>.dkr.ecr.us-east-1.amazonaws.com/caseritoai-api:latest
docker push <account>.dkr.ecr.us-east-1.amazonaws.com/caseritoai-api:latest

# 3. Crear cluster ECS
aws ecs create-cluster --cluster-name caseritoai

# 4. Crear RDS PostgreSQL
aws rds create-db-instance \
  --db-instance-identifier caseritoai-db \
  --db-instance-class db.t3.micro \
  --engine postgres \
  --engine-version 16 \
  --master-username caseritoai \
  --master-user-password <password> \
  --allocated-storage 20 \
  --no-publicly-accessible

# 5. Aplicar migraciones
alembic upgrade head

# 6. Crear Task Definition ECS con imagen ECR
# (usar consola AWS o terraform)

# 7. Crear Service ECS con ALB
```

---

## Métricas de negocio a monitorear (CloudWatch Dashboard)

- `negocios_registrados_total` — cuántos negocios usan la app
- `negocios_trial` — en periodo de prueba
- `negocios_suscritos` — pagando
- `operaciones_por_hora` — carga de la API
- `conversion_trial_a_pago` — % que pagan después del trial
- `ingreso_mensual_soles` — MRR
