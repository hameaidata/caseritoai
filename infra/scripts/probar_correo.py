"""
[v2.1] Diagnóstico del envío de correos (recuperación de contraseña).

Uso (PowerShell, desde la raíz del repo):
    python infra/scripts/probar_correo.py                      # solo prueba el login en Gmail
    python infra/scripts/probar_correo.py tucorreo@dominio.com # además envía un correo de prueba

Lee SMTP_* de infra/aws/caseritoai-lambda-env.json (el mismo archivo que se
sincroniza a la Lambda). NUNCA imprime la contraseña.

[APRENDE] Gmail solo acepta "contraseñas de aplicación" (16 letras, se crean en
myaccount.google.com → Seguridad → Verificación en 2 pasos → Contraseñas de
aplicación). Si cambias la contraseña normal de la cuenta o desactivas la
verificación en 2 pasos, Google REVOCA todas las contraseñas de aplicación y
el envío empieza a fallar con 535 sin que la app cambie nada.
"""
import json
import smtplib
import ssl
import sys
from email.mime.text import MIMEText
from pathlib import Path

ENV = Path(__file__).resolve().parents[1] / "aws" / "caseritoai-lambda-env.json"
v = json.loads(ENV.read_text(encoding="utf-8"))
v = v.get("Variables", v)

host, port = v.get("SMTP_HOST", ""), int(v.get("SMTP_PORT") or 587)
user, pw = v.get("SMTP_USER", "").strip(), v.get("SMTP_PASSWORD", "").strip()
print(f"Archivo: {ENV}")
print(f"SMTP_HOST={host!r} SMTP_PORT={port} SMTP_USER={user!r} SMTP_FROM={v.get('SMTP_FROM')!r}")
utiles = len(pw.replace(" ", ""))
print("SMTP_PASSWORD:", "(vacía)" if not pw else f"{utiles} caracteres (sin contar espacios)")
print(f"RESEND_API_KEY: {'definida (tiene prioridad sobre SMTP)' if v.get('RESEND_API_KEY') else 'vacía (se usa SMTP)'}")
# [v2.1] ¿Tiene FORMA de contraseña de aplicación? (16 letras minúsculas a-z).
# Se revisa el formato, nunca se imprime el valor.
limpia = pw.replace(" ", "")
es_app = len(limpia) == 16 and limpia.isascii() and limpia.isalpha() and limpia.islower()
print("Formato de contraseña de aplicación (16 letras minúsculas):",
      "SÍ" if es_app else "NO → parece tu contraseña NORMAL de Gmail; esa no sirve para SMTP")


def diagnostico_auth():
    """Hace el AUTH LOGIN paso a paso e imprime SOLO lo que responde Gmail."""
    import base64
    print("\nDiagnóstico paso a paso (respuestas de Gmail):")
    try:
        s = smtplib.SMTP(host, 587, timeout=15)
        s.ehlo(); s.starttls(context=ssl.create_default_context()); s.ehlo()
        print("  métodos AUTH ofrecidos:", s.esmtp_features.get("auth", "(ninguno)"))
        for etiqueta, linea in (("AUTH LOGIN", "AUTH LOGIN"),
                                ("usuario", base64.b64encode(user.encode()).decode()),
                                ("contraseña", base64.b64encode(limpia.encode()).decode())):
            s.putcmd(linea)
            codigo, msg = s.getreply()
            print(f"  tras enviar {etiqueta:<10} → {codigo} {msg.decode(errors='replace')[:160]}")
            if codigo >= 400:
                break
        s.close()
    except smtplib.SMTPServerDisconnected:
        print(f"  → Gmail cerró la conexión sin responder (tras el último paso mostrado)")
    except Exception as e:
        print(f"  → {type(e).__name__}: {e}")


if not (host and user and pw):
    sys.exit("✗ Falta SMTP_HOST, SMTP_USER o SMTP_PASSWORD: la Lambda solo escribe el correo en los logs ([EMAIL-SIM]).")

def probar(puerto):
    """587 = STARTTLS (el que usa la Lambda) · 465 = SSL directo (alternativa)."""
    paso = "conectar"
    try:
        if puerto == 465:
            s = smtplib.SMTP_SSL(host, 465, timeout=15, context=ssl.create_default_context())
        else:
            s = smtplib.SMTP(host, puerto, timeout=15)
            paso = "ehlo"; s.ehlo()
            paso = "starttls"; s.starttls(context=ssl.create_default_context())
        with s:
            paso = "login"; s.ehlo(); s.user, s.password = user, pw; s.auth("PLAIN", s.auth_plain)
            print(f"✓ Puerto {puerto}: login en Gmail correcto")
            if len(sys.argv) > 1:
                paso = "enviar"
                msg = MIMEText("Correo de prueba de CaseritoAI. Si lo recibes, el envío funciona.", "plain", "utf-8")
                msg["Subject"], msg["From"], msg["To"] = "Prueba CaseritoAI", v.get("SMTP_FROM") or user, sys.argv[1]
                s.sendmail(user, sys.argv[1], msg.as_string())
                print(f"✓ Correo de prueba enviado a {sys.argv[1]} (revisa también Spam/Promociones)")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"✗ Puerto {puerto}: Gmail RECHAZÓ la contraseña ({e.smtp_code}). Genera una contraseña de "
              "aplicación nueva, ponla en el JSON y sincroniza la Lambda.")
        return True  # la red funciona; el problema es la clave
    except Exception as e:
        print(f"✗ Puerto {puerto}: falló en el paso '{paso}': {type(e).__name__}: {e}")
        return False


ok = probar(port)
if not ok:
    diagnostico_auth()
if not ok and port != 465:
    print("  → Probando el puerto 465 para saber si es tu red/antivirus el que corta el 587...")
    if probar(465):
        print("  [APRENDE] El 587 está bloqueado en ESTA red (antivirus con 'escudo de correo', router o ISP).\n"
              "  Eso NO dice nada de la Lambda: pruébalo en CloudShell, que usa la red de AWS.")
