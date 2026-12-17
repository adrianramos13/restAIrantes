"""
Amigos: el bloque "Amigos" del Perfil (solicitudes, tus amigos con su mini perfil y el buscador) y los
datos de "Tus amigos han ido a" de Inicio. Los correos de
los demás nunca se enseñan: solo nombre, @usuario y la foto de Google si la tienen.
"""

import html
import re
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import streamlit as st

import datos as bd
from logica import (COL_ANADIDO, cocina_favorita, compatibilidad, en_comun, hace_cuanto, mejores_visitas, semana_cerrada,
                    sugerir_personas)
from servicios import haversine_km

_COMPONENTES = Path(__file__).resolve().parent / "componentes"
_BUSCADOR = {n: (_COMPONENTES / f"buscador_amigos.{n}").read_text(encoding="utf-8") for n in ("html", "css", "js")}
_LISTA = {n: (_COMPONENTES / f"lista_amigos.{n}").read_text(encoding="utf-8") for n in ("html", "css", "js")}

# Colores de los avatares sin foto (siempre el mismo para cada persona); todos con texto blanco legible.
PALETA = ["#C2410C", "#0F766E", "#7C3AED", "#BE185D", "#1D4ED8", "#15803D", "#B45309", "#475569"]
EN_MINI_PERFIL = 10              # tarjetas de cada carrusel del mini perfil de un amigo


def texto_seguro(texto):
    """Nombre de otra persona dentro de st.markdown: sin que pueda meter enlaces, imágenes ni formato."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~<>])", r"\\\1", str(texto or ""))


def quien(relacion):
    nombre = texto_seguro(relacion.get("nombre") or relacion.get("alias") or "Alguien")
    return f"**{nombre}** · @{relacion['alias']}" if relacion.get("alias") else f"**{nombre}**"


def etiqueta_amigo(relacion):
    """Texto plano (para un desplegable): "Nombre · @usuario"."""
    nombre = relacion.get("nombre") or relacion.get("alias") or "Alguien"
    return f"{nombre} · @{relacion['alias']}" if relacion.get("alias") else nombre


def _nombre(p):
    return p.get("nombre") or p.get("alias") or "Alguien"


def _color(p):
    return PALETA[zlib.crc32(str(p.get("alias") or p.get("usuario") or "").encode()) % len(PALETA)]


def datos_avatar(p):
    """Lo que necesita un avatar en el navegador: inicial, color y foto (si es válida)."""
    return {"inicial": _nombre(p)[:1].upper(), "color": _color(p), "foto": bd.foto_valida(p.get("foto"))}


def avatar_html(p, tam=48):
    """Círculo con la foto de Google de la persona o, si no tiene, su inicial sobre su color."""
    foto = bd.foto_valida(p.get("foto"))
    dentro = html.escape(_nombre(p)[:1].upper())
    if foto:
        dentro += f'<img src="{html.escape(foto)}" alt="" referrerpolicy="no-referrer">'
    return (f'<span class="avatar-amigo" aria-hidden="true" style="width:{tam}px;height:{tam}px;'
            f'font-size:{round(tam * 0.42)}px;background:{_color(p)}">{dentro}</span>')


# ---------------------------------------------------------------- datos (con caché)

@st.cache_data(ttl=60, show_spinner=False)
def cargar_relaciones(_bd, usuario):
    return _bd.relaciones_de(usuario)


DIAS_VISITAS_AMIGOS = 14   # Inicio enseña lo que han hecho tus amigos en las dos últimas semanas


@st.cache_data(ttl=60, show_spinner=False)
def cargar_visitas_amigos(_bd, usuario, limite=50):
    """Visitas de los amigos de las dos últimas semanas (DataFrame como el maestro, ver
    datos.visitas_a_dataframe), o None si todavía no tiene amigos."""
    amigos = [r for r in cargar_relaciones(_bd, usuario) if r["estado"] == "aceptada"]
    if not amigos:
        return None
    nombres = {a["usuario"]: a["nombre"] or a["alias"] or "Un amigo" for a in amigos}
    desde = datetime.now(timezone.utc) - timedelta(days=DIAS_VISITAS_AMIGOS)
    return bd.visitas_a_dataframe(_bd.visitas_de(list(nombres), limite, desde=desde), nombres)


EN_DESTACADOS = 5   # Descubrir: lo mejor valorado por todos la semana pasada


def cargar_destacados(_bd):
    """(DataFrame de las mejores visitas de todos los usuarios de la última semana cerrada, True) o, si no hay
    ninguna, (las de los últimos restaurantes a los que se había ido, False). Cambia los lunes a las 3:00 (Madrid)."""
    try:
        from zoneinfo import ZoneInfo
        zona = ZoneInfo("Europe/Madrid")
    except Exception:   # sistema sin base de zonas horarias
        zona = timezone.utc
    return _destacados(_bd, *semana_cerrada(datetime.now(zona)))


@st.cache_data(ttl=3600, show_spinner=False)
def _destacados(_bd, desde, hasta):
    semana = _bd.visitas_valoradas(hasta, desde=desde)
    filas = semana or _bd.visitas_valoradas(hasta, limite=50)
    usuarios = {v["usuario"] for v in filas}
    perfiles = _bd.perfiles_de(usuarios)
    nombres = {u: (perfiles.get(u) or {}).get("nombre") or (perfiles.get(u) or {}).get("alias") or "Alguien"
               for u in usuarios}
    df = bd.visitas_a_dataframe(filas, nombres)
    # empates sorteados con la semana como semilla: toda la semana salen los mismos
    return mejores_visitas(df, EN_DESTACADOS, rng=int(hasta.timestamp()), solo_ultimos=not semana), bool(semana)


@st.cache_data(ttl=60, show_spinner=False)
def cargar_bloqueados(_bd, usuario):
    """Correos con los que no se ve (bloqueó o le bloquearon): fuera de reseñas, personas y sugerencias."""
    return _bd.bloqueados_de(usuario)


@st.cache_data(ttl=60, show_spinner=False)
def cargar_directorio(_bd, usuario):
    fuera = cargar_bloqueados(_bd, usuario)
    return [p for p in _bd.directorio(excepto=usuario) if p["usuario"] not in fuera]


@st.cache_data(ttl=300, show_spinner=False)
def cargar_mis_visitas(_bd, usuario):
    """Tus valoraciones de "He ido" (DataFrame como el maestro, ver datos.visitas_a_dataframe)."""
    return bd.visitas_a_dataframe(_bd.visitas_de([usuario], limite=1000), {usuario: "Tú"})


@st.cache_data(ttl=300, show_spinner=False)
def cargar_lista_de(_bd, usuario):
    """La lista de restaurantes de otra persona (solo se usa para comparar: en común, cocina favorita...)."""
    return _bd.restaurantes_de(usuario)[0].drop(columns=[COL_ANADIDO], errors="ignore")   # su ficha no diría «en tu lista»


@st.cache_data(ttl=300, show_spinner=False)
def cargar_valoraciones_de(_bd, usuario, nombre):
    return bd.visitas_a_dataframe(_bd.visitas_de([usuario], limite=1000), {usuario: nombre})


RADIO_PERSONAS_KM = 3   # "gente de tu zona": su "De dónde eres" está a menos de 3 km del tuyo
EN_CENAR_CON = 6


def _motivo(sugerida, nombres):
    """Por qué se sugiere a alguien: "Amigo de Bea", "Amigo de Bea y Luis", "Amigo de Bea y 2 más" o
    "Vive cerca de ti" (sin decir dónde: la zona de otros no se enseña)."""
    comunes = [nombres.get(u, "un amigo") for u in sugerida["comunes"]]
    if not comunes:
        return "Vive cerca de ti"
    texto = "Amigo de " + (comunes[0] if len(comunes) == 1 else f"{comunes[0]} y "
                           + (comunes[1] if len(comunes) == 2 else f"{len(comunes) - 1} más"))
    return texto + (" · Vive cerca" if sugerida["cerca"] else "")


@st.cache_data(ttl=300, show_spinner=False)
def cargar_sugerencias(_bd, usuario, zona):
    """"Te recomendamos ir a cenar con" (logica.sugerir_personas): [{perfil..., motivo}]. `zona`: (lat, lon) de tu
    "De dónde eres" o None. Sin 013_zona_perfil.sql (o sin zona) solo salen amigos de amigos."""
    relaciones = cargar_relaciones(_bd, usuario)
    amigos = {r["usuario"] for r in relaciones if r["estado"] == "aceptada"}
    cercanos = []
    if zona:
        try:
            gente = _bd.gente_cerca(*zona, RADIO_PERSONAS_KM, excepto=usuario)
        except bd.ErrorSupabase:
            gente = []
        distancia = {p["usuario"]: haversine_km(*zona, p["zona_lat"], p["zona_lon"]) for p in gente}
        cercanos = sorted((u for u, d in distancia.items() if d <= RADIO_PERSONAS_KM), key=distancia.get)
    sugeridas = sugerir_personas(usuario, amigos, {r["usuario"] for r in relaciones} | cargar_bloqueados(_bd, usuario),
                                 _bd.amistades_aceptadas_de(amigos), cercanos, EN_CENAR_CON)
    perfiles = _bd.perfiles_de({s["usuario"] for s in sugeridas})
    nombres = {r["usuario"]: _nombre(r) for r in relaciones}
    return [{**perfiles.get(s["usuario"], {}), "usuario": s["usuario"], "motivo": _motivo(s, nombres)}
            for s in sugeridas]


@st.cache_data(ttl=60, show_spinner=False)
def cargar_resenas(_bd, restaurante_id):
    """Reseñas de los usuarios de la app sobre un restaurante: [{nombre, alias, nota, comentario, fecha, visita,
    usuario}]. `usuario` (correo) es solo para quitar a los bloqueados (resenas_para): nunca se enseña."""
    filas = _bd.resenas_de(restaurante_id)
    perfiles = _bd.perfiles_de({f["usuario"] for f in filas}) if filas else {}
    return [{"nombre": _nombre(perfiles.get(f["usuario"]) or {}), "alias": (perfiles.get(f["usuario"]) or {}).get("alias"),
             "nota": f.get("nota"), "comentario": f.get("comentario"), "fecha": f["creado_en"],
             "visita": f.get("id"), "usuario": f["usuario"]} for f in filas]


def resenas_para(_bd, restaurante_id, usuario):
    """Las reseñas que puede ver `usuario` (sin las de gente bloqueada en cualquiera de los dos sentidos)."""
    fuera = cargar_bloqueados(_bd, usuario)
    return [r for r in cargar_resenas(_bd, restaurante_id) if r["usuario"] not in fuera]


def limpiar_cache():
    for funcion in (cargar_relaciones, cargar_visitas_amigos, cargar_mis_visitas, cargar_valoraciones_de,
                    cargar_sugerencias, cargar_resenas, cargar_bloqueados):
        funcion.clear()


def _ids(df):
    return set(df["ID"]) if not df.empty else set()


def _notas(df):
    """{id del restaurante: nota} de las valoraciones con nota."""
    if df.empty:
        return {}
    return {int(f["ID"]): float(f["Nota visita"]) for _, f in df.iterrows() if pd.notna(f["Nota visita"])}


def _accion(funcion, *args, **kwargs):
    """Callback de los botones de amigos: hace el cambio y refresca la caché; si falla, lo apunta."""
    try:
        funcion(*args, **kwargs)
    except (bd.ErrorSupabase, ValueError):
        st.session_state["error_amigos"] = "No se ha podido hacer ahora mismo. Inténtalo en un momento."
    limpiar_cache()


def solicitudes_pendientes(cliente, usuario):
    """Nº de solicitudes de amistad que esperan respuesta (para el globito de la barra de abajo)."""
    try:
        return sum(1 for r in cargar_relaciones(cliente, usuario) if r["estado"] == "pendiente" and not r["enviada"])
    except bd.ErrorSupabase:
        return 0


def _enviar_solicitud(cliente, usuario, otro, nombre):
    _accion(cliente.solicitar_amistad, usuario, otro)
    if "error_amigos" not in st.session_state:
        st.toast(f"Solicitud enviada a {nombre}", icon=":material/person_add:")


def bloque_cenar_con(cliente, usuario, zona, abrir_ajustes):
    """Inicio: "Te recomendamos ir a cenar con", tarjetas con foto, nombre, por qué y "Añadir". Los botones llevan
    el correo en el servidor (args del callback); al navegador solo le llegan nombre, @usuario y foto."""
    try:
        sugeridas = cargar_sugerencias(cliente, usuario, zona)
    except bd.ErrorSupabase:
        return
    if not sugeridas:
        if zona is None:
            st.subheader("Te recomendamos ir a cenar con")
            st.caption("Dinos de dónde eres y te propondremos gente de tu zona.")
            st.button("Poner de dónde soy", on_click=abrir_ajustes, icon=":material/location_on:", key="poner_zona")
        return
    st.subheader("Te recomendamos ir a cenar con")
    if st.session_state.get("error_amigos"):
        st.error(st.session_state.pop("error_amigos"))
    with st.container(horizontal=True, key="cenar_con"):
        for i, p in enumerate(sugeridas):
            with st.container(border=True, width=150, horizontal_alignment="center", gap="small"):
                st.html(avatar_html(p, 56), width="content")
                st.markdown(f"**{texto_seguro(_nombre(p))}**" + (f"  \n@{p['alias']}" if p.get("alias") else ""),
                            text_alignment="center")
                st.caption(texto_seguro(p["motivo"]), text_alignment="center")
                st.button("Añadir", icon=":material/person_add:", width="stretch", key=f"cenar_con_{i}",
                          on_click=_enviar_solicitud, args=(cliente, usuario, p["usuario"], _nombre(p)))


# ---------------------------------------------------------------- el bloque del Perfil

def bloque_amigos(cliente, usuario, nombre, perfil, al_guardar_alias, mi_lista, mostrar_lista, ficha):
    """La página de tus amigos (al tocar "amigos" en la cabecera del Perfil): solicitudes y el listado; al
    tocar uno, su perfil a pantalla completa. `mi_lista`: tu lista (DataFrame), para comparar. `mostrar_lista`: la
    función de app.py que dibuja tarjetas de restaurantes y `ficha`, la que abre la ficha del que se toque en una
    de ellas (app.ficha_de_lista). Buscar gente está en Buscar -> Personas."""
    alias = (perfil or {}).get("alias")
    if not alias:
        st.subheader("Amigos")
        _elegir_alias(cliente, usuario, nombre, al_guardar_alias)
        return
    if st.session_state.get("error_amigos"):
        st.error(st.session_state.pop("error_amigos"))
    try:
        relaciones = cargar_relaciones(cliente, usuario)
    except bd.ErrorSupabase:
        st.error("No se pueden cargar tus amigos ahora mismo (¿falta ejecutar supabase/004_amigos.sql?).")
        return
    amigos = [r for r in relaciones if r["estado"] == "aceptada"]

    # el amigo tocado: su perfil ocupa la pantalla en lugar del listado (hasta «Volver»)
    abierto = st.session_state.get(AMIGO_ABIERTO)
    elegido = next((a for a in amigos if (a["alias"] or a["usuario"]) == abierto), None)
    if elegido is not None:
        try:
            _mini_perfil(cliente, usuario, elegido, mi_lista, cargar_lista_de(cliente, elegido["usuario"]),
                         cargar_mis_visitas(cliente, usuario), mostrar_lista, ficha)
        except bd.ErrorSupabase:
            st.caption("No se puede ver su perfil ahora mismo.")
        return
    st.session_state.pop(AMIGO_ABIERTO, None)   # ya no es tu amigo

    st.subheader("Amigos")
    _solicitudes(cliente, usuario, [r for r in relaciones if r["estado"] == "pendiente" and not r["enviada"]])
    _enviadas(cliente, usuario, [r for r in relaciones if r["estado"] == "pendiente" and r["enviada"]])
    _lista_de_amigos(amigos)


def _solicitudes(cliente, usuario, recibidas):
    """Solicitudes recibidas, destacadas arriba en una tarjeta de color con avatar y botones grandes."""
    for r in recibidas:
        clave = r["alias"] or r["usuario"]
        with st.container(border=True, key=f"solicitud_{re.sub(r'[^a-z0-9_]', '_', clave.lower())}"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.html(avatar_html(r, 48), width="content")
                st.markdown(f"{quien(r)}  \nquiere ser tu amigo")
            with st.container(horizontal=True):
                st.button("Aceptar", type="primary", icon=":material/check:", width="stretch", key=f"aceptar_{clave}",
                          on_click=_accion, args=(cliente.responder_solicitud, usuario, r["usuario"], True))
                st.button("Rechazar", icon=":material/close:", width="stretch", key=f"rechazar_{clave}",
                          on_click=_accion, args=(cliente.responder_solicitud, usuario, r["usuario"], False))


def _enviadas(cliente, usuario, enviadas):
    """Encima del listado, un botón que despliega las solicitudes que has enviado y aún no han aceptado."""
    if not enviadas:
        return
    with st.popover(f"Solicitudes enviadas ({len(enviadas)})", icon=":material/schedule_send:"):
        for r in enviadas:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(quien(r))
                st.button("Cancelar", type="tertiary", key=f"cancelar_{r['alias'] or r['usuario']}",
                          on_click=_accion, args=(cliente.quitar_amistad, usuario, r["usuario"]))


AMIGO_ABIERTO = "amigo_abierto"   # @usuario (o correo) del amigo cuyo perfil se está viendo


def _al_tocar_amigo():
    clave = st.session_state["lista_amigos"].abrir
    if clave:
        st.session_state[AMIGO_ABIERTO] = clave


def _lista_de_amigos(amigos):
    """Tus amigos como la lista de seguidores de Instagram: buscador arriba y una fila por amigo (foto, @usuario
    y nombre); toda la fila se toca para abrir su mini perfil. Al navegador no le llegan correos."""
    if not amigos:
        st.caption("Todavía no tienes amigos: búscalos en **Buscar → Personas** por su nombre o @usuario.")
        return
    personas = [{"clave": a["alias"] or a["usuario"], "alias": a.get("alias"), "nombre": _nombre(a), **datos_avatar(a)}
                for a in sorted(amigos, key=lambda a: (a.get("alias") or _nombre(a)).lower())]
    st.components.v2.component("lista_amigos", **_LISTA)(
        key="lista_amigos", data={"personas": personas}, on_abrir_change=_al_tocar_amigo)


def _mini_perfil(cliente, usuario, amigo, mi_lista, su_lista, mis_valoraciones, mostrar_lista, ficha):
    """Página (a pantalla completa, en lugar del listado) con lo que hace un amigo: compatibilidad, cifras, sus
    últimas valoraciones y lo que tenéis en común. Al tocar un restaurante se abre su ficha (`ficha`:
    app.ficha_de_lista); desde sus valoraciones lleva su nota y su comentario, desde "En común" no."""
    nombre = _nombre(amigo)
    valoraciones = cargar_valoraciones_de(cliente, amigo["usuario"], nombre)
    comunes = en_comun(mi_lista, su_lista)
    sus_notas = _notas(valoraciones)
    afinidad = compatibilidad(mi_lista, su_lista, _notas(mis_valoraciones), sus_notas)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.html(avatar_html(amigo, 72), width="content")
        st.html(f'<div class="perfil-nombre">{html.escape(nombre)}</div>'
                + (f'<div class="perfil-alias">@{html.escape(amigo["alias"])}</div>' if amigo.get("alias") else ""))
    if afinidad is not None:
        st.markdown(f"**🤝 {afinidad} % de gustos en común**")

    with st.container(horizontal=True):
        st.metric("Nota media", f"{sum(sus_notas.values()) / len(sus_notas):.1f} ★".replace(".", ",")
                  if sus_notas else "–")
        st.metric("Ha ido a", len(valoraciones))
    favorita = cocina_favorita(su_lista)
    if favorita:   # como texto: con st.metric, un nombre largo ("Tapas y raciones") sale enorme
        st.markdown(f"🍽️ Cocina favorita: **{texto_seguro(favorita)}**")

    ahora = datetime.now(timezone.utc)
    st.markdown("**Sus últimas valoraciones**")
    if valoraciones.empty:
        st.caption("Todavía no ha marcado ningún sitio con «He ido».")
    else:
        mostrar_lista(valoraciones.head(EN_MINI_PERFIL), key="lista_amigo_valoraciones",
                      carrusel=True, extra=lambda f: {
                          "cuando": hace_cuanto(f["Fecha visita"], ahora), "visitado": False,
                          "nota": None if pd.isna(f["Nota visita"]) else float(f["Nota visita"]),
                          "cita": None if pd.isna(f["Comentario visita"]) else f["Comentario visita"]})
        ficha(valoraciones.head(EN_MINI_PERFIL), lista="lista_amigo_valoraciones")

    idos_los_dos = _ids(mis_valoraciones) & _ids(valoraciones)
    st.markdown(f"**En común** · {len(comunes)} restaurante{'s' if len(comunes) != 1 else ''} en vuestras listas"
                + (f" · habéis ido los dos a {len(idos_los_dos)}" if idos_los_dos else ""))
    if comunes:
        en_comun_df = mi_lista[mi_lista["ID"].isin(comunes)].head(EN_MINI_PERFIL)
        mostrar_lista(en_comun_df, key="lista_amigo_comunes", carrusel=True)
        ficha(en_comun_df, lista="lista_amigo_comunes")

    if st.button("Quitar de amigos", icon=":material/person_remove:", width="stretch", key="quitar_amigo"):
        _accion(cliente.quitar_amistad, usuario, amigo["usuario"])
        st.session_state.pop(AMIGO_ABIERTO, None)
        st.rerun()   # vuelve al listado


def _elegir_alias(cliente, usuario, nombre, al_guardar_alias):
    st.caption("Elige un nombre de usuario para que tus amigos te encuentren. Tu correo no lo ve nadie.")
    nuevo = st.text_input("Nombre de usuario", placeholder="Ej. ana_g", max_chars=21, key="alias_nuevo")
    if st.button("Guardar nombre de usuario", width="stretch", key="guardar_alias"):
        try:
            cliente.guardar_alias(usuario, nombre, bd.validar_alias(nuevo))
        except ValueError as e:
            st.error(str(e))
            return
        except bd.ErrorSupabase:
            st.error("No se ha podido guardar ahora mismo (¿falta ejecutar supabase/004_amigos.sql?).")
            return
        al_guardar_alias()
        st.rerun()


def buscador_de_personas(cliente, usuario, nombre, perfil, al_guardar_alias):
    """Buscar -> Personas: buscar gente registrada por su nombre o @usuario y añadirla. Si aún no tienes @usuario,
    se pide aquí también (sin él no te pueden encontrar)."""
    if not (perfil or {}).get("alias"):
        _elegir_alias(cliente, usuario, nombre, al_guardar_alias)
        st.divider()
    if st.session_state.get("error_amigos"):
        st.error(st.session_state.pop("error_amigos"))
    try:
        relaciones = cargar_relaciones(cliente, usuario)
    except bd.ErrorSupabase:
        st.error("No se puede buscar ahora mismo (¿falta ejecutar supabase/004_amigos.sql?).")
        return
    _buscar_amigos(cliente, usuario, {r["usuario"]: r for r in relaciones})


def _buscar_amigos(cliente, usuario, conocidos):
    """Buscador propio: al escribir, salen las personas de la base de datos cuyo nombre o @usuario coincide (lo
    filtra el navegador, al momento). Al navegador solo le llegan nombre y @usuario; "Añadir" devuelve el
    @usuario y aquí se busca a quién corresponde."""
    try:
        directorio = cargar_directorio(cliente, usuario)
    except bd.ErrorSupabase:
        st.error("No se puede buscar ahora mismo. Inténtalo en un momento.")
        return
    if not directorio:
        st.caption("Todavía no hay nadie más con nombre de usuario para añadir.")
        return
    por_alias = {p["alias"]: p for p in directorio}
    personas = []
    for p in directorio:
        relacion = conocidos.get(p["usuario"])
        estado = "nuevo" if relacion is None else ("amigo" if relacion["estado"] == "aceptada" else "pendiente")
        personas.append({"alias": p["alias"], "nombre": _nombre(p), "inicial": _nombre(p)[:1].upper(),
                         "color": _color(p), "estado": estado})
    st.components.v2.component("buscador_amigos", **_BUSCADOR)(
        key="buscador_amigos", data={"personas": personas},
        on_anadir_change=lambda: solicitar_por_alias(cliente, usuario, st.session_state["buscador_amigos"].anadir,
                                                     por_alias))


def solicitar_por_alias(cliente, usuario, alias, por_alias):
    """"Añadir" del buscador: el navegador solo manda un @usuario; si no es de nadie del directorio, no se hace nada."""
    persona = por_alias.get(alias) if alias else None
    if persona is not None:
        _accion(cliente.solicitar_amistad, usuario, persona["usuario"])
