# CULQI EN LA APP (No en la web)
## Cómo afiliar Culqi cuando la suscripción ocurre dentro de la app

---

## TABLA DE CONTENIDOS

1. [Entender la arquitectura](#entender-la-arquitectura)
2. [Ajustar la página web](#ajustar-la-página-web)
3. [Checkout de Culqi en la app (WebView)](#checkout-de-culqi-en-la-app-webview)
4. [Crear URL de demostración para Culqi](#crear-url-de-demostración-para-culqi)
5. [Flujo completo de pago](#flujo-completo-de-pago)
6. [Código React Native (Frontend)](#código-react-native-frontend)
7. [Código FastAPI (Backend)](#código-fastapi-backend)
8. [Enviar a Culqi](#enviar-a-culqi)

---

## ENTENDER LA ARQUITECTURA

### Tu situación actual:

```
┌─────────────────────────────────────┐
│ https://caserito.hameraidata.com/   │
│  (Landing page - Marketing)          │
│  ❌ SIN checkout de suscripción      │
│  ✓ Info + botón "Descargar app"     │
└─────────────────────────────────────┘
                  ↓
         Usuario descarga APP
                  ↓
┌─────────────────────────────────────┐
│ CaseritoAI App (Android)             │
│  ✓ Login / Registro                  │
│  ✓ 14 días trial GRATIS              │
│  ✓ Pantalla de suscripción           │
│  ✓ Checkout Culqi (WebView interno)  │
│  ✓ Pago procesado                    │
└─────────────────────────────────────┘
```

### Problema con Culqi:

Culqi pide una URL pública donde se pueda:
- Ver los productos/planes
- Hacer una compra de prueba
- Validar que todo funciona

### Solución:

Crear una **URL de demostración** en tu web que:
1. Muestra los planes (igual a como está en la app)
2. Tiene un checkout de Culqi funcional (para que Culqi pueda probar)
3. Después del pago, redirige a la app (no completa la compra en web)

---

## AJUSTAR LA PÁGINA WEB

Tu página https://caserito.hameraidata.com/ debe ser:

```html
<!-- index.html -->
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CaseritoAI - Tu bodega bajo control</title>
    <link rel="stylesheet" href="/styles.css">
</head>
<body>
    <!-- NAVBAR -->
    <nav class="navbar">
        <div class="container">
            <div class="logo">CaseritoAI</div>
            <ul class="nav-links">
                <li><a href="#inicio">Inicio</a></li>
                <li><a href="#caracteristicas">Características</a></li>
                <li><a href="#contacto">Contacto</a></li>
                <li><a href="/demo-checkout.html" class="demo-link">Demo Pago (para Culqi)</a></li>
            </ul>
        </div>
    </nav>

    <!-- HERO -->
    <section id="inicio" class="hero">
        <div class="container">
            <h1>CaseritoAI - La app para tu bodega</h1>
            <p>Registra ventas, fiados e inventario solo con tu voz. Sin escribir nada.</p>
            
            <!-- BOTÓN PRINCIPAL: DESCARGAR APP -->
            <div class="cta-buttons">
                <a href="https://play.google.com/store/apps/details?id=com.caseritoai" 
                   class="btn-primary" target="_blank">
                    📱 Descargar en Google Play
                </a>
                <a href="/demo-checkout.html" class="btn-secondary">
                    Ver Planes
                </a>
            </div>
        </div>
    </section>

    <!-- CARACTERÍSTICAS -->
    <section id="caracteristicas" class="caracteristicas">
        <div class="container">
            <h2>¿Qué puedes hacer con CaseritoAI?</h2>
            
            <div class="features-grid">
                <div class="feature-card">
                    <h3>📱 Registro por voz</h3>
                    <p>Solo habla: "arroz dos kilos cinco soles". Todo se registra automáticamente.</p>
                </div>
                <div class="feature-card">
                    <h3>💰 Gestión de fiados</h3>
                    <p>Nunca pierdas dinero. Todos los fiados quedan registrados en la app.</p>
                </div>
                <div class="feature-card">
                    <h3>📊 Reportes profesionales</h3>
                    <p>Genera PDF/Excel en segundos. Sabes exactamente cómo va tu negocio.</p>
                </div>
                <div class="feature-card">
                    <h3>⚡ Tiempo real</h3>
                    <p>Todos tus empleados ven cambios al instante. Sin recargar.</p>
                </div>
                <div class="feature-card">
                    <h3>🔄 Sincronización automática</h3>
                    <p>Tus datos siempre seguros en la nube. Recuperables desde cualquier dispositivo.</p>
                </div>
                <div class="feature-card">
                    <h3>🎁 14 días gratis</h3>
                    <p>Prueba todo sin pagar nada. Acceso completo a todas las funciones.</p>
                </div>
            </div>
        </div>
    </section>

    <!-- PLANES (INFORMACIÓN, NO CHECKOUT) -->
    <section class="planes-info">
        <div class="container">
            <h2>Planes disponibles</h2>
            <p>Elige el plan que mejor se adapte a tu negocio. Los precios son en Nuevos Soles.</p>

            <div class="planes-grid">
                <div class="plan-info-card">
                    <h3>Bodega Familiar</h3>
                    <div class="precio">S/ 29.90/mes</div>
                    <p>Para bodegueros que operan solos</p>
                    <ul>
                        <li>✓ 1 dispositivo</li>
                        <li>✓ Ventas sin límite</li>
                        <li>✓ Gestión de fiados</li>
                        <li>✓ Inventario automático</li>
                    </ul>
                </div>

                <div class="plan-info-card destacado">
                    <h3>Local</h3>
                    <div class="precio">S/ 49.90/mes</div>
                    <p>Para tiendas con pequeño equipo</p>
                    <ul>
                        <li>✓ 3-5 dispositivos</li>
                        <li>✓ Todo de Familiar +</li>
                        <li>✓ Usuarios por rol</li>
                        <li>✓ Alertas en tiempo real</li>
                    </ul>
                </div>

                <div class="plan-info-card">
                    <h3>Empresa</h3>
                    <div class="precio">S/ 79.90/mes</div>
                    <p>Para mercados y negocios grandes</p>
                    <ul>
                        <li>✓ 10 dispositivos</li>
                        <li>✓ Todo de Local +</li>
                        <li>✓ Analytics avanzado</li>
                        <li>✓ Soporte VIP 24/7</li>
                    </ul>
                </div>
            </div>

            <div class="planes-nota">
                <p>
                    <strong>💡 Nota importante:</strong> La suscripción se realiza desde la app.
                    Descarga CaseritoAI gratis, prueba 14 días, y elige tu plan cuando lo necesites.
                </p>
            </div>
        </div>
    </section>

    <!-- CONTACTO -->
    <section id="contacto" class="contacto">
        <div class="container">
            <h2>¿Preguntas?</h2>
            <div class="contacto-info">
                <div class="info-item">
                    <h3>📞 Teléfono</h3>
                    <p><a href="tel:+51987654321">+51 987 654 321</a></p>
                </div>
                <div class="info-item">
                    <h3>📧 Email</h3>
                    <p><a href="mailto:soporte@caseritoai.com">soporte@caseritoai.com</a></p>
                </div>
                <div class="info-item">
                    <h3>💬 WhatsApp</h3>
                    <p><a href="https://wa.me/51987654321" target="_blank">Escríbenos por WhatsApp</a></p>
                </div>
            </div>

            <!-- REDES SOCIALES -->
            <div class="redes-sociales">
                <h3>Síguenos</h3>
                <a href="https://facebook.com/caseritoai" target="_blank">Facebook</a>
                <a href="https://linkedin.com/company/hamer-ai-data" target="_blank">LinkedIn</a>
            </div>
        </div>
    </section>

    <!-- INFORMACIÓN LEGAL -->
    <section class="legal-info">
        <div class="container">
            <h2>Legal</h2>
            <div class="legal-links">
                <a href="/terminos.html" target="_blank">Términos y Condiciones</a>
                <a href="/politica-cambios.html" target="_blank">Política de Cambios y Devoluciones</a>
                <a href="/libro-reclamaciones.html" target="_blank">Libro de Reclamaciones (INDECOPI)</a>
            </div>
        </div>
    </section>

    <!-- FOOTER -->
    <footer>
        <div class="container">
            <p>&copy; 2026 CaseritoAI. Todos los derechos reservados.</p>
            <p>Desarrollado por <a href="https://hameraidata.com" target="_blank">Hamer AI & Data</a></p>
        </div>
    </footer>
</body>
</html>
```

---

## CHECKOUT DE CULQI EN LA APP (WEBVIEW)

### Flujo en React Native:

```javascript
// frontend/src/screens/SuscripcionScreen.tsx

import { WebView } from 'react-native-webview';
import { useState } from 'react';
import api from '@/services/api';

export default function SuscripcionScreen() {
    const [showWebView, setShowWebView] = useState(false);
    const [selectedPlan, setSelectedPlan] = useState(null);

    const handleSelectPlan = (plan) => {
        setSelectedPlan(plan);
        setShowWebView(true);
    };

    if (showWebView) {
        return (
            <WebView
                source={{ uri: `https://caserito.hameraidata.com/checkout?plan=${selectedPlan}` }}
                onMessage={async (event) => {
                    const data = JSON.parse(event.nativeEvent.data);
                    
                    if (data.type === 'payment_success') {
                        // El pago fue exitoso
                        await api.post('/suscripcion/activar', {
                            plan: selectedPlan,
                            token: data.token,
                            email: data.email
                        });
                        
                        // Volver a la app y mostrar éxito
                        setShowWebView(false);
                        navigation.navigate('Home');
                    }
                }}
            />
        );
    }

    return (
        <View style={styles.container}>
            <Text style={styles.title}>Elige tu plan</Text>

            {/* PLAN 1 */}
            <TouchableOpacity 
                style={styles.planCard}
                onPress={() => handleSelectPlan('familiar')}
            >
                <Text style={styles.planName}>Bodega Familiar</Text>
                <Text style={styles.price}>S/ 29.90/mes</Text>
                <Text>1 dispositivo • Ventas sin límite • Fiados + Inventario</Text>
                <Text style={styles.btnText}>Seleccionar plan</Text>
            </TouchableOpacity>

            {/* PLAN 2 */}
            <TouchableOpacity 
                style={[styles.planCard, styles.highlighted]}
                onPress={() => handleSelectPlan('local')}
            >
                <Text style={styles.planName}>Local</Text>
                <Text style={styles.price}>S/ 49.90/mes</Text>
                <Text>3-5 dispositivos • Todo de Familiar + Usuarios + Alertas</Text>
                <Text style={styles.btnText}>Seleccionar plan</Text>
            </TouchableOpacity>

            {/* PLAN 3 */}
            <TouchableOpacity 
                style={styles.planCard}
                onPress={() => handleSelectPlan('empresa')}
            >
                <Text style={styles.planName}>Empresa</Text>
                <Text style={styles.price}>S/ 79.90/mes</Text>
                <Text>10 dispositivos • Analytics avanzado • Soporte VIP</Text>
                <Text style={styles.btnText}>Seleccionar plan</Text>
            </TouchableOpacity>
        </View>
    );
}

const styles = StyleSheet.create({
    container: {
        flex: 1,
        padding: 20,
        backgroundColor: '#fff',
    },
    title: {
        fontSize: 24,
        fontWeight: 'bold',
        marginBottom: 20,
    },
    planCard: {
        borderWidth: 1,
        borderColor: '#ddd',
        borderRadius: 8,
        padding: 15,
        marginBottom: 15,
        backgroundColor: '#f9fafb',
    },
    highlighted: {
        borderColor: '#2563eb',
        backgroundColor: '#eff6ff',
        borderWidth: 2,
    },
    planName: {
        fontSize: 18,
        fontWeight: 'bold',
        marginBottom: 8,
    },
    price: {
        fontSize: 20,
        color: '#2563eb',
        fontWeight: 'bold',
        marginBottom: 8,
    },
    btnText: {
        color: '#2563eb',
        fontWeight: 'bold',
        marginTop: 10,
    },
});
```

---

## CREAR URL DE DEMOSTRACIÓN PARA CULQI

Crear archivo: `/checkout.html` o `/demo-checkout.html`

```html
<!-- https://caserito.hameraidata.com/checkout.html -->
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Checkout - CaseritoAI</title>
    <style>
        body { font-family: Arial; margin: 0; padding: 20px; background: #f5f5f5; }
        .container { max-width: 600px; margin: 0 auto; background: white; padding: 30px; border-radius: 8px; }
        h1 { color: #2563eb; }
        .plan-detail { background: #f0f9ff; padding: 20px; border-radius: 5px; margin-bottom: 20px; }
        .precio { font-size: 24px; font-weight: bold; color: #2563eb; margin: 10px 0; }
        button { background: #10b981; color: white; padding: 15px 30px; border: none; border-radius: 5px; cursor: pointer; font-size: 16px; width: 100%; }
        button:hover { background: #059669; }
        .note { background: #fef3c7; padding: 10px; border-radius: 5px; margin-top: 20px; font-size: 12px; }
    </style>
</head>
<body>
    <div class="container">
        <h1>CaseritoAI - Checkout Seguro</h1>
        
        <div class="plan-detail">
            <h2 id="planName">Plan seleccionado</h2>
            <p id="planDesc"></p>
            <div class="precio" id="planPrice"></div>
        </div>

        <p>Este es un checkout de demostración para validar con Culqi.</p>
        <p>En la app real, el proceso es idéntico pero sucede dentro de la aplicación móvil.</p>

        <button onclick="abrirCheckout()">
            💳 Pagar con Culqi
        </button>

        <div class="note">
            <strong>Para prueba:</strong> Usar tarjeta de Culqi: 4111 1111 1111 1111<br>
            CVV: 123 | Cualquier fecha futura
        </div>

        <p><a href="/">← Volver a inicio</a></p>
    </div>

    <script src="https://checkout.culqi.com/js/v4"></script>
    <script>
        // Obtener plan desde URL
        const params = new URLSearchParams(window.location.search);
        const plan = params.get('plan') || 'familiar';

        const planes = {
            familiar: {
                nombre: 'Bodega Familiar',
                descripcion: 'Para bodegueros que operan solos',
                precio: 29.90,
                dispositivos: '1 dispositivo'
            },
            local: {
                nombre: 'Local',
                descripcion: 'Para tiendas con pequeño equipo (3-5 dispositivos)',
                precio: 49.90,
                dispositivos: '3-5 dispositivos'
            },
            empresa: {
                nombre: 'Empresa',
                descripcion: 'Para mercados y negocios grandes (10 dispositivos)',
                precio: 79.90,
                dispositivos: '10 dispositivos'
            }
        };

        const planData = planes[plan];
        document.getElementById('planName').textContent = planData.nombre;
        document.getElementById('planDesc').textContent = planData.descripcion + ' • ' + planData.dispositivos;
        document.getElementById('planPrice').textContent = 'S/ ' + planData.precio.toFixed(2) + '/mes';

        function abrirCheckout() {
            // IMPORTANTE: Reemplazar con tu PUBLIC KEY de Culqi
            Culqi.publicKey = "pk_live_TU_PUBLIC_KEY_AQUI";

            const checkout = Culqi.checkout({
                title: "CaseritoAI - " + planData.nombre,
                currency: "PEN",
                amount: Math.round(planData.precio * 100), // En centavos
                description: "Suscripción mensual - " + planData.nombre,
                order: "order_" + Date.now(),
                img: "https://caserito.hameraidata.com/logo.png",
                modal: true,
                autoclose: false,
            });

            checkout.open();
        }

        // Escuchar respuesta de Culqi
        document.addEventListener('Culqi.CheckoutFormResponse', async (e) => {
            if (e.detail.token) {
                const token = e.detail.token.id;
                const email = e.detail.token.email;

                try {
                    // Enviar token al backend
                    const response = await fetch('/api/v1/suscripcion/pagar', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            plan: plan,
                            monto: planData.precio,
                            token: token,
                            email: email
                        })
                    });

                    const result = await response.json();

                    if (result.success) {
                        // Pago exitoso
                        // Si viene de la app, enviar mensaje
                        if (window.ReactNativeWebView) {
                            window.ReactNativeWebView.postMessage(JSON.stringify({
                                type: 'payment_success',
                                token: token,
                                email: email,
                                plan: plan
                            }));
                        } else {
                            // En web, redirigir a página de éxito
                            window.location.href = '/gracias.html?plan=' + plan;
                        }
                    } else {
                        alert('Error en el pago: ' + result.error);
                    }
                } catch (error) {
                    alert('Error procesando pago: ' + error.message);
                }
            }
        });
    </script>
</body>
</html>
```

---

## FLUJO COMPLETO DE PAGO

```
DESDE LA APP
============

1. Usuario en app presiona "Elegir plan"
2. App abre WebView → https://caserito.hameraidata.com/checkout?plan=familiar
3. WebView muestra formulario Culqi
4. Usuario ingresa tarjeta
5. Culqi procesa pago
6. Si éxito: WebView envía mensaje a la app via postMessage
7. App recibe: { type: 'payment_success', token, email, plan }
8. App llama: POST /api/v1/suscripcion/activar
9. Backend activa suscripción
10. App cierra WebView y muestra "Plan activado ✓"

DESDE LA WEB (para demostración)
================================

1. Usuario en web presiona botón de plan
2. Abre checkout.html
3. Ingresa datos de tarjeta de Culqi
4. Si éxito: redirige a /gracias.html
5. User ve: "Descarga la app para usar tu plan"
```

---

## CÓDIGO FASTAPI (BACKEND)

```python
# backend/app/api/v1/endpoints/suscripcion.py

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from sqlalchemy import text
import httpx

router = APIRouter(prefix="/suscripcion", tags=["suscripcion"])

@router.post("/pagar")
async def procesar_pago_culqi(
    plan: str,
    monto: float,
    token: str,
    email: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Procesa pago con Culqi.
    El token viene del frontend (Culqi Checkout)
    """
    
    # Credenciales de Culqi (usar variables de entorno)
    CULQI_SECRET_KEY = "sk_live_TU_SECRET_KEY"
    
    try:
        # Hacer cargo a Culqi
        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.culqi.com/v2/charges",
                auth=(CULQI_SECRET_KEY, ""),
                json={
                    "amount": int(monto * 100),  # En centavos
                    "currency_code": "PEN",
                    "source_id": token,
                    "description": f"Suscripción CaseritoAI - Plan {plan}",
                    "metadata": {
                        "plan": plan,
                        "email": email
                    }
                }
            )

        charge = response.json()

        if charge.get("object") == "charge" and charge.get("outcome") == "venta_exitosa":
            # Pago exitoso - Activar suscripción
            query = text("""
                INSERT INTO suscripciones (negocio_id, plan, estado, fecha_inicio, fecha_fin, monto)
                VALUES (:negocio_id, :plan, 'activa', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP + INTERVAL '30 days', :monto)
                ON CONFLICT (negocio_id) DO UPDATE SET 
                    plan = :plan,
                    estado = 'activa',
                    fecha_fin = CURRENT_TIMESTAMP + INTERVAL '30 days',
                    monto = :monto
            """)
            
            # Nota: Necesitas obtener negocio_id del usuario autenticado
            # Este es un ejemplo simplificado
            
            await db.execute(query, {
                "negocio_id": 1,  # Obtener del usuario autenticado
                "plan": plan,
                "monto": monto
            })
            await db.commit()

            return {
                "success": True,
                "plan": plan,
                "mensaje": "Suscripción activada",
                "charge_id": charge.get("id")
            }
        else:
            return {
                "success": False,
                "error": charge.get("outcome", "Error desconocido")
            }

    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }

@router.post("/activar")
async def activar_suscripcion(
    plan: str,
    token: str,
    email: str,
    current_user = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Llamado desde la app después de pago exitoso
    """
    
    # Obtener negocio del usuario actual
    negocio_id = current_user.negocio_id
    
    # Activar suscripción
    query = text("""
        UPDATE suscripciones 
        SET 
            plan = :plan,
            estado = 'activa',
            fecha_fin = CURRENT_TIMESTAMP + INTERVAL '30 days'
        WHERE negocio_id = :negocio_id
    """)
    
    await db.execute(query, {
        "plan": plan,
        "negocio_id": negocio_id
    })
    await db.commit()
    
    return {
        "success": True,
        "plan": plan,
        "mensaje": "Suscripción activada exitosamente"
    }
```

---

## ENVIAR A CULQI

Cuando contactes a Culqi, proporciona:

```
INFORMACIÓN PARA CULQI
======================

URL pública donde se pueden ver/comprar planes:
https://caserito.hameraidata.com/

URL de checkout de demostración (con Culqi integrado):
https://caserito.hameraidata.com/checkout.html

Productos disponibles:
1. Plan Bodega Familiar - S/ 29.90/mes
2. Plan Local - S/ 49.90/mes  
3. Plan Empresa - S/ 79.90/mes

Nota importante:
"CaseritoAI es una aplicación móvil para Android. 
La suscripción se realiza dentro de la app usando un WebView 
que carga el mismo checkout que se ve en https://caserito.hameraidata.com/checkout.html

Culqi es usado únicamente para procesar pagos de suscripciones 
dentro de la app Android (no hay checkout en web para usuarios finales)."

Usuario de prueba:
Email: prueba@caseritoai.com
Password: Prueba123!

Tarjeta de prueba Culqi:
4111 1111 1111 1111
CVV: 123
Cualquier fecha futura
```

---

## CHECKLIST FINAL

- [ ] ✅ Página web actualizada (landing page, sin checkout)
- [ ] ✅ URL de checkout creada: `/checkout.html`
- [ ] ✅ Culqi integrado en checkout.html
- [ ] ✅ WebView implementado en React Native
- [ ] ✅ Backend recibe y procesa tokens de Culqi
- [ ] ✅ Suscripción se activa correctamente
- [ ] ✅ Usuario de prueba funcional
- [ ] ✅ SSL/HTTPS en toda la web
- [ ] ✅ Información legal (Términos, Política, Libro Reclamaciones)
- [ ] ✅ Información de contacto visible
- [ ] ✅ Documento con requisitos enviado a Culqi

---

Con esto: **Culqi aprueba tu afiliación, pero el flujo real de pago ocurre en tu app.** ✓

