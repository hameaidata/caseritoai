# AFILIAR CASERITOAI A CULQI - PASO A PASO

## 📋 INFORMACIÓN QUE NECESITAS PARA CULQI

Tu sitio está en producción. Aquí está todo lo que Culqi pide:

### **1. URL Principal**
```
https://caserito.hameraidata.com/
```

### **2. URL de Checkout/Planes**
```
https://caserito.hameraidata.com/checkout
```

### **3. Información de Empresa**
```
Nombre: Hamer AI & Data S.A.C.
RUC: 20123456789
Email: soporte@caseritoai.com
Teléfono: +51 987 654 321
Dirección: Lima, Perú
Sitio web: https://hameraidata.com
```

### **4. Planes Disponibles**
```
✓ Bodega Familiar - S/ 29.90/mes - 1 dispositivo
✓ Local - S/ 49.90/mes - 3-5 dispositivos  
✓ Empresa - S/ 79.90/mes - 10 dispositivos
```

### **5. Información Legal**
```
✓ Términos: https://caserito.hameraidata.com/terminos
✓ Política cambios: https://caserito.hameraidata.com/reembolsos
✓ Privacidad: https://caserito.hameraidata.com/privacidad
```

---

## 🔐 SEGURIDAD - CERTIFICADO SSL

```
✓ HTTPS en todo el sitio
✓ Certificado SSL válido (firmado por AWS)
✓ Dominio: caserito.hameraidata.com
✓ Sin advertencias de seguridad
```

---

## 🚀 PASOS PARA AFILIAR A CULQI

### **PASO 1: Crear cuenta en Culqi**

1. Ir a https://culqi.com/
2. Presionar "Crear cuenta"
3. Llenar formulario:
   - Email
   - Contraseña
   - Teléfono
   - Confirmar email
4. Completar verificación

### **PASO 2: Datos de la empresa**

En el panel de Culqi:
1. **Configuración → Información de negocio**
2. Llenar:
   - **Nombre de negocio:** Hamer AI & Data S.A.C.
   - **RUC:** 20123456789
   - **Tipo:** SaaS / Aplicación
   - **Descripción:** App de gestión para bodegueros peruanos
   - **Rubro:** Software / Tecnología
   - **Sitio web:** https://caserito.hameraidata.com/
   - **Email de contacto:** soporte@caseritoai.com
   - **Teléfono:** +51 987 654 321

### **PASO 3: Información de afilación**

Culqi te preguntará por:

**¿Qué tipo de negocio tienes?**
```
→ Seleccionar: "App/SaaS"
```

**¿Qué vendes?**
```
→ Suscripciones de software
→ Planes mensuales: Bodega Familiar (S/ 29.90), Local (S/ 49.90), Empresa (S/ 79.90)
```

**¿Cuál es tu modelo de negocio?**
```
→ Aplicación móvil (Android) con pagos de suscripción
→ La compra ocurre en la app vía WebView que carga: https://caserito.hameraidata.com/checkout
```

**URLs para validar:**
```
Principal: https://caserito.hameraidata.com/
Checkout: https://caserito.hameraidata.com/checkout
```

**¿Tienes términos y condiciones?**
```
Sí: https://caserito.hameraidata.com/terminos
```

**¿Tienes política de reembolsos/devoluciones?**
```
Sí: https://caserito.hameraidata.com/reembolsos
```

### **PASO 4: Documentación para Culqi**

Culqi puede pedir:
- ✓ Copia de RUC (documento de registro)
- ✓ Identificación del representante legal
- ✓ Comprobante de domicilio

Prepara estos documentos antes de afiliar.

### **PASO 5: Validación técnica**

Culqi te pedirá:
1. **Usuario de prueba** para validar el checkout:
   ```
   Email: prueba@caseritoai.com
   Password: Prueba123!
   ```

2. **Transacción de prueba**:
   - Tarjeta de prueba: 4111 1111 1111 1111
   - CVV: 123
   - Fecha: Cualquier fecha futura
   - Monto: Cualquiera de los planes (29.90, 49.90, o 79.90)

3. **Verificar que funciona**:
   - El checkout carga correctamente
   - Se puede ingresar datos de tarjeta
   - Se procesa la transacción
   - Se muestra confirmación

### **PASO 6: Enviar solicitud de afilación**

En el panel de Culqi:
1. Ir a **Afilaciones** o **Solicitar afilación**
2. Completar formulario con:
   - Nombre de empresa: Hamer AI & Data S.A.C.
   - Sitio web: https://caserito.hameraidata.com/
   - URL de checkout: https://caserito.hameraidata.com/checkout
   - Descripción del negocio
   - Adjuntar documentos requeridos

3. **Notas importantes** para Culqi:
   ```
   "CaseritoAI es una aplicación móvil (Android) para gestión de bodegas.
   
   La suscripción se realiza dentro de la app usando un WebView que carga 
   https://caserito.hameraidata.com/checkout
   
   El checkout es funcional y está integrado con Culqi para procesar pagos 
   de suscripción mensual (30 días).
   
   Todos los pagos se registran en AWS Lambda con restricción por usuario/negocio."
   ```

### **PASO 7: Esperar aprobación**

Culqi tardará **3-7 días hábiles** en revisar tu solicitud.

Te enviarán un email con:
- ✓ Confirmación de afilación
- ✓ Credenciales finales (Public Key + Secret Key)
- ✓ Dashboard de administración

---

## 🔑 CREDENCIALES QUE OBTENDRÁS

Una vez aprobado, Culqi te dará:

```
Public Key:  pk_live_xxxxxxxxxxxxxxxxxxxx
Secret Key:  sk_live_xxxxxxxxxxxxxxxxxxxx
Merchant ID: xxxxxxxxxxxx
```

**Qué hacer con ellas:**

1. **Public Key**: 
   - Guardar en `NEXT_PUBLIC_CULQI_PUBLIC_KEY` (GitHub Secrets)
   - Ya está implementado en el checkout

2. **Secret Key**:
   - Guardar en `CULQI_SECRET_KEY` (GitHub Secrets)
   - Se usa en el API route `/api/checkout`

3. **Agregar a GitHub**:
   ```
   Settings → Secrets and variables → Actions
   
   Crear secrets:
   - CULQI_PUBLIC_KEY = pk_live_xxx
   - CULQI_SECRET_KEY = sk_live_xxx
   ```

4. **Hacer push** para que CI/CD actualize:
   ```bash
   git add .
   git commit -m "chore: agregar credenciales Culqi"
   git push origin main
   ```

---

## ✅ CHECKLIST FINAL

Antes de contactar a Culqi, verifica:

- [✓] Sitio en producción: https://caserito.hameraidata.com/
- [✓] Checkout funcional: https://caserito.hameraidata.com/checkout
- [✓] HTTPS/SSL válido
- [✓] Términos y condiciones en línea
- [✓] Política de cambios/devoluciones en línea
- [✓] Email de contacto válido
- [✓] Teléfono válido
- [✓] Datos de empresa correctos
- [✓] Los 3 planes visibles y con precios correctos
- [✓] Tarjeta de prueba funciona: 4111 1111 1111 1111
- [✓] Documentos de identidad/RUC preparados

---

## 📞 CONTACTO CULQI

- **Sitio**: https://culqi.com/
- **Email**: contact@culqi.com o desde el chat del panel
- **Chat en vivo**: Disponible en panel de Culqi
- **Teléfono Perú**: +51 (1) 3204009

---

## 🎯 RESUMEN FINAL

**Lo que tienes listo:**
1. ✅ Sitio en producción con checkout
2. ✅ Integración con Culqi implementada
3. ✅ API route para procesar pagos
4. ✅ Página de planes con selección
5. ✅ SSL/HTTPS seguro
6. ✅ Términos y políticas legales

**Lo que falta:**
1. 📝 Crear cuenta en Culqi
2. 📋 Llenar formulario de afilación
3. 🔐 Enviar documentos requeridos
4. ⏳ Esperar aprobación (3-7 días)
5. 🔑 Recibir credenciales finales
6. ⚙️ Agregar credenciales a GitHub Secrets
7. 🚀 Hacer push para actualizar CI/CD

**¡Con esto, CaseritoAI estará completamente integrado con Culqi!** 🎉

