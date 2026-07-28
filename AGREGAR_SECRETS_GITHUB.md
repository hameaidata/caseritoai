# AGREGAR SECRETS A GITHUB - GUÍA RÁPIDA

## 🔑 SECRETS QUE NECESITAS AGREGAR

Tienes **2 repositorios** - necesitas agregar secrets a ambos:

```
1. caseritoai (backend + app)
2. web_landing_caserito (frontend)
```

---

## REPOSITORIO 1: web_landing_caserito

Este es donde está el checkout (Next.js)

### Paso a paso:

1. **Ir a GitHub**
   ```
   https://github.com/tu-usuario/web_landing_caserito/settings/secrets/actions
   ```

2. **Presionar "New repository secret"**

3. **Agregar Secret 1:**
   ```
   Name:  CULQI_PUBLIC_KEY
   Value: pk_live_xxxxxxxxxxxxxxxxxxxx
   ```
   (Presionar "Add secret")

4. **Agregar Secret 2:**
   ```
   Name:  CULQI_SECRET_KEY
   Value: sk_live_xxxxxxxxxxxxxxxxxxxx
   ```
   (Presionar "Add secret")

### Verificar que quedaron:

Debería verse así en la pantalla:
```
✓ CULQI_PUBLIC_KEY
✓ CULQI_SECRET_KEY
```

---

## REPOSITORIO 2: caseritoai

Este es donde está el backend (Lambda)

### Paso a paso:

1. **Ir a GitHub**
   ```
   https://github.com/tu-usuario/caseritoai/settings/secrets/actions
   ```

2. **Agregar Secret 1:**
   ```
   Name:  CULQI_PUBLIC_KEY
   Value: pk_live_xxxxxxxxxxxxxxxxxxxx
   ```

3. **Agregar Secret 2:**
   ```
   Name:  CULQI_SECRET_KEY
   Value: sk_live_xxxxxxxxxxxxxxxxxxxx
   ```

---

## ✅ VERIFICAR QUE FUNCIONAN

Después de agregar los secrets:

### En web_landing_caserito:

1. **Ir a Actions** (en GitHub)
2. **Presionar en el último workflow** (deploy)
3. **Debería usar los secrets automáticamente**
4. **Si hay error, presionar "Re-run jobs"**

### En caseritoai:

1. **Ir a Actions**
2. **Verificar que deploy-caseritoai.yml usa los secrets**
3. **Los secrets están disponibles en el job**

---

## 🔒 NOTAS DE SEGURIDAD

✅ **Qué significa cada secret:**

| Secret | Uso | Seguridad |
|--------|-----|-----------|
| `CULQI_PUBLIC_KEY` | Frontend (visible en cliente) | ✓ Seguro, visible |
| `CULQI_SECRET_KEY` | Backend API Route (secreto) | 🔒 JAMÁS expongas |

✅ **Los secrets:**
- No aparecen en logs
- Solo se usan en CI/CD
- Se ocultan automáticamente en output
- GitHub no los muestra una vez guardados

---

## 🚀 DESPUÉS DE AGREGAR SECRETS

### Opción A: Trigger automático
```bash
git add .
git commit -m "chore: listo para Culqi"
git push origin main
# Automáticamente dispara el deploy con los secrets
```

### Opción B: Manual en GitHub
1. Ve a **Actions**
2. Selecciona el workflow
3. Presiona **"Run workflow"**
4. Selecciona **main branch**
5. Presiona **"Run workflow"**

---

## 🐛 TROUBLESHOOTING

### "El workflow falla con error de Culqi"
→ Verifica que los values son exactos (sin espacios)

### "No puedo ver los secrets una vez guardados"
→ Es normal, GitHub los oculta por seguridad
→ Puedes editar o eliminar pero no ver el valor completo

### "El checkout no funciona"
→ Verifica que `NEXT_PUBLIC_CULQI_PUBLIC_KEY` está en los secrets
→ Verifica que el workflow los pasa en el `env:`

---

## 📝 VALORES EXACTOS A USAR

**Cuando recibas de Culqi:**

```
Public Key:  pk_live_abc123def456ghi789...
Secret Key:  sk_live_xyz789uvw456tsr...
```

**Agregar en GitHub exactamente así:**

Secret 1:
```
Name:  CULQI_PUBLIC_KEY
Value: pk_live_abc123def456ghi789...
```

Secret 2:
```
Name:  CULQI_SECRET_KEY
Value: sk_live_xyz789uvw456tsr...
```

---

## ✅ CHECKLIST

- [ ] Ir a GitHub Settings → Secrets
- [ ] Agregar CULQI_PUBLIC_KEY en web_landing_caserito
- [ ] Agregar CULQI_SECRET_KEY en web_landing_caserito
- [ ] Agregar CULQI_PUBLIC_KEY en caseritoai
- [ ] Agregar CULQI_SECRET_KEY en caseritoai
- [ ] Verificar que aparecen en Actions → Secrets
- [ ] Hacer push a main para trigger deploy
- [ ] Verificar que deploy fue exitoso

**¡Con esto, tus secrets están seguros y el deploy funciona automáticamente!** 🎉

