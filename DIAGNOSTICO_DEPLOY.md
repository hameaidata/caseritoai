# DIAGNOSTICAR POR QUÉ NO HAY DEPLOY

## 🔍 CHECKLIST DE DIAGNÓSTICO

### 1. Verificar que secrets están configurados

Ve a: **Settings → Secrets and variables → Actions**

Debería ver:
```
✓ CULQI_PUBLIC_KEY
✓ CULQI_SECRET_KEY
✓ AWS_ACCESS_KEY_ID
✓ AWS_SECRET_ACCESS_KEY
✓ AWS_REGION
✓ DATABASE_URL
```

**Si faltan secrets → El workflow no corre**

---

### 2. Revisar último commit

En GitHub, mira el último commit:
- "feat: Culqi integration" (hace 14 minutos)

Debería haber un checkmark ✓ verde o una cruz ✗ roja al lado.

**Si hay cruz roja → El workflow falló**

---

### 3. Ver Actions

Ve a: **Actions** (pestaña en GitHub)

Debería ver:
```
Deploy CaseritoAI a AWS Lambda  (en progreso o completado)
```

**Si no aparece → Verifica el archivo deploy-caseritoai.yml**

---

## 🔧 POSIBLES PROBLEMAS

### Problema 1: Secrets no configurados

**Síntoma:** No aparecen secrets en Settings

**Solución:**
```
1. Ve a Settings → Secrets and variables → Actions
2. Click "New repository secret"
3. Agregar todos los secrets necesarios
```

### Problema 2: Archivo .yml dañado

**Síntoma:** Workflow no aparece en Actions

**Solución:**
Verifica que `.github/workflows/deploy-caseritoai.yml` existe y tiene sintaxis correcta

```yaml
name: Deploy CaseritoAI a AWS Lambda
on:
  push:
    branches: [main]
```

### Problema 3: Cambios no tocaron los paths requeridos

**Síntoma:** Commit se hizo pero el workflow no se ejecutó

**Ver en deploy-caseritoai.yml:**
```yaml
on:
  push:
    branches: [main]
    paths:
      - "backend/**"
      - ".github/workflows/deploy-caseritoai.yml"
```

**Solución:** El commit debe modificar archivos en `backend/` o `.github/workflows/`

---

## ✅ SOLUCIÓN RÁPIDA

### Opción A: Trigger manual

1. Ve a **Actions**
2. Selecciona **"Deploy CaseritoAI a AWS Lambda"**
3. Click en **"Run workflow"**
4. Selecciona **main branch**
5. Click **"Run workflow"**

Esto ejecuta el deploy manualmente sin necesidad de nuevo commit.

### Opción B: Hacer commit en backend

```bash
# [v2] NO hagas esto: ensucia el código (y la ruta correcta sería
# backend/app/main.py). Usa la Opción A (Run workflow) para re-desplegar.

git add .
git commit -m "chore: trigger deploy with Culqi secrets"
git push origin main
```

Esto dispara el workflow automáticamente.

---

## 📊 VERIFICAR STATUS

### En GitHub UI

1. Ve a **Actions**
2. Busca el workflow más reciente
3. Verifica el status:
   - 🟡 En progreso (amarillo)
   - 🟢 Completado (verde)
   - 🔴 Falló (rojo)

### Clicky en el workflow

Para ver detalles:
1. Click en el workflow
2. Ver los "jobs" (pasos)
3. Ver dónde falló (si es que falló)

---

## 🐛 ERRORES COMUNES

### "Resource does not exist"
```
Causa: Secrets configurados incorrectamente
Solución: Verificar que AWS_ACCESS_KEY_ID y AWS_SECRET_ACCESS_KEY son correctos
```

### "Permission denied"
```
Causa: GitHub token o credenciales de AWS no tienen permisos
Solución: Verificar que los secrets tienen permisos en AWS
```

### "No such file or directory: Dockerfile.lambda"
```
Causa: Ruta del archivo incorrecto
Solución: Verificar que backend/Dockerfile.lambda existe
```

---

## ✅ PASOS A SEGUIR AHORA

1. **Verificar que todos los secrets existen en GitHub**
   ```
   Settings → Secrets and variables → Actions
   ```

2. **Si faltan secrets, agregarlos:**
   ```
   CULQI_PUBLIC_KEY = pk_live_xxx
   CULQI_SECRET_KEY = sk_live_xxx
   (y otros que ya tengas)
   ```

3. **Trigger manual del deploy:**
   ```
   Actions → Deploy CaseritoAI → Run workflow
   ```

4. **Esperar a que termine (10-15 minutos)**

5. **Verificar que fue exitoso (status verde ✓)**

---

## 📋 CHECKLIST FINAL

- [ ] Verificar que secrets existen
- [ ] Trigger manual el deploy
- [ ] Esperar a que termine
- [ ] Ver status verde ✓
- [ ] Verificar que Lambda se actualizó
- [ ] Probar en Play Store

**Con esto el deploy debe funcionar.** ✅

