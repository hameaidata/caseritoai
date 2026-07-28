# TESTING CULQI - LOCAL

Tu backend ya tiene Culqi en GitHub Actions (líneas 69-70 del workflow).

Ahora vamos a hacer pruebas locales.

---

## 1️⃣ PREPARAR VARIABLES DE ENTORNO

Crear archivo `backend/.env.local` (o editar `backend/.env`):

```bash
# Culqi - Credenciales de prueba
CULQI_PUBLIC_KEY=pk_test_xxxxxxxxxxxxxxxxxxxx
CULQI_SECRET_KEY=sk_test_xxxxxxxxxxxxxxxxxxxx

# Otras variables que ya tienes
DATABASE_URL=postgresql+asyncpg://user:password@localhost/caseritoai
REDIS_URL=redis://localhost:6379
SECRET_KEY=tu_secret_key_aqui
DEBUG=true
```

---

## 2️⃣ LEVANTAR BACKEND LOCALMENTE

```bash
cd backend

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar servidor
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Debería verse:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete
```

---

## 3️⃣ PROBAR ENDPOINT DE CULQI

**Opción A: Con cURL**

```bash
curl -X POST http://localhost:8000/api/v1/suscripcion/pagar \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer tu_token_aqui" \
  -d '{
    "plan": "familiar",
    "token": "tkn_test_xxxx",
    "email": "test@example.com"
  }'
```

**Opción B: Con Python**

```python
import requests

response = requests.post(
    'http://localhost:8000/api/v1/suscripcion/pagar',
    json={
        'plan': 'familiar',
        'token': 'tkn_test_xxxx',
        'email': 'test@example.com'
    },
    headers={
        'Authorization': 'Bearer tu_token_aqui'
    }
)

print(response.json())
```

**Opción C: Con Swagger (recomendado)**

1. Ir a: http://localhost:8000/docs
2. Encontrar endpoint `/api/v1/suscripcion/pagar`
3. Click en "Try it out"
4. Llenar datos:
   ```json
   {
     "plan": "familiar",
     "token": "tkn_test_xxxx",
     "email": "test@example.com"
   }
   ```
5. Click "Execute"

---

## 4️⃣ OBTENER TOKEN DE PRUEBA DE CULQI

Para probar, necesitas un token real de Culqi. Opciones:

**Opción A: Usar el checkout de la web**

1. Ir a: https://caserito.hameraidata.com/checkout
2. Seleccionar plan
3. Ingresa tarjeta de prueba:
   ```
   Número: 4111 1111 1111 1111
   CVV: 123
   Exp: 12/2025 (cualquier fecha futura)
   Email: test@example.com
   ```
4. Culqi te retorna un token
5. Copiar el token y usarlo en las pruebas

**Opción B: Usar Postman/Insomnia**

1. Hacer POST a: `https://api.culqi.com/v2/tokens`
2. Headers:
   ```
   Authorization: Bearer pk_test_xxxx
   Content-Type: application/json
   ```
3. Body:
   ```json
   {
     "card_number": "4111111111111111",
     "cvv": "123",
     "expiration_month": 12,
     "expiration_year": 2025,
     "email": "test@example.com"
   }
   ```
4. Copiar `id` de la respuesta (es el token)

---

## 5️⃣ PRUEBA COMPLETA (STEP BY STEP)

### Paso 1: Obtener token de Culqi
```bash
curl -X POST https://api.culqi.com/v2/tokens \
  -H "Authorization: Bearer pk_test_xxxx" \
  -H "Content-Type: application/json" \
  -d '{
    "card_number": "4111111111111111",
    "cvv": "123",
    "expiration_month": 12,
    "expiration_year": 2025,
    "email": "test@example.com"
  }'

# Respuesta:
# { "object": "token", "id": "tkn_test_abc123..." }
```

### Paso 2: Copiar el token
```
tkn_test_abc123...
```

### Paso 3: Llamar a tu endpoint
```bash
curl -X POST http://localhost:8000/api/v1/suscripcion/pagar \
  -H "Content-Type: application/json" \
  -d '{
    "plan": "familiar",
    "token": "tkn_test_abc123...",
    "email": "test@example.com"
  }'

# Respuesta esperada:
# { "success": true, "plan": "familiar", "message": "Pago procesado" }
```

---

## 6️⃣ VERIFICAR EN BASE DE DATOS

```sql
-- Conectar a tu BD (Neon, RDS, local, etc.)
SELECT * FROM suscripciones ORDER BY fecha_creacion DESC LIMIT 1;

-- Debería ver:
-- id | negocio_id | plan | estado | fecha_inicio | fecha_fin | monto
-- 1  | 1          | familiar | activa | 2025-01-15 | 2025-02-15 | 29.90
```

---

## 🐛 TROUBLESHOOTING

### Error: "Culqi not configured"
```
Causa: CULQI_SECRET_KEY no está en .env
Solución: Agregar CULQI_SECRET_KEY a backend/.env
```

### Error: "Invalid token"
```
Causa: Token expirado o inválido
Solución: Generar nuevo token con Culqi API
```

### Error: "Plan not found"
```
Causa: Plan no existe en BD
Solución: Verificar que planes existen en tabla `suscripciones` o `configuracion_sistema`
```

### Error: "Payment declined"
```
Causa: Tarjeta de prueba rechazada
Solución: Usar tarjeta de prueba válida: 4111 1111 1111 1111
```

---

## ✅ CHECKLIST TESTING

- [ ] Backend levantado localmente
- [ ] Variables de Culqi en .env
- [ ] Token de prueba obtenido
- [ ] Endpoint `/api/v1/suscripcion/pagar` llamado exitosamente
- [ ] Respuesta: `{ "success": true, ... }`
- [ ] Suscripción registrada en BD
- [ ] Plan activo por 30 días

---

## 🔄 PRÓXIMOS PASOS

1. **Prueba local** con backend funcionando ✓
2. **Prueba en staging** (deploy a Lambda con `--stage dev`)
3. **Prueba en producción** (deploy a Lambda)
4. **Enviar URLs a Culqi** para validación final

Con esto, tu backend está **100% listo con Culqi**. 🚀

