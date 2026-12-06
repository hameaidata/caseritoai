# [APRENDE] Lambda no "escucha" un puerto como un servidor web: AWS le pasa
# cada request como un diccionario (evento) y espera otro diccionario de
# respuesta. FastAPI, en cambio, habla ASGI (el estándar de apps web async de
# Python). Mangum es el traductor entre ambos mundos: la misma app FastAPI
# corre igual en tu PC (uvicorn) y en Lambda, sin cambiar código.
"""
Punto de entrada para AWS Lambda.

Mangum traduce el evento de invocación de Lambda (vía Function URL) al
formato ASGI que espera FastAPI, y traduce la respuesta ASGI de vuelta al
formato que Lambda necesita devolver. La app de FastAPI (app.main.app) no
cambia en nada — es exactamente la misma que corre en docker-compose local
o en un servidor EC2 siempre encendido.

lifespan="off": el ciclo de vida normal de FastAPI (esperar la DB, seed de
configuración, arrancar el scheduler interno) NO corre en cada invocación de
Lambda. En este modelo de despliegue, ENABLE_INTERNAL_SCHEDULER siempre debe
estar en false (ver app/core/config.py) — el job de vencimientos lo dispara
el cron externo de GitHub Actions contra /api/v1/cron/revisar-suscripciones,
nunca un scheduler interno. El seed de ConfiguracionSistema y las migraciones
se ejecutan una sola vez en el pipeline de CI/CD, no en cada arranque de
contenedor — así un cold start de Lambda no paga el costo de esas tareas.
"""
from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="off")
