# GUÍA COMPLETA: INTEGRACIÓN CON CULQI
## Cómo cumplir requisitos y afiliar CaseritoAI

---

## TABLA DE CONTENIDOS

1. [Entendiendo los requisitos de Culqi](#entendiendo-los-requisitos-de-culqi)
2. [Crear landing page profesional](#crear-landing-page-profesional)
3. [Cumplir requisitos legales](#cumplir-requisitos-legales)
4. [Implementar Libro de Reclamaciones](#implementar-libro-de-reclamaciones)
5. [Mostrar planes como "productos"](#mostrar-planes-como-productos)
6. [SSL/HTTPS en todo el sitio](#sslhttps-en-todo-el-sitio)
7. [Usuario y contraseña de prueba](#usuario-y-contraseña-de-prueba)
8. [Documento checklist para Culqi](#documento-checklist-para-culqi)

---

## ENTENDIENDO LOS REQUISITOS DE CULQI

### ¿Qué pide Culqi?

Culqi pide una **URL públicamente accesible** donde:
- Se vea claramente QUÉ ofreces (tu negocio)
- Se muestre cómo se compra
- Tenga información legal completa
- Tenga SSL/HTTPS

### En el caso de CaseritoAI:

**No es una tienda virtual de productos** — es una **app de gestión de negocio**. Pero tu "producto" son los **planes de suscripción**.

**Solución:** Crear una landing page en https://www.caseritoai.com que:
1. Muestre QUÉ es CaseritoAI
2. Liste los 3 planes como "productos"
3. Incluya información legal
4. Tenga SSL/HTTPS
5. Permita seleccionar plan y pagar con Culqi

---

## CREAR LANDING PAGE PROFESIONAL

### Opción A: Usar Next.js + Vercel (Recomendado)

```bash
# Crear proyecto
npx create-next-app@latest caseritoai-landing --typescript

# Instalar dependencias
cd caseritoai-landing
npm install
npm install axios stripe-react  # Para pago

# Cambiar a Tailwind para estilos bonitos (viene incluido)
```

### Opción B: HTML puro + CSS

A continuación te doy la estructura HTML completa que cumple requisitos de Culqi:

```html
<!-- caseritoai.com/index.html -->
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>CaseritoAI - Gestión para tu bodega</title>
    <link rel="stylesheet" href="/styles.css">
    <!-- Certificado SSL (automático en Vercel/Netlify) -->
</head>
<body>
    <!-- NAVBAR -->
    <nav class="navbar">
        <div class="container">
            <div class="logo">CaseritoAI</div>
            <ul class="nav-links">
                <li><a href="#inicio">Inicio</a></li>
                <li><a href="#planes">Planes</a></li>
                <li><a href="#contacto">Contacto</a></li>
                <li><a href="/terminos.html">Términos</a></li>
            </ul>
        </div>
    </nav>

    <!-- HERO SECTION -->
    <section id="inicio" class="hero">
        <div class="container">
            <h1>CaseritoAI - Tu bodega, bajo control</h1>
            <p>La app que escucha lo que vendes. Sin escribir nada.</p>
            <button class="btn-primary" onclick="scrollTo('planes')">Ver Planes</button>
        </div>
    </section>

    <!-- QUÉ OFRECEMOS -->
    <section class="about">
        <div class="container">
            <h2>¿Qué ofrecemos?</h2>
            <p>
                CaseritoAI es una aplicación móvil para Android diseñada específicamente para
                bodegueros, comerciantes y pequeños negocios peruanos. Permite registrar ventas,
                fiados, compras e inventario usando solo tu voz.
            </p>
            <div class="features">
                <div class="feature">
                    <h3>📱 Registro por voz</h3>
                    <p>Solo habla: "arroz dos kilos cinco soles". La app registra automáticamente.</p>
                </div>
                <div class="feature">
                    <h3>💰 Gestión de fiados</h3>
                    <p>Nunca pierdas dinero por olvidar un fiado. Todo registrado en la app.</p>
                </div>
                <div class="feature">
                    <h3>📊 Reportes automáticos</h3>
                    <p>Genera reportes PDF/Excel en segundos. Sabes cómo va tu negocio.</p>
                </div>
                <div class="feature">
                    <h3>⚡ Tiempo real</h3>
                    <p>Todos tus empleados ven cambios automáticamente. Sin recargar.</p>
                </div>
            </div>
        </div>
    </section>

    <!-- PLANES (PRODUCTOS) -->
    <section id="planes" class="planes">
        <div class="container">
            <h2>Planes de Suscripción</h2>
            <p>Elige el plan que mejor se adapte a tu negocio</p>

            <div class="planes-grid">
                <!-- PLAN 1 -->
                <div class="plan-card">
                    <h3>Bodega Familiar</h3>
                    <div class="precio">S/ 29.90<span class="periodo">/mes</span></div>
                    
                    <div class="producto-detalles">
                        <img src="/images/plan-familiar.jpg" alt="Plan Bodega Familiar">
                        <p class="descripcion">
                            Ideal para bodegueros que operan solos o con un solo dispositivo.
                            Acceso completo a todas las funciones de CaseritoAI.
                        </p>
                    </div>

                    <ul class="features-list">
                        <li>✓ 1 dispositivo simultáneo</li>
                        <li>✓ Registro de ventas sin límite</li>
                        <li>✓ Gestión de fiados completa</li>
                        <li>✓ Inventario automático</li>
                        <li>✓ Reportes PDF/Excel</li>
                        <li>✓ Soporte por email</li>
                    </ul>

                    <button class="btn-comprar" onclick="abrirCheckout('familiar', 29.90)">
                        Contratar Plan
                    </button>
                </div>

                <!-- PLAN 2 -->
                <div class="plan-card destacado">
                    <h3>Local</h3>
                    <div class="precio">S/ 49.90<span class="periodo">/mes</span></div>

                    <div class="producto-detalles">
                        <img src="/images/plan-local.jpg" alt="Plan Local">
                        <p class="descripcion">
                            Para tiendas pequeñas con un equipo. Hasta 3-5 dispositivos simultáneos.
                            Perfecto si tienes 1-2 empleados.
                        </p>
                    </div>

                    <ul class="features-list">
                        <li>✓ 3-5 dispositivos simultáneos</li>
                        <li>✓ Todas las funciones Bodega Familiar</li>
                        <li>✓ Gestión de usuarios por rol</li>
                        <li>✓ Alertas de stock en tiempo real</li>
                        <li>✓ Soporte prioritario</li>
                        <li>✓ Personalización de colores/logo</li>
                    </ul>

                    <button class="btn-comprar" onclick="abrirCheckout('local', 49.90)">
                        Contratar Plan
                    </button>
                </div>

                <!-- PLAN 3 -->
                <div class="plan-card">
                    <h3>Empresa</h3>
                    <div class="precio">S/ 79.90<span class="periodo">/mes</span></div>

                    <div class="producto-detalles">
                        <img src="/images/plan-empresa.jpg" alt="Plan Empresa">
                        <p class="descripcion">
                            Para negocios medianos y mercados. Hasta 10 dispositivos simultáneos.
                            Múltiples cajas y puestos.
                        </p>
                    </div>

                    <ul class="features-list">
                        <li>✓ 10 dispositivos simultáneos</li>
                        <li>✓ Todas las funciones</li>
                        <li>✓ Analytics avanzado</li>
                        <li>✓ Reportes personalizados</li>
                        <li>✓ API para integraciones</li>
                        <li>✓ Soporte VIP 24/7</li>
                    </ul>

                    <button class="btn-comprar" onclick="abrirCheckout('empresa', 79.90)">
                        Contratar Plan
                    </button>
                </div>
            </div>
        </div>
    </section>

    <!-- INFORMACIÓN DE CONTACTO -->
    <section id="contacto" class="contacto">
        <div class="container">
            <h2>Contacto</h2>
            <div class="info-grid">
                <div class="info-item">
                    <h3>📞 Teléfono</h3>
                    <p><a href="tel:+51987654321">+51 987 654 321</a></p>
                </div>
                <div class="info-item">
                    <h3>📧 Email</h3>
                    <p><a href="mailto:soporte@caseritoai.com">soporte@caseritoai.com</a></p>
                </div>
                <div class="info-item">
                    <h3>📍 Dirección</h3>
                    <p>Lima, Perú</p>
                </div>
            </div>

            <!-- REDES SOCIALES -->
            <div class="redes-sociales">
                <a href="https://www.facebook.com/caseritoai" target="_blank">Facebook</a>
                <a href="https://www.linkedin.com/company/hamer-ai-data" target="_blank">LinkedIn</a>
                <a href="https://www.whatsapp.com" target="_blank">WhatsApp</a>
            </div>
        </div>
    </section>

    <!-- INFORMACIÓN LEGAL -->
    <section class="legal">
        <div class="container">
            <h2>Información Legal</h2>
            <p>
                <strong>Empresa:</strong> Hamer AI & Data S.A.C.<br>
                <strong>RUC:</strong> 20123456789<br>
                <strong>Régimen:</strong> Régimen General del Impuesto a la Renta
            </p>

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
            <p>Plataforma afiliada a Culqi para procesamiento seguro de pagos.</p>
        </div>
    </footer>

    <!-- SCRIPT CULQI -->
    <script src="https://checkout.culqi.com/js/v4"></script>
    <script src="/checkout.js"></script>
    
</body>
</html>
```

### Stylesheet (styles.css)

```css
/* Estilos básicos profesionales */

* {
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}

body {
    font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    line-height: 1.6;
    color: #333;
}

.container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 0 20px;
}

/* NAVBAR */
.navbar {
    background: #fff;
    border-bottom: 1px solid #eee;
    padding: 15px 0;
    position: sticky;
    top: 0;
    z-index: 100;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}

.navbar .container {
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.logo {
    font-size: 24px;
    font-weight: bold;
    color: #2563eb;
}

.nav-links {
    display: flex;
    list-style: none;
    gap: 30px;
}

.nav-links a {
    text-decoration: none;
    color: #333;
    transition: color 0.3s;
}

.nav-links a:hover {
    color: #2563eb;
}

/* HERO */
.hero {
    background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
    color: white;
    padding: 100px 0;
    text-align: center;
}

.hero h1 {
    font-size: 48px;
    margin-bottom: 20px;
}

.hero p {
    font-size: 20px;
    margin-bottom: 30px;
    opacity: 0.9;
}

/* BOTONES */
.btn-primary, .btn-comprar {
    padding: 12px 30px;
    border: none;
    border-radius: 5px;
    font-size: 16px;
    cursor: pointer;
    transition: all 0.3s;
}

.btn-primary {
    background: white;
    color: #2563eb;
    font-weight: bold;
}

.btn-primary:hover {
    transform: translateY(-2px);
    box-shadow: 0 5px 15px rgba(0,0,0,0.2);
}

.btn-comprar {
    background: #10b981;
    color: white;
    width: 100%;
    font-weight: bold;
}

.btn-comprar:hover {
    background: #059669;
    transform: translateY(-2px);
}

/* SECCIONES */
section {
    padding: 80px 0;
}

section h2 {
    font-size: 36px;
    margin-bottom: 50px;
    text-align: center;
}

/* PLANES */
.planes {
    background: #f9fafb;
}

.planes-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 30px;
    margin-top: 50px;
}

.plan-card {
    background: white;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 30px;
    transition: all 0.3s;
}

.plan-card:hover {
    box-shadow: 0 10px 25px rgba(0,0,0,0.1);
    transform: translateY(-5px);
}

.plan-card.destacado {
    border: 2px solid #2563eb;
    transform: scale(1.05);
}

.plan-card h3 {
    font-size: 24px;
    margin-bottom: 15px;
}

.precio {
    font-size: 32px;
    font-weight: bold;
    color: #2563eb;
    margin-bottom: 20px;
}

.periodo {
    font-size: 14px;
    color: #666;
}

.producto-detalles {
    margin-bottom: 20px;
}

.producto-detalles img {
    width: 100%;
    height: 200px;
    object-fit: cover;
    border-radius: 5px;
    margin-bottom: 15px;
}

.descripcion {
    color: #666;
    margin-bottom: 15px;
}

.features-list {
    list-style: none;
    margin-bottom: 25px;
}

.features-list li {
    padding: 8px 0;
    border-bottom: 1px solid #e5e7eb;
}

.features-list li:last-child {
    border-bottom: none;
}

/* CONTACTO */
.contacto {
    background: #f0f9ff;
}

.info-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 30px;
    margin-bottom: 40px;
}

.info-item h3 {
    margin-bottom: 10px;
}

.info-item a {
    color: #2563eb;
    text-decoration: none;
}

.info-item a:hover {
    text-decoration: underline;
}

.redes-sociales {
    display: flex;
    gap: 20px;
    justify-content: center;
    margin-top: 30px;
}

.redes-sociales a {
    padding: 10px 20px;
    background: #2563eb;
    color: white;
    border-radius: 5px;
    text-decoration: none;
}

.redes-sociales a:hover {
    background: #1d4ed8;
}

/* LEGAL */
.legal {
    background: #f3f4f6;
    padding: 50px 0;
}

.legal-links {
    display: flex;
    gap: 20px;
    justify-content: center;
    margin-top: 30px;
    flex-wrap: wrap;
}

.legal-links a {
    padding: 10px 20px;
    background: white;
    border: 1px solid #d1d5db;
    border-radius: 5px;
    text-decoration: none;
    color: #2563eb;
}

.legal-links a:hover {
    background: #e5e7eb;
}

/* FOOTER */
footer {
    background: #1f2937;
    color: white;
    text-align: center;
    padding: 30px 0;
}

/* RESPONSIVE */
@media (max-width: 768px) {
    .nav-links {
        gap: 15px;
        font-size: 14px;
    }

    .hero h1 {
        font-size: 32px;
    }

    .plan-card.destacado {
        transform: scale(1);
    }

    .planes-grid {
        grid-template-columns: 1fr;
    }
}
```

---

## CUMPLIR REQUISITOS LEGALES

### Archivo: terminos.html

```html
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Términos y Condiciones - CaseritoAI</title>
</head>
<body>
    <h1>Términos y Condiciones</h1>

    <h2>1. Aceptación de Términos</h2>
    <p>
        Al acceder y usar CaseritoAI, aceptas estar ligado por estos términos y condiciones.
        Si no aceptas alguna parte de estos términos, no podrás usar el servicio.
    </p>

    <h2>2. Descripción del Servicio</h2>
    <p>
        CaseritoAI es una aplicación móvil para Android que permite a bodegueros y comerciantes
        gestionar ventas, fiados, inventario y compras usando comandos de voz.
    </p>

    <h2>3. Licencia de Uso</h2>
    <p>
        Se te otorga una licencia limitada, no exclusiva y revocable para usar CaseritoAI
        únicamente para propósitos personales y comerciales legítimos.
    </p>

    <h2>4. Limitación de Responsabilidad</h2>
    <p>
        Hamer AI & Data no es responsable por:
        - Pérdida de datos
        - Interrupciones del servicio por mantenimiento
        - Daños indirectos o consecuentes
    </p>

    <h2>5. Privacidad</h2>
    <p>
        Tu privacidad es importante. Lee nuestra Política de Privacidad para entender
        cómo manejamos tus datos.
    </p>

    <h2>6. Modificaciones</h2>
    <p>
        Nos reservamos el derecho de modificar estos términos en cualquier momento.
        Los cambios serán efectivos inmediatamente después de ser publicados.
    </p>

    <h2>7. Ley Aplicable</h2>
    <p>
        Estos términos se rigen por las leyes de la República del Perú.
    </p>

    <hr>
    <p><strong>Última actualización:</strong> Julio 2026</p>
</body>
</html>
```

### Archivo: politica-cambios.html

```html
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Política de Cambios y Devoluciones - CaseritoAI</title>
</head>
<body>
    <h1>Política de Cambios y Devoluciones</h1>

    <h2>1. Derecho de Devolución</h2>
    <p>
        Tienes derecho a solicitar una devolución dentro de 14 días calendarios
        desde la contratación del plan, sin necesidad de justificación.
    </p>

    <h2>2. Cómo Solicitar una Devolución</h2>
    <ol>
        <li>Contacta a soporte@caseritoai.com indicando tu intención de devolución</li>
        <li>Proporciona el número de compra y plan contratado</li>
        <li>Procesaremos tu solicitud en máximo 3 días hábiles</li>
    </ol>

    <h2>3. Reembolso</h2>
    <p>
        Las devoluciones se reembolsan al método de pago original.
        El reembolso se procesa en máximo 5-7 días hábiles después de la aprobación.
    </p>

    <h2>4. Cambio de Plan</h2>
    <p>
        Puedes cambiar de plan en cualquier momento. Si subes de plan, se te cobrará
        la diferencia prorrateada. Si bajas de plan, recibirás crédito.
    </p>

    <h2>5. Exclusiones</h2>
    <p>
        No aplica devolución si:
        - Más de 14 días han pasado desde la compra
        - Has usado más de 50% del período pagado
        - Solicitas devolución por tercera vez en un año
    </p>

    <hr>
    <p><strong>Última actualización:</strong> Julio 2026</p>
</body>
</html>
```

---

## IMPLEMENTAR LIBRO DE RECLAMACIONES

### Archivo: libro-reclamaciones.html

```html
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Libro de Reclamaciones - CaseritoAI</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        .form-group { margin-bottom: 15px; }
        label { display: block; font-weight: bold; margin-bottom: 5px; }
        input, textarea, select { width: 100%; padding: 8px; border: 1px solid #ccc; border-radius: 4px; }
        textarea { resize: vertical; min-height: 100px; }
        button { background: #2563eb; color: white; padding: 10px 20px; border: none; cursor: pointer; }
        .info { background: #f0f9ff; padding: 15px; margin-bottom: 20px; border-radius: 4px; }
    </style>
</head>
<body>
    <h1>Libro de Reclamaciones INDECOPI</h1>

    <div class="info">
        <p><strong>CaseritoAI - Hamer AI & Data S.A.C.</strong></p>
        <p>RUC: 20123456789</p>
        <p>Email: soporte@caseritoai.com</p>
        <p>Teléfono: +51 987 654 321</p>
    </div>

    <form id="reclamacionForm" onsubmit="registrarReclamacion(event)">
        <h2>Formulario de Reclamación</h2>

        <div class="form-group">
            <label for="nombre">Nombre Completo *</label>
            <input type="text" id="nombre" name="nombre" required>
        </div>

        <div class="form-group">
            <label for="email">Email *</label>
            <input type="email" id="email" name="email" required>
        </div>

        <div class="form-group">
            <label for="telefono">Teléfono *</label>
            <input type="tel" id="telefono" name="telefono" required>
        </div>

        <div class="form-group">
            <label for="dni">DNI *</label>
            <input type="text" id="dni" name="dni" placeholder="Ej: 12345678" required>
        </div>

        <div class="form-group">
            <label for="tipo">Tipo de Reclamación *</label>
            <select id="tipo" name="tipo" required>
                <option value="">Selecciona un tipo</option>
                <option value="servicio">Problema con el servicio</option>
                <option value="cobro">Cobro incorrecto</option>
                <option value="calidad">Calidad de servicio</option>
                <option value="otro">Otro</option>
            </select>
        </div>

        <div class="form-group">
            <label for="descripcion">Descripción de la Reclamación *</label>
            <textarea id="descripcion" name="descripcion" required></textarea>
        </div>

        <div class="form-group">
            <label for="monto">Monto en Disputa (S/) *</label>
            <input type="number" id="monto" name="monto" step="0.01" required>
        </div>

        <button type="submit">Registrar Reclamación</button>
    </form>

    <div id="mensaje" style="margin-top: 20px; padding: 15px; display: none; border-radius: 4px;"></div>

    <script>
        async function registrarReclamacion(event) {
            event.preventDefault();

            const datos = {
                nombre: document.getElementById('nombre').value,
                email: document.getElementById('email').value,
                telefono: document.getElementById('telefono').value,
                dni: document.getElementById('dni').value,
                tipo: document.getElementById('tipo').value,
                descripcion: document.getElementById('descripcion').value,
                monto: document.getElementById('monto').value,
                fecha: new Date().toISOString(),
                numero_reclamacion: 'REC-' + Math.random().toString(36).substr(2, 9).toUpperCase()
            };

            try {
                // Enviar a tu backend
                const response = await fetch('/api/reclamaciones', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(datos)
                });

                if (response.ok) {
                    const result = await response.json();
                    const mensajeEl = document.getElementById('mensaje');
                    mensajeEl.style.display = 'block';
                    mensajeEl.style.background = '#d1fae5';
                    mensajeEl.style.color = '#065f46';
                    mensajeEl.innerHTML = `
                        <strong>✓ Reclamación registrada</strong><br>
                        Número de reclamación: <strong>${result.numero_reclamacion}</strong><br>
                        Te contactaremos en máximo 7 días hábiles.
                    `;

                    // Limpiar formulario
                    document.getElementById('reclamacionForm').reset();
                } else {
                    throw new Error('Error al registrar reclamación');
                }
            } catch (error) {
                const mensajeEl = document.getElementById('mensaje');
                mensajeEl.style.display = 'block';
                mensajeEl.style.background = '#fee2e2';
                mensajeEl.style.color = '#7f1d1d';
                mensajeEl.innerHTML = `<strong>✗ Error:</strong> ${error.message}`;
            }
        }
    </script>
</body>
</html>
```

### Endpoint FastAPI para guardar reclamaciones

```python
# backend/app/api/v1/endpoints/reclamaciones.py

from fastapi import APIRouter, HTTPException
from sqlalchemy import Column, Integer, String, DateTime, Float, Text
from datetime import datetime
from app.database import Base, AsyncSessionLocal

router = APIRouter(prefix="/reclamaciones", tags=["reclamaciones"])

class Reclamacion(Base):
    __tablename__ = "reclamaciones"
    
    id = Column(Integer, primary_key=True)
    numero_reclamacion = Column(String, unique=True, index=True)
    nombre = Column(String)
    email = Column(String)
    telefono = Column(String)
    dni = Column(String)
    tipo = Column(String)
    descripcion = Column(Text)
    monto = Column(Float)
    estado = Column(String, default="registrada")
    fecha_creacion = Column(DateTime, default=datetime.utcnow)
    fecha_resolucion = Column(DateTime, nullable=True)
    respuesta = Column(Text, nullable=True)

@router.post("/api/reclamaciones")
async def crear_reclamacion(reclamacion: dict):
    """Registra una reclamación en la base de datos"""
    
    db = AsyncSessionLocal()
    try:
        nueva = Reclamacion(**reclamacion)
        db.add(nueva)
        await db.commit()
        
        # Enviar email al usuario
        await enviar_email_confirmacion(reclamacion['email'], reclamacion['numero_reclamacion'])
        
        # Enviar email a soporte
        await enviar_email_soporte(reclamacion)
        
        return {
            "numero_reclamacion": reclamacion['numero_reclamacion'],
            "mensaje": "Reclamación registrada correctamente"
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await db.close()

async def enviar_email_confirmacion(email: str, numero: str):
    """Envía email de confirmación al reclamante"""
    # Usar Resend o tu servicio de email
    print(f"Email de confirmación enviado a {email} - Número: {numero}")

async def enviar_email_soporte(reclamacion: dict):
    """Notifica al equipo de soporte"""
    print(f"Nueva reclamación: {reclamacion['numero_reclamacion']}")
```

---

## MOSTRAR PLANES COMO "PRODUCTOS"

Los planes deben tener:
- ✓ Foto
- ✓ Descripción clara
- ✓ Precio visible
- ✓ Mínimo 5 productos (tienes 3, agrega 2 más)

### Opciones para completar los 5 "productos":

1. **Plan Bodega Familiar** (S/ 29.90/mes)
2. **Plan Local** (S/ 49.90/mes)
3. **Plan Empresa** (S/ 79.90/mes)
4. **Soporte Premium** (S/ 19.90/mes)
5. **Capacitación Online** (S/ 49.90 - pago único)

---

## SSL/HTTPS EN TODO EL SITIO

### Opción A: Desplegar en Vercel (Recomendado)

```bash
# Instalar CLI de Vercel
npm install -g vercel

# Desplegar
vercel

# Automáticamente genera SSL para tu dominio
```

### Opción B: Desplegar en Netlify

```bash
npm install -g netlify-cli
netlify deploy --prod

# SSL automático incluido
```

### Opción C: Servidor propio (DigitalOcean, Hetzner)

```bash
# Instalar Certbot
sudo apt install certbot python3-certbot-nginx

# Generar certificado
sudo certbot certonly --standalone -d caseritoai.com

# Renovación automática
sudo systemctl enable certbot.timer
```

---

## USUARIO Y CONTRASEÑA DE PRUEBA

```
Para que Culqi pruebe el flujo de pago:

Email: prueba@caseritoai.com
Contraseña: Prueba123!

Este usuario debe tener permisos para:
- Ver planes
- Seleccionar un plan
- Completar flujo de pago con Culqi
- Ver confirmación de pago
```

---

## DOCUMENTO CHECKLIST PARA CULQI

Cuando solicites afiliar, envía este checklist completado:

```
CHECKLIST CULQI - CASERITOAI
================================

REQUISITOS GENERALES
[✓] Sitio web en HTTPS (SSL válido)
[✓] URL: https://www.caseritoai.com
[✓] Dominio apropiado para el negocio

INFORMACIÓN GENERAL
[✓] Descripción clara de qué ofrece: Gestión de negocio para bodegueros
[✓] Datos de contacto:
    - Teléfono: +51 987 654 321
    - Email: soporte@caseritoai.com
    - Dirección: Lima, Perú
[✓] Íconos de redes sociales redirigen a cuentas reales:
    - Facebook: facebook.com/caseritoai
    - LinkedIn: linkedin.com/company/hamer-ai-data
    - WhatsApp: Disponible

PRODUCTOS/SERVICIOS
[✓] Mínimo 5 productos mostrados:
    1. Plan Bodega Familiar (S/ 29.90/mes)
    2. Plan Local (S/ 49.90/mes)
    3. Plan Empresa (S/ 79.90/mes)
    4. Soporte Premium (S/ 19.90/mes)
    5. Capacitación Online (S/ 49.90)
    
[✓] Cada producto tiene:
    - Foto/imagen
    - Descripción clara
    - Precio visible

PROCESO DE COMPRA
[✓] Carrito o botón de compra
[✓] Flujo de checkout funcional
[✓] Integración con Culqi
[✓] Usuario de prueba: prueba@caseritoai.com
[✓] Contraseña de prueba: Prueba123!

INFORMACIÓN LEGAL
[✓] Términos y Condiciones: https://caseritoai.com/terminos.html
[✓] Política de Cambios/Devoluciones: https://caseritoai.com/politica-cambios.html
[✓] Libro de Reclamaciones INDECOPI: https://caseritoai.com/libro-reclamaciones.html
[✓] Libro de Reclamaciones INTEGRADO (no externo)

SEGURIDAD
[✓] SSL/HTTPS en todas las URLs
[✓] Certificado válido
[✓] Sin advertencias de seguridad

DATOS EMPRESA
Empresa: Hamer AI & Data S.A.C.
RUC: 20123456789
Régimen: Régimen General del Impuesto a la Renta
Representante Legal: [Tu nombre]
DNI: [Tu DNI]
```

---

## PRÓXIMOS PASOS

1. **Crear el sitio web** (copiar HTML/CSS arriba)
2. **Hospedar en Vercel/Netlify** (SSL automático)
3. **Apuntar dominio** caseritoai.com a tu sitio
4. **Crear cuenta en Culqi** y obtener credenciales
5. **Integrar Culqi** en el sitio (ver sección checkout.js abajo)
6. **Enviar checklist** a Culqi para aprobación
7. **Esperar afiliación** (3-7 días hábiles)

---

## CÓDIGO PARA CHECKOUT CON CULQI

```javascript
// checkout.js - Manejar pagos con Culqi

function abrirCheckout(plan, monto) {
    // Inicializar Culqi
    Culqi.publicKey = "pk_test_TU_PUBLIC_KEY_AQUI"; // Obtener de Culqi

    const checkout = Culqi.checkout({
        title: "CaseritoAI - Plan " + plan,
        currency: "PEN",
        amount: Math.round(monto * 100), // En centavos
        description: "Suscripción mensual - " + plan,
        order: "order_" + Date.now(),
        client_email: "cliente@example.com",
        img: "https://caseritoai.com/logo.png",
        modal: true,
        autoclose: false,
        installments: false, // Sin cuotas
        installmentsvisible: false,
    });

    checkout.open();
}

// Manejar respuesta de Culqi
document.addEventListener('Culqi.CheckoutFormResponse', async (e) => {
    if (e.detail.token) {
        const token = e.detail.token.id;
        
        // Enviar token al backend para procesar pago
        const response = await fetch('/api/v1/suscripcion/pagar', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                plan: 'familiar',
                monto: 29.90,
                token: token,
                email: e.detail.token.email
            })
        });

        const result = await response.json();
        
        if (result.success) {
            alert('✓ Pago realizado correctamente');
            window.location.href = '/gracias.html';
        } else {
            alert('✗ Error en el pago: ' + result.error);
        }
    }
});
```

---

Con esta guía completa puedes afiliar CaseritoAI a Culqi. ¡Suerte! 🚀

