"""Avisos push programados de la app (GitHub Actions, cada hora; .github/workflows/notificaciones.yml):

  config     24 h después de crear la cuenta, si le falta el @usuario, «De dónde eres» o algún restaurante en la
             lista (una sola vez; de 10:00 a 21:00 de Madrid)
  semanal    los lunes desde las 12:00 de Madrid, a todos: que planifiquen sus comidas (uno por semana)
  inactivo   2 semanas sin abrir la app (uno por cada racha; de 10:00 a 21:00)

La solicitud de amistad no va aquí: la manda la API al momento (api/social.py). Solo llega a quien abrió la app
y dio permiso (tabla dispositivos, supabase/018_notificaciones.sql). Imprime números, nunca correos (el registro
de GitHub Actions puede ser público).

  python obtener_datos/notificaciones.py              # manda lo que toque ahora
  python obtener_datos/notificaciones.py --simular    # solo cuenta, no manda nada
"""
import argparse
import os
from datetime import datetime, timezone

from conexion_supabase import cliente   # pone algoritmo/ en sys.path

import avisos  # noqa: E402
from cuentas import Cuentas  # noqa: E402


def planificar(bd, usuarios_auth, ahora):
    """[(tipo, {usuario: clave}, {usuario: (título, cuerpo, ruta)}, {(usuario, clave)} a apuntar sin mandar)]."""
    moviles = bd.dispositivos()
    con_movil = {d["usuario"] for d in moviles}
    planes = []
    if avisos.en_horario(ahora):
        hechos = {u for u, _ in bd.avisos_enviados("config")}
        candidatos = (avisos.cuentas_de_24h(usuarios_auth, ahora) & con_movil) - hechos
        perfiles = bd.perfiles_de(candidatos)
        mandar, completos = {}, set()
        for u in sorted(candidatos):
            faltan = avisos.faltan_config(perfiles.get(u), bd.tiene_restaurantes(u))
            if faltan:
                mandar[u] = avisos.aviso_config(faltan)
            else:   # a las 24 h ya lo tenía todo: no se le vuelve a mirar
                completos.add((u, "unica"))
        planes.append(("config", {u: "unica" for u in mandar}, mandar, completos))

        hechos = bd.avisos_enviados("inactivo")
        claves = {u: c for u, c in avisos.inactivos(moviles, ahora).items() if (u, c) not in hechos}
        planes.append(("inactivo", claves, {u: avisos.AVISO_INACTIVO for u in claves}, set()))
    if avisos.toca_semanal(ahora):
        semana = avisos.clave_semana(ahora)
        hechos = {u for u, c in bd.avisos_enviados("semanal") if c == semana}
        claves = {u: semana for u in con_movil - hechos}
        planes.append(("semanal", claves, {u: avisos.AVISO_SEMANAL for u in claves}, set()))
    return planes


def ejecutar(bd, usuarios_auth, ahora, simular=False, **envio):
    """Manda lo que toque y apunta lo que ha llegado (lo que no, se reintenta la hora siguiente). Devuelve
    {tipo: (a cuántos tocaba, a cuántos ha llegado)}. `envio`: argumentos para avisos.enviar (p. ej. sesion)."""
    resumen = {}
    for tipo, claves, mandar, apuntar in planificar(bd, usuarios_auth, ahora):
        llegados = set() if simular else avisos.enviar(bd, mandar, **envio)
        if not simular:
            bd.marcar_avisos(tipo, {(u, claves[u]) for u in llegados} | apuntar)
        resumen[tipo] = (len(mandar), len(llegados))
    return resumen


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--simular", action="store_true", help="solo cuenta a quién le tocaría, no manda nada")
    args = p.parse_args()
    bd = cliente()
    usuarios = Cuentas(bd.url, bd._cabeceras["apikey"]).usuarios()
    resumen = ejecutar(bd, usuarios, datetime.now(timezone.utc), args.simular)
    lineas = [f"{tipo}: tocaba a {n}, ha llegado a {ok}" for tipo, (n, ok) in resumen.items()] or ["nada que mandar ahora"]
    texto = ("(simulación) " if args.simular else "") + " · ".join(lineas)
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texto + "\n")


if __name__ == "__main__":
    main()
