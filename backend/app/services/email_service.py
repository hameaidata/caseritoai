"""
Servicio de envío de email — recuperación de contraseña y avisos de
vencimiento de suscripción.

Usa Resend (resend.com) como proveedor principal — sin dependencias extra,
solo urllib que viene en Python.

Configurar en .env:
  RESEND_API_KEY=re_xxxxxxxxxxxx   ← obtener en resend.com (gratis, 3000 emails/mes)

Como fallback, si no hay RESEND_API_KEY, intenta SMTP:
  SMTP_HOST=smtp.gmail.com
  SMTP_PORT=587
  SMTP_USER=tucorreo@gmail.com
  SMTP_PASSWORD=app_password_de_16_chars
  SMTP_FROM=CaseritoAI <tucorreo@gmail.com>

En desarrollo sin ninguna clave: imprime el contenido en los logs del backend.
"""
import asyncio
import json
import logging
import smtplib
import ssl
import urllib.request
from datetime import date, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from functools import partial

from app.core.config import settings

log = logging.getLogger("email_service")


# ─────────────────────────────────────────────────────────────────────────────
# Envío genérico — Resend → SMTP → log (en ese orden). Ambos canales
# (recuperación de contraseña, avisos de vencimiento) pasan por aquí.
# ─────────────────────────────────────────────────────────────────────────────

def _send_resend(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    from_addr = settings.SMTP_FROM or "CaseritoAI <onboarding@resend.dev>"

    payload = json.dumps({
        "from": from_addr,
        "to": [to_email],
        "subject": subject,
        "html": html_body,
        "text": text_body,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        headers={
            "Authorization": f"Bearer {settings.RESEND_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read())
        log.info(f"[RESEND] Email enviado a {to_email} — id: {result.get('id')}")


def _send_smtp(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM or f"CaseritoAI <{settings.SMTP_USER}>"
    msg["To"] = to_email
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    context = ssl.create_default_context()
    # .strip(): una contraseña de aplicación de Gmail pegada desde el panel de
    # Google (o desde un archivo de variables de entorno) a veces arrastra un
    # espacio o salto de línea invisible al principio/final - Gmail rechaza
    # eso como credencial inválida (535 "Username and Password not accepted")
    # aunque la contraseña en sí sea correcta. No afecta contraseñas que ya
    # estaban limpias.
    usuario_smtp = settings.SMTP_USER.strip()
    password_smtp = settings.SMTP_PASSWORD.strip()
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
        server.ehlo()
        server.starttls(context=context)
        # [v2.1] Un solo intento AUTH PLAIN en vez de server.login(): login()
        # prueba varios métodos y, tras el primer rechazo, Gmail corta la
        # conexión — el log mostraba "Connection unexpectedly closed" y ocultaba
        # el error real (535 = contraseña de aplicación inválida o revocada).
        server.ehlo()
        server.user, server.password = usuario_smtp, password_smtp
        server.auth("PLAIN", server.auth_plain)
        server.sendmail(usuario_smtp, to_email, msg.as_string())
        log.info(f"[SMTP] Email enviado a {to_email}")


def _send_sync(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    """Intenta Resend → SMTP → log (en ese orden)."""

    if settings.RESEND_API_KEY:
        _send_resend(to_email, subject, html_body, text_body)
        return

    if settings.SMTP_HOST and settings.SMTP_USER and settings.SMTP_PASSWORD:
        _send_smtp(to_email, subject, html_body, text_body)
        return

    log.warning(
        f"\n{'='*50}\n"
        f"[EMAIL-SIM] Para: {to_email}\n"
        f"Asunto: {subject}\n"
        f"{text_body}\n"
        f"(configura RESEND_API_KEY en .env para enviar emails reales)\n"
        f"{'='*50}"
    )


async def enviar_email(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    """Entry point async genérico — no bloquea el event loop."""
    loop = asyncio.get_event_loop()
    fn = partial(_send_sync, to_email, subject, html_body, text_body)
    await loop.run_in_executor(None, fn)


def _envoltorio_html(titulo_header: str, contenido_html: str) -> str:
    """Envoltorio visual compartido por todos los correos (header navy + card blanca)."""
    return f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#FAFAF9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#FAFAF9;padding:40px 20px;">
    <tr><td align="center">
      <table width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:#FFFFFF;border-radius:16px;border:1px solid #E5E3DF;overflow:hidden;">
        <tr>
          <td style="background:#2C4257;padding:28px 32px;text-align:center;">
            <h1 style="margin:0;color:#FFFFFF;font-size:22px;font-weight:700;">CaseritoAI</h1>
            <p style="margin:4px 0 0;color:#F4F1EC;font-size:13px;">{titulo_header}</p>
          </td>
        </tr>
        <tr>
          <td style="padding:32px;">
            {contenido_html}
          </td>
        </tr>
        <tr>
          <td style="background:#FAFAF9;padding:16px 32px;border-top:1px solid #E5E3DF;text-align:center;">
            <p style="margin:0;color:#94A3B8;font-size:12px;">CaseritoAI — Sistema de gestión para bodegas peruanas · Hamer AI & Data</p>
          </td>
        </tr>
      </table>
    </td></tr>
  </table>
</body>
</html>"""


# ─────────────────────────────────────────────────────────────────────────────
# Recuperación de contraseña
# ─────────────────────────────────────────────────────────────────────────────

async def enviar_codigo_recuperacion(to_email: str, nombre: str, codigo: str) -> None:
    text_body = f"""Hola {nombre},

Tu código de recuperación de contraseña es:

    {codigo}

Válido por 15 minutos · Solo puede usarse una vez.

Si no solicitaste este cambio, ignora este correo.

— CaseritoAI
"""
    contenido = f"""
    <p style="margin:0 0 8px;color:#64748B;font-size:14px;">Hola, <strong style="color:#0F172A;">{nombre}</strong></p>
    <p style="margin:0 0 24px;color:#475569;font-size:15px;line-height:1.6;">
      Ingresa este código en la app para recuperar tu contraseña:
    </p>
    <div style="background:#E7EBEE;border:2px dashed #2C4257;border-radius:12px;padding:24px;text-align:center;margin:0 0 24px;">
      <p style="margin:0 0 4px;color:#2C4257;font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:1px;">Código de verificación</p>
      <p style="margin:0;color:#1E2E3D;font-size:40px;font-weight:800;letter-spacing:8px;font-family:'Courier New',monospace;">{codigo}</p>
    </div>
    <p style="margin:0 0 24px;color:#64748B;font-size:13px;text-align:center;">
      Válido por <strong>15 minutos</strong> · Solo puede usarse <strong>una vez</strong>
    </p>
    <div style="background:#F3ECDE;border-radius:8px;padding:12px 16px;">
      <p style="margin:0;color:#A97A35;font-size:13px;">
        Si no solicitaste este cambio, ignora este correo.
      </p>
    </div>
    """
    html_body = _envoltorio_html("Recuperación de contraseña", contenido)
    await enviar_email(to_email, "Código de recuperación — CaseritoAI", html_body, text_body)


# ─────────────────────────────────────────────────────────────────────────────
# Avisos de vencimiento de suscripción
# ─────────────────────────────────────────────────────────────────────────────

def _formatear_fecha(f: date) -> str:
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
             "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{f.day} de {meses[f.month - 1]}"


_WHATSAPP_SOPORTE = "+51 975 682 160"


def _pago_texto(url_pago: str | None) -> str:
    """[v2.3] Cómo pagar: el enlace seguro (página /pagar) o, sin enlace, WhatsApp.
    Nunca "desde la app": la app no cobra (política de pagos de Google Play)."""
    if url_pago:
        return f"Paga tu plan con este enlace seguro (Culqi):\n{url_pago}\nTu plan se activa al instante."
    return f"Para pagar tu plan, escríbenos por WhatsApp: {_WHATSAPP_SOPORTE}"


def _pago_html(url_pago: str | None, texto_boton: str = "Pagar mi plan") -> str:
    if url_pago:
        return f"""
    <div style="text-align:center;margin:0 0 20px;">
      <a href="{url_pago}" style="display:inline-block;background:#2C4257;color:#FFFFFF;text-decoration:none;
         font-weight:700;font-size:15px;padding:14px 28px;border-radius:10px;">{texto_boton}</a>
      <p style="margin:10px 0 0;color:#64748B;font-size:12px;">Pago seguro con Culqi · tu plan se activa al instante</p>
    </div>"""
    return f"""
    <p style="margin:0 0 20px;color:#475569;font-size:14px;">
      Para pagar tu plan, escríbenos por WhatsApp: <strong>{_WHATSAPP_SOPORTE}</strong>
    </p>"""


async def enviar_recordatorio_vencimiento(
    to_email: str, nombre: str, dias_restantes: int, fecha_vencimiento: date, nombre_plan: str,
    url_pago: str | None = None,
) -> None:
    """
    dias_restantes: 2 o 1. El asunto y el tono cambian ligeramente para que
    el aviso de 1 día se sienta más urgente que el de 2.
    """
    fecha_txt = _formatear_fecha(fecha_vencimiento)
    urgente = dias_restantes <= 1
    palabra_dia = "mañana" if dias_restantes == 1 else f"en {dias_restantes} días"

    text_body = f"""Hola {nombre},

Tu plan {nombre_plan} de CaseritoAI vence {palabra_dia} ({fecha_txt}).

Para seguir usando la app sin interrupciones, renueva tu plan antes de esa fecha.
{_pago_texto(url_pago)}

Si tu plan vence, no perderás ningún dato — solo se bloqueará el acceso hasta
que renueves.

— CaseritoAI
"""
    color = "#A34444" if urgente else "#A97A35"
    fondo = "#F1E5E5" if urgente else "#F3ECDE"
    contenido = f"""
    <p style="margin:0 0 8px;color:#64748B;font-size:14px;">Hola, <strong style="color:#0F172A;">{nombre}</strong></p>
    <div style="background:{fondo};border-radius:12px;padding:20px;text-align:center;margin:0 0 20px;">
      <p style="margin:0 0 4px;color:{color};font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">Tu plan vence {palabra_dia}</p>
      <p style="margin:0;color:{color};font-size:22px;font-weight:800;">{fecha_txt}</p>
    </div>
    <p style="margin:0 0 20px;color:#475569;font-size:15px;line-height:1.6;">
      Tu plan <strong>{nombre_plan}</strong> está por vencer. Renuévalo para seguir registrando
      ventas, fiados y compras sin interrupciones.
    </p>
    {_pago_html(url_pago, "Renovar mi plan")}
    <p style="margin:0;color:#64748B;font-size:13px;line-height:1.5;">
      Si el plan vence, no se elimina ningún dato — solo se bloquea el acceso hasta que renueves.
    </p>
    """
    html_body = _envoltorio_html("Aviso de vencimiento", contenido)
    asunto = "Tu plan vence mañana — CaseritoAI" if urgente else f"Tu plan vence en {dias_restantes} días — CaseritoAI"
    await enviar_email(to_email, asunto, html_body, text_body)


async def enviar_recordatorio_prueba(to_email: str, nombre: str, dias_restantes: int, fecha_fin: date,
                                     premio: dict | None = None, url_pago: str | None = None) -> None:
    """[v2.2] La prueba gratuita termina en 2 días o mañana. Si aún puede ganar los
    días extra, se lo recuerda con lo que le falta."""
    fecha_txt = _formatear_fecha(fecha_fin)
    urgente = dias_restantes <= 1
    palabra_dia = "mañana" if dias_restantes == 1 else f"en {dias_restantes} días"
    extra = ""
    if premio and premio.get("disponible") and not premio.get("aplicado"):
        faltan = []
        if premio["productos"] < premio["productos_meta"]:
            faltan.append(f"cargar {premio['productos_meta'] - premio['productos']} producto(s) más a tu inventario")
        if premio["ventas"] < premio["ventas_meta"]:
            faltan.append(f"registrar {premio['ventas_meta'] - premio['ventas']} venta(s) más")
        if faltan:
            extra = (f"¿Quieres {premio['dias']} días más gratis? Solo te falta " + " y ".join(faltan) + ".")
    text_body = f"""Hola {nombre},

Tu prueba gratuita de CaseritoAI termina {palabra_dia} ({fecha_txt}).
{extra}

Para seguir usando la app cuando termine la prueba, elige tu plan.
{_pago_texto(url_pago)}
Tus datos no se borran: si la prueba termina, solo se bloquea el acceso hasta que elijas un plan.

— CaseritoAI
"""
    color = "#A34444" if urgente else "#A97A35"
    fondo = "#F1E5E5" if urgente else "#F3ECDE"
    bloque_extra = (f'<p style="margin:0 0 16px;color:#0F172A;font-size:15px;line-height:1.6;">🎁 {extra}</p>'
                    if extra else "")
    contenido = f"""
    <p style="margin:0 0 8px;color:#64748B;font-size:14px;">Hola, <strong style="color:#0F172A;">{nombre}</strong></p>
    <div style="background:{fondo};border-radius:12px;padding:20px;text-align:center;margin:0 0 20px;">
      <p style="margin:0 0 4px;color:{color};font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">Tu prueba gratuita termina {palabra_dia}</p>
      <p style="margin:0;color:{color};font-size:22px;font-weight:800;">{fecha_txt}</p>
    </div>
    {bloque_extra}
    <p style="margin:0 0 20px;color:#475569;font-size:15px;line-height:1.6;">
      Para seguir registrando ventas, fiados y compras cuando termine la prueba, elige tu plan.
    </p>
    {_pago_html(url_pago, "Elegir y pagar mi plan")}
    <p style="margin:0;color:#64748B;font-size:13px;line-height:1.5;">
      Tus datos no se borran: si la prueba termina, solo se bloquea el acceso hasta que elijas un plan.
    </p>
    """
    html_body = _envoltorio_html("Tu prueba gratuita", contenido)
    asunto = ("Tu prueba gratuita termina mañana — CaseritoAI" if urgente
              else f"Tu prueba gratuita termina en {dias_restantes} días — CaseritoAI")
    await enviar_email(to_email, asunto, html_body, text_body)


async def enviar_aviso_plan_vencido(to_email: str, nombre: str, nombre_plan: str, url_pago: str | None = None) -> None:
    """Se envía cuando el plan efectivamente vence y se corta el acceso."""
    text_body = f"""Hola {nombre},

Tu plan {nombre_plan} de CaseritoAI venció y tu acceso quedó bloqueado.

Ningún dato se eliminó: tus ventas, fiados, proveedores e inventario siguen
guardados tal cual los dejaste. Apenas renueves tu plan, vuelves a tener acceso
completo de inmediato.

{_pago_texto(url_pago)}

— CaseritoAI
"""
    contenido = f"""
    <p style="margin:0 0 16px;color:#475569;font-size:15px;line-height:1.6;">
      Tu plan venció y el acceso a CaseritoAI quedó bloqueado.
    </p>
    <div style="background:#F1E5E5;border-radius:8px;padding:16px;margin:0 0 20px;">
      <p style="margin:0;color:#A34444;font-size:14px;line-height:1.5;">
        Ningún dato se eliminó — tus ventas, fiados, proveedores e inventario siguen
        guardados tal cual. Apenas renueves, recuperas el acceso completo de inmediato.
      </p>
    </div>
    {_pago_html(url_pago, "Renovar mi plan")}
    """
    html_body = _envoltorio_html("Plan vencido", contenido)
    await enviar_email(to_email, "Tu plan venció — CaseritoAI", html_body, text_body)


async def enviar_enlace_pago(to_email: str, nombre: str, negocio: str, url_pago: str, horas: int) -> None:
    """[v2.3] El cliente pidió su enlace de pago desde la web (caserito.hameraidata.com/pagar)."""
    from html import escape
    text_body = f"""Hola {nombre},

Pediste el enlace para pagar el plan de {negocio} en CaseritoAI:

{url_pago}

Pago seguro con Culqi · tu plan se activa al instante.
El enlace vence en {horas} horas y sirve para un solo pago.

Si no lo pediste tú, ignora este correo: nadie puede ver tus datos con él.

— CaseritoAI
"""
    contenido = f"""
    <p style="margin:0 0 8px;color:#64748B;font-size:14px;">Hola, <strong style="color:#0F172A;">{escape(nombre)}</strong></p>
    <p style="margin:0 0 20px;color:#475569;font-size:15px;line-height:1.6;">
      Aquí está el enlace para pagar el plan de <strong>{escape(negocio)}</strong>.
    </p>
    {_pago_html(url_pago, "Pagar mi plan")}
    <p style="margin:0;color:#64748B;font-size:13px;line-height:1.5;text-align:center;">
      Vence en {horas} horas y sirve para un solo pago.<br>
      Si no lo pediste tú, ignora este correo: nadie puede ver tus datos con él.
    </p>
    """
    html_body = _envoltorio_html("Tu enlace de pago", contenido)
    await enviar_email(to_email, "Tu enlace para pagar CaseritoAI", html_body, text_body)


# ─────────────────────────────────────────────────────────────────────────────
# [v2.1] Alerta: un dispositivo más del que permite el plan intentó ingresar
# ─────────────────────────────────────────────────────────────────────────────

async def enviar_alerta_dispositivos(
    to_email: str, nombre_admin: str, nombre_usuario: str, email_usuario: str,
    equipo: str, max_dispositivos: int, cuando: datetime,
) -> None:
    """Por privacidad y seguridad NO incluye la IP del dispositivo."""
    from html import escape
    from zoneinfo import ZoneInfo

    lima = cuando.astimezone(ZoneInfo("America/Lima"))
    hora = f"{_formatear_fecha(lima.date())}, {lima:%H:%M}"
    plan = "1 dispositivo" if max_dispositivos == 1 else f"{max_dispositivos} dispositivos"
    text_body = f"""Hola {nombre_admin},

Un dispositivo intentó ingresar a CaseritoAI y fue bloqueado porque tu plan
permite {plan} conectados a la vez y ya estaban todos en uso.

  Usuario: {nombre_usuario} ({email_usuario})
  Equipo:  {equipo}
  Hora:    {hora} (hora de Lima)

Si fue alguien de tu equipo, expulsa un dispositivo que ya no uses desde
Panel de administración → Dispositivos, o mejora tu plan en "Suscripción".
Si no reconoces este intento, cambia la contraseña de ese usuario.

— CaseritoAI
"""
    e = escape
    contenido = f"""
    <p style="margin:0 0 8px;color:#64748B;font-size:14px;">Hola, <strong style="color:#0F172A;">{e(nombre_admin)}</strong></p>
    <div style="background:#F1E5E5;border-radius:12px;padding:20px;margin:0 0 20px;">
      <p style="margin:0 0 4px;color:#A34444;font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;">Ingreso bloqueado</p>
      <p style="margin:0;color:#A34444;font-size:16px;font-weight:700;">Tu plan permite {plan} y ya están todos en uso</p>
    </div>
    <table style="width:100%;font-size:14px;color:#475569;margin:0 0 20px;" cellpadding="4">
      <tr><td style="color:#64748B;">Usuario</td><td><strong>{e(nombre_usuario)}</strong> ({e(email_usuario)})</td></tr>
      <tr><td style="color:#64748B;">Equipo</td><td>{e(equipo)}</td></tr>
      <tr><td style="color:#64748B;">Hora</td><td>{hora} (hora de Lima)</td></tr>
    </table>
    <p style="margin:0 0 12px;color:#475569;font-size:15px;line-height:1.6;">
      Si fue alguien de tu equipo, expulsa un dispositivo que ya no uses desde
      <strong>Panel de administración → Dispositivos</strong>, o mejora tu plan en <strong>Suscripción</strong>.
    </p>
    <p style="margin:0;color:#64748B;font-size:13px;line-height:1.5;">
      Si no reconoces este intento, cambia la contraseña de ese usuario.
    </p>
    """
    await enviar_email(to_email, "Un dispositivo fue bloqueado por el límite de tu plan — CaseritoAI",
                       _envoltorio_html("Dispositivos", contenido), text_body)
