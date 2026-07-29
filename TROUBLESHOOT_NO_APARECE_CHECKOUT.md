# TROUBLESHOOT: NO APARECE CHECKOUT EN APP

Cuando presionas suscribirse no aparece nada = WebView no carga.

---

## 🔍 DIAGNÓSTICO RÁPIDO

### 1. Verificar que backend está deployado

```bash
# Acceder a API Lambda
curl https://caseritoai.hameraidata.com/api/v1/suscripcion/

# Debería retornar algo (no error 404)
```

Si da error 404 o timeout → **Backend no está deployado**

---

### 2. Verificar que endpoint existe

```bash
curl -X POST https://caseritoai.hameraidata.com/api/v1/suscripcion/pagar \
  -H "Content-Type: application/json" \
  -d '{
    "plan": "familiar",
    "token": "test",
    "email": "test@test.com"
  }'

# Debería retornar error JSON (no 404)
# Ej: { "success": false, "error": "..." }
```

Si da 404 → **Endpoint no existe en backend**

---

### 3. Verificar secrets en GitHub Actions

**Ir a:** https://github.com/tu-usuario/caseritoai/actions

**Ver el último deploy:**
- Si está 🔴 en rojo → Falló (revisar logs)
- Si está 🟢 en verde → Éxito (pero falta verificar endpoint)

**Click en el workflow y ver logs para ver dónde falló**

---

## 🔧 SOLUCIONES

### Solución 1: Backend no está deployado

**Pasos:**

1. Ve a GitHub: **Actions → Deploy CaseritoAI a AWS Lambda**
2. Click en **"Run workflow"**
3. Selecciona **main**
4. Click **"Run workflow"**
5. Espera 10-15 minutos
6. Verifica que termina en verde ✓

---

### Solución 2: Secrets no configurados

**Pasos:**

1. Ve a: **Settings → Secrets and variables → Actions**
2. Verifica que existen:
   ```
   ✓ CULQI_PUBLIC_KEY
   ✓ CULQI_SECRET_KEY
   ✓ AWS_ACCESS_KEY_ID
   ✓ AWS_SECRET_ACCESS_KEY
   ✓ AWS_REGION
   ✓ DATABASE_URL
   ```
3. Si faltan, agregarlos
4. Hacer nuevo deploy (Run workflow)

---

### Solución 3: App no está actualizada

**Si backend está bien pero app no lo ve:**

1. En Play Store, busca **CaseritoAI**
2. Si hay actualización disponible, instalarla
3. O desinstalar y reinstalar la app

---

## 📱 VERIFICAR EN LA APP

Abre DevTools de Android (si tienes acceso):

```
Adb logcat | grep -i culqi
```

Debería ver:
```
Loading checkout: https://caserito.hameraidata.com/checkout
WebView loaded successfully
```

Si no aparece → El código no está llamando correctamente al checkout.

---

## ✅ CHECKLIST DE DEBUGGING

- [ ] Backend deployado (endpoint retorna JSON)
- [ ] Secrets configurados en GitHub
- [ ] GitHub Actions termina en verde ✓
- [ ] App está actualizada (reinstalada si es necesario)
- [ ] Usuario logueado correctamente
- [ ] Plan está en trial o pagado

---

## 🚨 PASOS PARA RESOLVER AHORA

### Paso 1: Verificar backend

```bash
# En terminal
curl https://caseritoai.hameraidata.com/api/v1/suscripcion/

# Si funciona → Verás response
# Si no funciona → Error 404 o timeout
```

**¿Qué viste?**

### Paso 2: Forzar deploy

1. Ve a GitHub → **Actions**
2. Selecciona **"Deploy CaseritoAI a AWS Lambda"**
3. Click **"Run workflow"**
4. Espera que termine (debe verse verde ✓)

### Paso 3: Actualizar app

1. Desinstala CaseritoAI de Play Store
2. Descárgala de nuevo
3. Intenta suscribirse

---

## 📋 RESPONDE

Para que pueda ayudarte mejor:

1. **¿Cuál es el error exacto?** (pantalla en blanco, error, etc.)
2. **¿El backend está deployado?** (curl al endpoint)
3. **¿Los secrets están en GitHub?** (Settings → Secrets)
4. **¿El deploy en Actions terminó en verde ✓?**

Con esa información puedo darte la solución exacta.

