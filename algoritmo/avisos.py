"""Notificaciones push de la app móvil (Expo Push: gratis, llega a iPhone y Android como cualquier notificación).
Sin Streamlit. La API manda al momento la de solicitud de amistad y la de «fuisteis juntos» (esta, también Streamlit); obtener_datos/notificaciones.py (GitHub Actions,
cada hora) manda las programadas: perfil a medias a las 24 h, recordatorio de los lunes y 2 semanas sin entrar.
Los textos nunca llevan correos: de otras personas, solo nombre y @alias."""
import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

URL_EXPO = "https://exp.host/--/api/v2/push/send"
POR_PETICION = 100                       # lo máximo que admite Expo por petición
TOKEN_VALIDO = re.compile(r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{10,100}\]$")
MADRID = ZoneInfo("Europe/Madrid")
HORAS_CONFIG = 24
DIAS_INACTIVO = 14
DIA_SEMANAL, HORA_SEMANAL = 0, 12        # lunes a las 12:00 (Madrid)
HORARIO = (10, 21)                       # los avisos programados (menos el semanal) solo de 10:00 a 21:00
log = logging.getLogger(__name__)

FALTA = {"alias": "elijas tu @usuario", "zona": "le digas de dónde eres", "lista": "añadas restaurantes a tu lista"}


# ------------------------------------------------------------------ textos
def aviso_config(faltan):
    pasos = [FALTA[f] for f in faltan]
    frase = pasos[0] if len(pasos) == 1 else ", ".join(pasos[:-1]) + " y " + pasos[-1]
    return ("Te falta poco para empezar", f"Pimentón necesita que {frase}. ¡Es un momento!", "/ajustes")


def _quien(nombre, alias):
    return f"{nombre} (@{alias})" if nombre and alias else (f"@{alias}" if alias else (nombre or "Alguien"))


def aviso_amistad(nombre, alias):
    return ("Nueva solicitud de amistad", f"{_quien(nombre, alias)} quiere ser tu amigo en Usmea.", "/amigos")


def aviso_invitacion(nombre, alias, restaurante):
    return ("Fuisteis juntos a comer",
            f"{_quien(nombre, alias)} dice que fuisteis juntos a {restaurante or 'un restaurante'}. ¿Lo confirmas?",
            "/notificaciones")


AVISO_SEMANAL = ("Planifica tus comidas de esta semana",
                 "Hay mucha demanda: decide ya dónde vais a comer y reserva antes de que se llene. 😈", "/comer")
AVISO_INACTIVO = ("Pimentón te echa de menos",
                  "Llevas dos semanas sin pasarte. ¿Miramos dónde comer hoy?", "/comer")


# ------------------------------------------------------------------ reglas (puras)
def faltan_config(perfil, tiene_lista):
    """Qué le falta por configurar: alias, zona («De dónde eres») y al menos un restaurante en la lista."""
    perfil = perfil or {}
    faltan = [c for c in ("alias", "zona") if not perfil.get(c)]
    return faltan + ([] if tiene_lista else ["lista"])


def _fecha(valor):
    return datetime.fromisoformat(valor.replace("Z", "+00:00")) if isinstance(valor, str) else valor


def cuentas_de_24h(usuarios_auth, ahora):
    """Correos de las cuentas confirmadas creadas hace 24 h o más."""
    limite = ahora - timedelta(hours=HORAS_CONFIG)
    return {u["correo"] for u in usuarios_auth if u.get("creado") and _fecha(u["creado"]) <= limite}


def inactivos(dispositivos, ahora):
    """{usuario: clave} de quien no abre la app desde hace DIAS_INACTIVO días (en ninguno de sus móviles). La clave
    es el último día que entró: un aviso por cada racha sin entrar."""
    ultimo = {}
    for d in dispositivos:
        visto = _fecha(d["visto_en"])
        if d["usuario"] not in ultimo or visto > ultimo[d["usuario"]]:
            ultimo[d["usuario"]] = visto
    limite = ahora - timedelta(days=DIAS_INACTIVO)
    return {u: v.date().isoformat() for u, v in ultimo.items() if v <= limite}


def en_horario(ahora):
    return HORARIO[0] <= ahora.astimezone(MADRID).hour < HORARIO[1]


def clave_semana(ahora):
    año, semana, _ = ahora.astimezone(MADRID).isocalendar()
    return f"{año}-W{semana:02d}"


def toca_semanal(ahora):
    """Lunes desde las 12:00 de Madrid (el cron puede llegar tarde: lo que no salió a las 12 sale después)."""
    local = ahora.astimezone(MADRID)
    return local.weekday() == DIA_SEMANAL and HORA_SEMANAL <= local.hour < HORARIO[1]


# ------------------------------------------------------------------ envío
def enviar(bd, avisos, sesion=requests):
    """avisos = {usuario: (título, cuerpo, ruta)}. Los manda a todos los móviles de cada usuario y devuelve los
    usuarios a los que les ha llegado a al menos un móvil. Los tokens que Expo da por muertos se borran. No lanza
    excepciones de red: un fallo de Expo no debe tumbar la petición que lo dispara."""
    if not avisos:
        return set()
    mensajes = [(d["usuario"], {"to": d["token"], "title": avisos[d["usuario"]][0], "body": avisos[d["usuario"]][1],
                                "data": {"ruta": avisos[d["usuario"]][2]}, "sound": "default", "priority": "high",
                                "channelId": "avisos"})
                for d in bd.dispositivos(set(avisos)) if TOKEN_VALIDO.match(d["token"])]
    entregados = set()
    for i in range(0, len(mensajes), POR_PETICION):
        lote = mensajes[i:i + POR_PETICION]
        try:
            r = sesion.post(URL_EXPO, json=[m for _, m in lote], timeout=15,
                            headers={"Accept": "application/json", "Content-Type": "application/json"})
            r.raise_for_status()
            tickets = r.json().get("data", [])
        except (requests.RequestException, ValueError) as e:
            log.warning("Expo Push no responde: %s", type(e).__name__)
            continue
        for (usuario, m), ticket in zip(lote, tickets):
            if ticket.get("status") == "ok":
                entregados.add(usuario)
            elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                try:
                    bd.borrar_dispositivo(m["to"])
                except Exception as e:   # noqa: BLE001 — limpiar es opcional, el aviso ya se dio por perdido
                    log.warning("no se pudo borrar un token caducado: %s", type(e).__name__)
            else:
                log.warning("Expo rechazó un aviso: %s",
                            (ticket.get("details") or {}).get("error") or ticket.get("message"))
    return entregados


def avisar_comensales(bd, de, para, restaurante_id):
    """«Nombre (@alias) dice que fuisteis juntos a X»: a cada correo de `para` (invitados en la visita de `de`).
    Nunca lanza: la visita y las invitaciones ya están guardadas, el aviso es un extra (API y Streamlit)."""
    if not para:
        return
    try:
        p = bd.perfil_de(de) or {}
        maestro, _ = bd.restaurantes_por_ids([restaurante_id])
        sitio = None if maestro.empty else maestro["Nombre"].iloc[0]
        aviso = aviso_invitacion(p.get("nombre"), p.get("alias"), sitio)
        enviar(bd, {correo: aviso for correo in para})
    except Exception as e:   # noqa: BLE001 — Expo caído, 018_notificaciones.sql sin ejecutar...
        log.warning("aviso de comensales sin mandar: %s", type(e).__name__)
