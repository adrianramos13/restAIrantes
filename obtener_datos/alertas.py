"""Alerta por correo cuando fallan análisis: cuenta los sitios de Descubrir que han pasado a «error» en las últimas
24 h y, si son más de UMBRAL, manda un correo desde tu Gmail a UNA sola dirección. Lo ejecuta
.github/workflows/alertas.yml una vez al día.

Variables (secretos de GitHub): ALERTA_PARA (la única dirección que recibe la alerta), GMAIL_USUARIO y
GMAIL_CLAVE_APP (la cuenta que la envía y su contraseña de aplicación de Google).

Uso: python obtener_datos/alertas.py [--horas 24] [--umbral 3]
Solo lee la base de datos. Imprime nombres de sitios (son públicos), nunca correos ni claves: el registro de
GitHub Actions puede ser público."""
import argparse
import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from conexion_supabase import cliente
from datos import ErrorSupabase

UMBRAL = 3     # más de 3 errores nuevos = alerta
HORAS = 24
MAX_EN_LISTA = 20
SMTP_GMAIL = ("smtp.gmail.com", 465)
UN_CORREO = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")   # una sola dirección, sin listas


def errores_recientes(base, horas, ahora=None):
    """[{nombre, mensaje, actualizado_en}] de los sitios que han pasado a «error» en las últimas `horas`."""
    desde = (ahora or datetime.now(timezone.utc)) - timedelta(hours=horas)
    return base._paginado("lugares", {"select": "nombre,mensaje,actualizado_en", "estado_analisis": "eq.error",
                                      "actualizado_en": f"gte.{desde.isoformat()}", "order": "actualizado_en.desc"},
                          1000)


def denuncias_sin_revisar(base):
    """Cuántas denuncias de usuarios esperan revisión (supabase/017; sin la tabla, 0)."""
    try:
        return len(base._rest("GET", "denuncias", params={"revisada": "eq.false", "select": "id", "limit": 1000}))
    except ErrorSupabase as e:
        if "PGRST205" in str(e) or "42P01" in str(e):
            return 0
        raise


def informe(errores, horas, umbral, denuncias=0):
    """(hay_alerta, texto) para el registro y el resumen del workflow. Solo cuenta las denuncias: quién y qué se
    ve en el panel (este texto sale en el registro de GitHub Actions)."""
    hay_errores = len(errores) > umbral
    cabecera = (f"⚠️ {len(errores)} análisis con error en las últimas {horas} h (el límite es {umbral})." if hay_errores
                else f"✅ {len(errores)} análisis con error en las últimas {horas} h (el límite es {umbral}).")
    lineas = [f"- {e.get('nombre') or '?'}: {(e.get('mensaje') or 'sin mensaje')[:150]}" for e in errores[:MAX_EN_LISTA]]
    if len(errores) > MAX_EN_LISTA:
        lineas.append(f"- … y {len(errores) - MAX_EN_LISTA} más")
    if hay_errores:
        lineas.append("\nMíralo en el panel (pestaña Análisis) y en origen/procesador.log de tu ordenador.")
    if denuncias:   # va primero: es lo que da el asunto del correo
        lineas = [cabecera, *lineas]
        cabecera = (f"⚠️ {denuncias} denuncias de usuarios sin revisar: míralas en el panel (pestaña Denuncias); "
                    "Apple pide actuar en menos de 24 h.")
    return hay_errores or denuncias > 0, "\n".join([cabecera, *lineas])


def config_correo(entorno=os.environ):
    """(para, usuario, clave) de las variables; para = exactamente una dirección. Si falta algo, SystemExit."""
    para = (entorno.get("ALERTA_PARA") or "").strip()
    usuario, clave = (entorno.get("GMAIL_USUARIO") or "").strip(), (entorno.get("GMAIL_CLAVE_APP") or "").strip()
    if not (para and usuario and clave):
        raise SystemExit("ERROR: faltan los secretos ALERTA_PARA, GMAIL_USUARIO o GMAIL_CLAVE_APP.")
    if not UN_CORREO.match(para):
        raise SystemExit("ERROR: ALERTA_PARA tiene que ser una sola dirección de correo.")
    return para, usuario, clave


def enviar_correo(texto, para, usuario, clave, smtp=smtplib.SMTP_SSL):
    """Manda la alerta solo a `para` (ni copia ni copia oculta)."""
    mensaje = EmailMessage()
    mensaje["Subject"] = "⚠️ Usmea: " + texto.splitlines()[0].removeprefix("⚠️ ")
    mensaje["From"] = f"Usmea <{usuario}>"
    mensaje["To"] = para
    mensaje.set_content(texto)
    with smtp(*SMTP_GMAIL, timeout=30) as servidor:
        servidor.login(usuario, clave)
        servidor.send_message(mensaje, from_addr=usuario, to_addrs=[para])


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--horas", type=int, default=HORAS)
    p.add_argument("--umbral", type=int, default=UMBRAL)
    args = p.parse_args()
    correo = config_correo()   # antes de nada: sin dónde avisar, la comprobación no sirve
    base = cliente()
    hay, texto = informe(errores_recientes(base, args.horas), args.horas, args.umbral, denuncias_sin_revisar(base))
    print(texto)
    resumen = os.environ.get("GITHUB_STEP_SUMMARY")   # sale en la página de la ejecución, en GitHub
    if resumen:
        with open(resumen, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    if hay:
        enviar_correo(texto, *correo)
        print("Alerta enviada por correo.")


if __name__ == "__main__":
    main()
