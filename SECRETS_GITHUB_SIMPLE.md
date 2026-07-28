# AGREGAR SECRETS A GITHUB - SOLO FRONTEND

Solo necesitas agregar en **web_landing_caserito**

---

## 🔑 PASO POR PASO

### 1. Ir a GitHub Settings

```
https://github.com/tu-usuario/web_landing_caserito/settings/secrets/actions
```

### 2. Click en "New repository secret"

### 3. Agregar Secret 1

```
Name:  CULQI_PUBLIC_KEY
Value: pk_live_xxxxxxxxxxxxxxxxxxxx
```

Presionar **"Add secret"**

### 4. Agregar Secret 2

```
Name:  CULQI_SECRET_KEY
Value: sk_live_xxxxxxxxxxxxxxxxxxxx
```

Presionar **"Add secret"**

---

## ✅ VERIFICAR

Debería verse así:
```
✓ CULQI_PUBLIC_KEY    (1 day ago)
✓ CULQI_SECRET_KEY    (1 day ago)
```

---

## 🚀 HACER DEPLOY

```bash
cd web_landing_caserito

git add .
git commit -m "chore: agregar Culqi"
git push origin main
```

**Automáticamente:**
- CI/CD se ejecuta
- Build se realiza
- Deploy a GitHub Pages
- Tu sitio actualiza con los secrets

---

## ✅ LISTO

Con esto:
- ✓ https://caserito.hameraidata.com/ estará funcionando
- ✓ https://caserito.hameraidata.com/checkout mostrará el checkout de Culqi
- ✓ Puedes probar con tarjeta: 4111 1111 1111 1111
- ✓ Enviar URL a Culqi para afilación

