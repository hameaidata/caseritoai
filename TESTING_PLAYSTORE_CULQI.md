# TESTING CULQI EN PLAYSTORE

Tu app está en producción. Vamos a probar Culqi end-to-end.

---

## 📱 DESCARGAR APP DE PLAYSTORE

1. Buscar en Play Store: **CaseritoAI**
2. Descargar la app
3. Instalar en un dispositivo Android

---

## 🧪 FLUJO DE TESTING COMPLETO

### Paso 1: Registrarse/Loguear

```
Email: prueba@caseritoai.com
Password: Prueba123!
```

O crear una nueva cuenta (14 días trial gratis).

### Paso 2: Ir a Suscripción

En la app:
1. Menú → Suscripción
2. O cuando expire el trial

Debería ver 3 planes:
- Bodega Familiar (S/ 29.90)
- Local (S/ 49.90)
- Empresa (S/ 79.90)

### Paso 3: Seleccionar un plan

Presionar cualquier plan (recomendado: Bodega Familiar)

### Paso 4: Se abre WebView con checkout

Debería ver:
```
✓ URL: https://caserito.hameraidata.com/checkout
✓ Selección de plan
✓ Input de email
✓ Botón "Pagar con Culqi"
```

### Paso 5: Ingresar email y pagar

1. Email: `test@caseritoai.com` (o cualquiera)
2. Presionar "Pagar con Culqi"
3. Se abre formulario de Culqi (modal)

### Paso 6: Tarjeta de prueba

```
Número:    4111 1111 1111 1111
CVV:       123
Exp:       12/2025 (cualquier fecha futura)
Email:     test@caseritoai.com
```

Presionar "Confirmar pago"

### Paso 7: Validar éxito

Debería ver:
```
✓ "Pago exitoso!"
✓ "Tu suscripción está activa"
✓ Plan activo por 30 días
```

El WebView se cierra automáticamente y vuelve a la app.

### Paso 8: Verificar suscripción en app

Después de cerrar WebView:
- La app debería mostrar "Plan activo"
- Dashboard debería estar habilitado
- Todos los features disponibles

---

## 🔍 QUÉ VERIFICAR

### En la app:

- [ ] Login/Registro funciona
- [ ] Pantalla de suscripción se abre
- [ ] Los 3 planes se muestran
- [ ] Seleccionar plan abre WebView
- [ ] Checkout de Culqi se carga
- [ ] Tarjeta de prueba es aceptada
- [ ] Pago se procesa exitosamente
- [ ] Plan se activa en la app
- [ ] Dashboard está habilitado
- [ ] Puede registrar ventas/fiados

### En la web (https://caserito.hameraidata.com/checkout):

- [ ] Se puede acceder directamente
- [ ] Los 3 planes se muestran
- [ ] Se puede llenar email
- [ ] Botón "Pagar" funciona
- [ ] Formulario de Culqi se abre
- [ ] Tarjeta se procesa
- [ ] Muestra confirmación

---

## 📊 VERIFICAR EN BASE DE DATOS

Si tienes acceso a la BD (Neon):

```sql
-- Ver suscripción creada
SELECT * FROM suscripciones 
WHERE email = 'test@caseritoai.com' 
ORDER BY fecha_creacion DESC 
LIMIT 1;

-- Ver pagos procesados
SELECT * FROM pagos_suscripcion 
ORDER BY fecha_creacion DESC 
LIMIT 1;

-- Ver usuario
SELECT id, email, negocio_id 
FROM usuarios 
WHERE email = 'prueba@caseritoai.com';
```

Debería ver:
- Usuario creado/existente
- Suscripción activa
- Pago registrado con monto correcto

---

## 🔐 SEGURIDAD - VERIFICAR

- [ ] HTTPS en web (verde 🔒)
- [ ] WebView no expone datos sensibles
- [ ] Token de Culqi se usa correctamente
- [ ] No hay datos de tarjeta en logs

---

## ✅ CHECKLIST COMPLETO

- [ ] App descargada de Play Store
- [ ] Login funciona (user: prueba@caseritoai.com)
- [ ] Suscripción se abre
- [ ] Checkout en WebView funciona
- [ ] Tarjeta de prueba se acepta
- [ ] Plan se activa en app
- [ ] BD registra suscripción y pago
- [ ] Dashboard funciona después del pago

---

## 🐛 TROUBLESHOOTING

### WebView no abre
```
Causa: Problema con URL de checkout
Solución: Verificar que NEXT_PUBLIC_CULQI_PUBLIC_KEY esté en GitHub Secrets
```

### Formulario de Culqi no aparece
```
Causa: Script de Culqi no cargó
Solución: Revisar console de WebView (DevTools)
```

### "Pago rechazado"
```
Causa: Tarjeta de prueba inválida
Solución: Usar exactamente: 4111 1111 1111 1111
```

### Plan no se activa después del pago
```
Causa: Backend no procesó el pago
Solución: Verificar logs en AWS Lambda CloudWatch
Revisar que endpoint /api/v1/suscripcion/pagar retorna success: true
```

### Suscripción no aparece en BD
```
Causa: Backend no registró
Solución: Verificar CloudWatch logs en AWS Lambda
Ver si el endpoint fue llamado
```

---

## 📹 VIDEO DE TESTING (pasos visuales)

```
1. Abrir Play Store → Buscar "CaseritoAI"
2. Descargar e instalar
3. Loguear con prueba@caseritoai.com / Prueba123!
4. Ir a Suscripción
5. Seleccionar "Bodega Familiar"
6. Llenar email: test@caseritoai.com
7. Presionar "Pagar con Culqi"
8. Ingresar tarjeta: 4111 1111 1111 1111 / 123 / 12/25
9. Confirmar pago
10. Ver "✓ Pago exitoso"
11. Volver a app
12. Verificar "Plan activo"
```

---

## 🎯 RESUMEN

**Tu app está 100% integrada con Culqi.**

Con este testing verificas que:
- ✅ Frontend (web checkout) funciona
- ✅ Backend (API) procesa pagos
- ✅ App (Android) se integra con web vía WebView
- ✅ BD registra suscripciones
- ✅ Plan se activa correctamente

**Después de validar todo, puedes:**
1. Enviar URLs a Culqi para aprobación final
2. Cambiar credenciales de TEST a LIVE
3. Lanzar a producción con pagos reales

¡Buena suerte con el testing! 🚀

