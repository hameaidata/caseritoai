"""
[v2] Páginas web públicas que exige Google Play.

  GET /privacidad        Política de privacidad (URL obligatoria en la ficha de Play)
  GET /eliminar-cuenta   Solicitud de eliminación de cuenta SIN tener la app
                         instalada (URL obligatoria en "Seguridad de los datos")

[APRENDE] Las sirve la misma API (misma Lambda, mismo dominio con HTTPS de
CloudFront): no hace falta otro hosting. Son públicas e iguales para todos,
por eso llevan Cache-Control cacheable (a diferencia del resto de la API,
que sale con no-store). La política tiene que describir lo que la app HACE
de verdad: Google la compara con el formulario de Seguridad de los datos y
con los permisos del APK, y una discrepancia es motivo de rechazo.
"""
from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(include_in_schema=False)

EMAIL = "info@hameraidata.com"
WHATSAPP = "+51 975 682 160"
ACTUALIZACION = "diciembre de 2026"
CACHE_PUBLICA = {"Cache-Control": "public, max-age=3600, s-maxage=3600"}

_ESTILO = """
<style>
 body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:760px;margin:0 auto;padding:24px 18px 64px;color:#1f2933;line-height:1.6}
 h1{color:#2C4257;font-size:1.6rem;margin-bottom:4px} h2{color:#2C4257;font-size:1.15rem;margin-top:28px}
 .meta{color:#6b7785;font-size:.9rem} ul{padding-left:20px} li{margin:4px 0}
 .caja{border:1px solid #d6dde4;border-radius:10px;padding:18px;margin:18px 0;background:#f8fafb}
 label{display:block;font-weight:600;margin-top:12px} input{width:100%;box-sizing:border-box;padding:10px;border:1px solid #b9c3cd;border-radius:8px;font-size:1rem}
 button{margin-top:16px;padding:11px 18px;border:0;border-radius:8px;font-size:1rem;font-weight:600;cursor:pointer}
 .peligro{background:#b42318;color:#fff} .neutro{background:#2C4257;color:#fff}
 .msg{margin-top:12px;font-weight:600} .ok{color:#067647} .err{color:#b42318}
 table{border-collapse:collapse;width:100%;font-size:.95rem} td,th{border:1px solid #d6dde4;padding:8px;text-align:left;vertical-align:top}
</style>"""


def _pagina(titulo: str, cuerpo: str) -> HTMLResponse:
    html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{titulo} — CaseritoAI</title>{_ESTILO}</head>
<body>{cuerpo}<p class="meta" style="margin-top:40px">CaseritoAI · hamer ai &amp; data · {EMAIL} · WhatsApp {WHATSAPP}</p></body></html>"""
    return HTMLResponse(html, headers=CACHE_PUBLICA)


@router.get("/privacidad")
async def privacidad():
    return _pagina("Política de privacidad", f"""
<h1>Política de privacidad de CaseritoAI</h1>
<p class="meta">Responsable: hamer ai &amp; data · Última actualización: {ACTUALIZACION}</p>
<p>CaseritoAI es una aplicación para que bodegas y pequeños negocios registren ventas, fiados, pagos, inventario y proveedores, también por voz. Esta política explica qué datos tratamos, para qué y cómo puedes eliminarlos.</p>

<h2>1. Datos que tratamos</h2>
<table>
<tr><th>Dato</th><th>Para qué</th></tr>
<tr><td>Registro: tu nombre, correo, nombre y celular del negocio, contraseña (guardada cifrada con bcrypt)</td><td>Crear y proteger tu cuenta</td></tr>
<tr><td>Datos del negocio que tú ingresas: clientes (nombre, celular), proveedores, productos, ventas, fiados y pagos</td><td>Que la app funcione y sincronice entre tus dispositivos</td></tr>
<tr><td>Imágenes que tú eliges: logo del negocio y códigos QR de Yape/Plin</td><td>Mostrarlos en la app al cobrar</td></tr>
<tr><td>Audio de voz, solo cuando presionas el botón de micrófono</td><td>Convertirlo en texto e interpretar montos. <b>No guardamos las grabaciones</b></td></tr>
<tr><td>Contactos del teléfono, solo cuando eliges “importar desde contactos”</td><td>Mostrarte tu agenda <b>en tu propio celular</b> para que elijas un contacto. Solo se envía y guarda el nombre y número del contacto que eliges, como cliente. No subimos tu agenda</td></tr>
<tr><td>Datos técnicos: modelo/sistema del dispositivo, dirección IP de la sesión, registros de errores</td><td>Seguridad (sesiones y límite de dispositivos) y soporte técnico</td></tr>
<tr><td>Pagos de la suscripción</td><td>Los procesa Culqi. <b>Nunca recibimos ni guardamos los datos de tu tarjeta</b></td></tr>
</table>

<h2>2. Con quién se comparten (proveedores que procesan datos por nosotros)</h2>
<ul>
<li><b>Amazon Web Services</b> (EE. UU.): servidores de la aplicación.</li>
<li><b>Neon</b> (EE. UU.): base de datos.</li>
<li><b>Upstash</b> (EE. UU.): sesiones activas (caché temporal).</li>
<li><b>OpenAI</b>: transcripción e interpretación del audio de voz.</li>
<li><b>Culqi</b>: cobro de la suscripción.</li>
<li><b>Google</b>: distribución de la app (Google Play) y envío de correos de recuperación de contraseña.</li>
</ul>
<p>No vendemos tus datos ni los usamos para publicidad.</p>

<h2>3. Permisos del teléfono</h2>
<ul>
<li><b>Micrófono</b>: registrar por voz. Opcional.</li>
<li><b>Contactos</b>: importar un cliente desde tu agenda, solo cuando tú lo pides. Opcional.</li>
<li><b>Notificaciones</b>: recordatorios. Opcional.</li>
<li><b>Imágenes</b>: se usan con el selector de fotos del sistema; la app solo recibe la imagen que eliges.</li>
</ul>

<h2>4. Seguridad</h2>
<p>Toda la comunicación viaja cifrada (HTTPS/TLS). Las contraseñas se guardan cifradas (bcrypt). Puedes cerrar la sesión de cualquier dispositivo desde la app.</p>

<h2>5. Conservación y eliminación</h2>
<ul>
<li>Puedes eliminar tu cuenta <b>desde la app</b> (Acerca de → Eliminar mi cuenta) o <b>desde la web</b>: <a href="/eliminar-cuenta">caseritoai.hameraidata.com/eliminar-cuenta</a>.</li>
<li>Si eres el <b>dueño</b> del negocio: el acceso se cierra de inmediato y <b>todos los datos del negocio se borran definitivamente a los 30 días</b>. Durante ese plazo puedes cancelar la eliminación.</li>
<li>Si eres <b>empleado</b>: tu cuenta se elimina de inmediato (se borran tu nombre y correo). Las ventas que registraste pertenecen al negocio y las conserva su dueño.</li>
<li>Los registros técnicos (logs) se borran automáticamente a los 30 días.</li>
</ul>

<h2>6. Menores de edad</h2>
<p>CaseritoAI es una herramienta de gestión para negocios y no está dirigida a menores de 18 años.</p>

<h2>7. Contacto y cambios</h2>
<p>Para cualquier consulta sobre tus datos: <a href="mailto:{EMAIL}">{EMAIL}</a> o WhatsApp {WHATSAPP}. Si cambiamos esta política, actualizaremos la fecha de arriba.</p>
""")


@router.get("/eliminar-cuenta")
async def eliminar_cuenta():
    return _pagina("Eliminar cuenta", f"""
<h1>Eliminar tu cuenta de CaseritoAI</h1>
<p>Puedes hacerlo aquí aunque ya no tengas la app instalada. También puedes hacerlo desde la app: <b>Acerca de → Eliminar mi cuenta</b>.</p>
<div class="caja">
<b>Qué pasa al eliminar</b>
<ul>
<li><b>Dueño del negocio</b>: se cierra el acceso de todos los usuarios del negocio de inmediato, y <b>a los 30 días se borran definitivamente</b> todos sus datos (clientes, ventas, fiados, inventario, proveedores, configuración). Durante esos 30 días puedes cancelar.</li>
<li><b>Empleado</b>: se elimina solo tu cuenta, de inmediato. Las ventas que registraste las conserva el negocio.</li>
</ul>
</div>

<h2>Solicitar eliminación</h2>
<form id="f-eliminar" class="caja">
<label for="e1">Correo</label><input id="e1" type="email" required autocomplete="username">
<label for="p1">Contraseña</label><input id="p1" type="password" required autocomplete="current-password">
<label for="c1">Escribe ELIMINAR para confirmar</label><input id="c1" required>
<button class="peligro" type="submit">Eliminar mi cuenta</button><div id="m1" class="msg" role="status"></div>
</form>

<h2>Recuperar mi cuenta (cancelar la eliminación)</h2>
<form id="f-cancelar" class="caja">
<label for="e2">Correo del dueño</label><input id="e2" type="email" required autocomplete="username">
<label for="p2">Contraseña</label><input id="p2" type="password" required autocomplete="current-password">
<button class="neutro" type="submit">Cancelar la eliminación</button><div id="m2" class="msg" role="status"></div>
</form>
<p class="meta">¿Olvidaste tu contraseña o necesitas ayuda? Escríbenos a <a href="mailto:{EMAIL}">{EMAIL}</a>. Ver la <a href="/privacidad">política de privacidad</a>.</p>
<script>
async function enviar(url, body, salida){{
  salida.className='msg'; salida.textContent='Procesando…';
  try{{
    const r = await fetch(url,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});
    const d = await r.json().catch(()=>({{}}));
    const det = Array.isArray(d.detail) ? 'Revisa los datos ingresados.' : d.detail;
    salida.className = 'msg ' + (r.ok ? 'ok' : 'err');
    salida.textContent = r.ok ? d.mensaje : (det || 'No se pudo completar la solicitud.');
  }}catch(e){{ salida.className='msg err'; salida.textContent='Sin conexión. Intenta de nuevo.'; }}
}}
document.getElementById('f-eliminar').onsubmit = e => {{ e.preventDefault();
  enviar('/api/v1/cuenta/eliminar-web',{{email:e1.value.trim(),password:p1.value,confirmacion:c1.value}},m1); }};
document.getElementById('f-cancelar').onsubmit = e => {{ e.preventDefault();
  enviar('/api/v1/cuenta/cancelar-eliminacion',{{email:e2.value.trim(),password:p2.value}},m2); }};
</script>
""")
