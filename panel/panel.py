"""Panel del creador: cómo va el análisis de restaurantes, quién usa la app y la salud de los datos.

Es una web de Streamlit aparte de la app (`streamlit run panel/panel.py`). Solo entran los correos de
`[panel] administradores` en los secrets, con el login de Google ([auth]); lee Supabase con la clave de servicio,
que no sale del servidor. Los números salen de panel/metricas.py; el HTML (tarjetas de cristal, gráficas SVG,
barra lateral), de panel/vistas.py con el estilo de panel/estilo.css. La sección va en la URL: ?s=analisis|uso|…"""
from pathlib import Path

import streamlit as st

import metricas as m
import vistas as v

st.set_page_config(page_title="Panel · Usmea", page_icon="📊", layout="wide")
st.html(f"<style>{(Path(__file__).parent / 'estilo.css').read_text(encoding='utf-8')}</style>")


def _secretos():
    try:
        return st.secrets.to_dict()
    except Exception:   # sin archivo de secrets, st.secrets lanza al leerlo
        return {}


def _entrar():
    """Corta la página si no eres administrador."""
    secretos = _secretos()
    admins = {c.strip().lower() for c in secretos.get("panel", {}).get("administradores", [])}
    if "auth" not in secretos or "supabase" not in secretos or not admins:
        st.error("Falta configurar [auth], [supabase] y [panel] administradores en los secrets.")
        st.stop()
    if not st.user.is_logged_in:
        st.title("📊 Panel")
        st.button("Entrar con Google", on_click=st.login, args=("google",), type="primary")
        st.stop()
    if (st.user.get("email") or "").lower() not in admins:
        st.error("Esta cuenta no tiene acceso al panel.")
        st.button("Salir", on_click=st.logout)
        st.stop()


@st.cache_resource
def _base():
    s = _secretos()["supabase"]
    return m.bd.Supabase(s["url"], s["clave_servicio"])


@st.cache_data(ttl=600, show_spinner="Leyendo Supabase…")
def _datos():
    return m.recoger(_base())


@st.cache_data(ttl=600)
def _top_guardados(conteo):
    return m.nombres_top(_base(), dict(conteo))


def _horas(h):
    if h is None:
        return "—"
    return f"{round(h * 60)} min" if h < 1 else (f"{h:.1f} h" if h < 48 else f"{h / 24:.1f} días")


def _columna(r, tabla, columna):
    df = r.get(tabla)
    return [] if m._vacio(df) else df[columna]


def _semanas(serie):
    return [f"{d.day} {v.MESES[d.month - 1]}" for d in serie.index]


def _pct(parte, total):
    return f"{parte / total:.0%}" if total else None


# ------------------------------------------------------------------ secciones (devuelven HTML)
def analisis(r):
    lugares = {e: r.get(f"lugares_{e}") or 0 for e in m.ESTADOS_LUGAR}
    abiertos = sum(n for e, n in lugares.items() if e != "cerrado")
    res, tabla = m.resumen_solicitudes(r.get("solicitudes"))
    dia = m.por_dia(_columna(r, "analizados_30d", "actualizado_en"))
    pedidos = m.por_semana(_columna(r, "solicitudes", "creado_en"))
    estados = [("Analizados", lugares["analizado"], v.GRANATE), ("Sin analizar", lugares["sin_analizar"], v.ROSA),
               ("En cola", lugares["pendiente"] + lugares["procesando"], v.NARANJA),
               ("Con error", lugares["error"], "#7C5CE0"), ("Cerrados", lugares["cerrado"], "#B9A59A")]
    return "".join([
        v.rejilla("r4",
                  v.kpi("check", v.num(lugares["analizado"]), "Analizados", f"de {v.num(abiertos)} sitios abiertos",
                        _pct(lugares["analizado"], abiertos), serie=dia.values, destacada=True),
                  v.kpi("pin", v.num(lugares["sin_analizar"]), "Sin analizar", "Esperan a que alguien los pida o al lote"),
                  v.kpi("cola", f"{v.num(lugares['pendiente'])} / {v.num(lugares['procesando'])}", "En cola / analizándose",
                        "Si «analizándose» no baja, el procesador se cortó (se rescata al arrancar)"),
                  v.kpi("cerrado", v.num(lugares["cerrado"]), "Cerrados", "Según Google Maps u Overture; no se enseñan")),
        v.rejilla("r21",
                  v.tarjeta("Sitios analizados por día", f"Últimos {m.DIAS_RECIENTES} días · {v.num(int(dia.sum()))} en total",
                            v.columnas([f"{d.day}/{d.month}" for d in dia.index], [("analizados", list(dia.values), "rayas")],
                                       cada=5)),
                  v.tarjeta("Estado de los sitios", f"{v.num(sum(n for _, n, _ in estados))} en el mapa de Descubrir",
                            v.donut(estados, _pct(lugares["analizado"], abiertos) or "0%", "abiertos analizados"))),
        v.rejilla("r4",
                  v.kpi("envio", v.num(res["sitios"]), "Sitios pedidos",
                        f"{v.num(res['solicitudes'])} solicitudes de {v.num(res['personas'])} personas",
                        *v.cambio(pedidos.values), serie=pedidos.values),
                  v.kpi("reloj", v.num(res["esperando"]), "Esperando",
                        f"El que más lleva: {_horas(res['espera_max_actual_h'])}"),
                  v.kpi("rayo", _horas(res["espera_mediana_h"]), "Espera mediana", "Desde que se pide hasta que está analizado"),
                  v.kpi("alerta", v.num(res["fallidos"]), "Fallidos", "El procesador no pudo con ellos",
                        "revisar" if res["fallidos"] else None, "rojo")),
        v.rejilla("r11",
                  v.tarjeta("Sitios pedidos por semana", f"Últimas {m.SEMANAS} semanas",
                            v.columnas(_semanas(pedidos), [("pedidos", list(pedidos.values), "oscura")], cada=2)),
                  v.tarjeta("Solicitudes", "La más reciente primero",
                            v.tabla(tabla.to_dict("records"), ["Sitio", "Estado", "Pedido", "Veces"], estado="Estado"))),
    ])


def uso(r):
    u = m.usuarios(r)
    match = m.resumen_match(r.get("deslizados"))
    visitas, amistades = r.get("visitas"), r.get("amistades")
    altas = m.por_semana(_columna(r, "auth", "creado"))
    por_visitas = m.por_semana(_columna(r, "visitas", "creado_en"))
    swipes = m.por_semana(_columna(r, "deslizados", "creado_en"))
    n_visitas = 0 if m._vacio(visitas) else len(visitas)
    con_resena = 0 if m._vacio(visitas) else int((visitas["nota"].notna() | visitas["comentario"].notna()).sum())
    aceptadas = 0 if m._vacio(amistades) else int((amistades["estado"] == "aceptada").sum())
    pendientes = 0 if m._vacio(amistades) else len(amistades) - aceptadas
    me_gusta = "—" if match["me_gusta_pct"] is None else f"{match['me_gusta_pct']} %"
    top = _top_guardados(tuple(sorted(m.guardados(r.get("en_listas")).items())))
    return "".join([
        v.rejilla("r4",
                  v.kpi("usuarios", v.num(u["total"]), "Usuarios",
                        f"{v.num(u['cuentas_email'])} con email ({v.num(u['sin_confirmar'])} sin confirmar); el resto, Google",
                        *v.cambio(altas.values), serie=altas.values, destacada=True, enlace="?s=uso&d=usuarios"),
                  v.kpi("rayo", v.num(u["activos_7d"]), "Activos 7 días",
                        "Abren la app, guardan, deslizan o piden algo", _pct(u["activos_7d"], u["total"]),
                        enlace="?s=uso&d=actividad&p=7"),
                  v.kpi("reloj", v.num(u["activos_30d"]), "Activos 30 días", "Lo mismo, en el último mes",
                        _pct(u["activos_30d"], u["total"]), enlace="?s=uso&d=actividad&p=30"),
                  v.kpi("pin", v.num(u["con_lista"]), "Con lista de Google Maps", "Lista ya procesada",
                        _pct(u["con_lista"], u["total"]), enlace="?s=uso&d=listas")),
        v.rejilla("r4",
                  v.kpi("check", v.num(n_visitas), "Visitas («He ido»)", "Todas las de todos los usuarios",
                        *v.cambio(por_visitas.values), serie=por_visitas.values, enlace="?s=uso&d=visitas"),
                  v.kpi("estrella", v.num(con_resena), "Con reseña", "Con estrellas o comentario", _pct(con_resena, n_visitas),
                        enlace="?s=uso&d=resenas"),
                  v.kpi("amigos", v.num(aceptadas), "Amistades", f"Más {v.num(pendientes)} pendientes",
                        enlace="?s=uso&d=amistades"),
                  v.kpi("corazon", v.num(match["swipes"]), "Food match",
                        f"{v.num(match['personas'])} personas · «me gusta» {me_gusta}", serie=swipes.values,
                        enlace="?s=uso&d=match")),
        v.rejilla("r21",
                  v.tarjeta("Altas y visitas por semana",
                            "Las altas solo cuentan cuentas con email: las de Google no guardan fecha",
                            v.columnas(_semanas(altas), [("altas", list(altas.values), "oscura"),
                                                         ("visitas", list(por_visitas.values), "rayas")], cada=2)),
                  v.tarjeta("Los más guardados", "En cuántas listas está cada restaurante", v.barras_h(top))),
        v.rejilla("",
                  v.tarjeta("Food match", "Swipes por semana",
                            v.columnas(_semanas(swipes), [("swipes", list(swipes.values), "rayas")], alto=200))),
    ])


def salud(r):
    rest = m.resumen_restaurantes(r.get("restaurantes"))
    tramos = m.tramos_resenas(r.get("restaurantes"))
    tamano = r.get("tamano") or {}
    mb = 1024 ** 2
    en_bd, fotos = tamano.get("base de datos", 0), tamano.get("fotos", 0)
    if tamano:
        espacio = (v.donut([("Usado", round(en_bd / mb), v.GRANATE),
                            ("Libre", round(max(0, m.LIMITE_BD_GRATIS - en_bd) / mb), v.ROSA)],
                           f"{en_bd / m.LIMITE_BD_GRATIS:.0%}", f"de {m.LIMITE_BD_GRATIS // mb} MB gratis")
                   + f'<div class="aviso">Fotos que quedan en Supabase Storage: <b>{fotos / mb:.0f} MB</b> '
                     f'(las nuevas van a Cloudflare R2)</div>')
    else:
        espacio = '<div class="aviso">Sin datos de tamaño.</div>'
    return "".join([
        v.rejilla("r4",
                  v.kpi("bd", v.num(rest["total"]), "Restaurantes", "Analizados en el catálogo", destacada=True),
                  v.kpi("check", v.num(rest["completos"]), f"Con {m.RESENAS_COMPLETO} reseñas", "Análisis completo",
                        _pct(rest["completos"], rest["total"]), "verde"),
                  v.kpi("alerta", v.num(rest["pocas_resenas"]), f"Con menos de {m.RESENAS_POCAS} reseñas",
                        "Poco fiables: candidatos a completar", _pct(rest["pocas_resenas"], rest["total"]), "rojo"),
                  v.kpi("estrella", rest["resenas_media"], "Reseñas leídas de media", f"El máximo son {m.RESENAS_COMPLETO}")),
        v.rejilla("r21",
                  v.tarjeta("Restaurantes según reseñas leídas", "Cuantas más, más fiable el análisis",
                            v.columnas(list(tramos.index), [("restaurantes", [int(x) for x in tramos.values], "rayas")])),
                  v.tarjeta("Espacio", "Base de datos de Supabase", espacio)),
        v.rejilla("r4",
                  v.kpi("foto", v.num(rest["sin_foto"]), "Sin foto principal"),
                  v.kpi("lupa", v.num(rest["galeria_pendiente"]), "Galería sin mirar"),
                  v.kpi("foto", v.num(rest["galeria_incompleta"]), f"Galería con menos de {m.FOTOS_EXTRA_COMPLETAS} fotos"),
                  v.kpi("pin", v.num(r.get("sin_ficha")), "Sitios sin ficha rápida",
                        f"Y {v.num(r.get('sin_verificar'))} sin comprobar nunca si siguen abiertos")),
    ])


# Detalle de las tarjetas de «Usuarios y uso» (?s=uso&d=…): cada uno con información distinta.
DETALLES = {
    "usuarios": ("Usuarios", "Quién usa Usmea y cómo la usa"),
    "actividad": ("Actividad", "Qué pasa en la app día a día"),
    "listas": ("Listas de Google Maps", "En qué estado están y cuántos restaurantes traen"),
    "visitas": ("Visitas", "Adónde va la gente y cuándo"),
    "resenas": ("Reseñas", "Qué nota ponen y qué escriben"),
    "amistades": ("Amistades", "Cómo se conecta la gente en Usmea"),
    "match": ("Food match", "Qué gusta y qué no al deslizar"),
}
ORDEN = {"Actividad": ("Última actividad", False), "Alta": ("Alta", False), "Restaurantes": ("Restaurantes", False),
         "Visitas": ("Visitas", False), "Amigos": ("Amigos", False), "Nombre": ("Usuario", True)}


def detalle_usuarios(r):
    """Cifras que la página principal no da, buscador, orden y la tabla de personas (sin correos)."""
    df = m.fichas_usuarios(r)
    n = len(df)
    con_alias = int(df["Usuario"].str.startswith("@").sum())
    con_movil = int((df["Móvil"] != "—").sum())
    con_zona = int((df["Zona"] == "sí").sum())
    sin_confirmar = int((df["Cuenta"] == "Email sin confirmar").sum())
    st.html(v.rejilla("r4",
                      v.kpi("amigos", v.num(con_alias), "Con @usuario", "Pueden recibir solicitudes de amistad",
                            _pct(con_alias, n), destacada=True),
                      v.kpi("rayo", v.num(con_movil), "Con notificaciones", "Abrieron la app y dieron permiso",
                            _pct(con_movil, n)),
                      v.kpi("pin", v.num(con_zona), "Con «De dónde eres»", "Les podemos proponer gente cerca",
                            _pct(con_zona, n)),
                      v.kpi("alerta", v.num(sin_confirmar), "Sin confirmar el correo", "Se registraron y no han entrado",
                            "revisar" if sin_confirmar else None, "rojo")))
    buscar, orden = st.columns([2, 3], vertical_alignment="bottom")
    texto = buscar.text_input("Buscar", placeholder="Buscar por nombre o @usuario", key="buscar",
                              label_visibility="collapsed").strip().lower()
    clave = orden.segmented_control("Ordenar por", list(ORDEN), default="Actividad", key="orden",
                                    label_visibility="collapsed") or "Actividad"
    if texto:
        df = df[df["Usuario"].str.lower().str.contains(texto, regex=False)
                | df["Nombre"].str.lower().str.contains(texto, regex=False)]
    columna, asc = ORDEN[clave]
    df = df.sort_values(columna, ascending=asc, na_position="last")
    ahora = m.pd.Timestamp.now(tz="Europe/Madrid").tz_localize(None)
    st.html(v.tabla_personas(df, ahora))


def detalle_actividad(r, dias):
    a = m.actividad(r, dias)
    dia = a["por_dia"]
    hoy = int(dia.iloc[-1]) if len(dia) else 0
    enlaces = "".join(f'<a class="periodo{" activo" if d == dias else ""}" href="?s=uso&d=actividad&p={d}" '
                      f'target="_self">{d} días</a>' for d in (7, 30))
    return "".join([
        v.rejilla("r4",
                  v.kpi("rayo", v.num(hoy), "Activos hoy", "Personas distintas desde las 00:00 (UTC)", destacada=True),
                  v.kpi("grafica", f"{dia.mean():.1f}".replace(".", ","), "Media de activos al día", f"En los últimos {dias} días"),
                  v.kpi("check", v.num(a["eventos"]), "Acciones", f"Todo lo que se ha hecho en {dias} días"),
                  v.kpi("usuarios", f"{a['eventos'] / a['personas']:.1f}".replace(".", ",") if a["personas"] else "—",
                        "Acciones por persona activa", f"{v.num(a['personas'])} personas activas")),
        v.rejilla("r21",
                  v.tarjeta("Personas activas cada día", "Abren la app, guardan, visitan, deslizan o piden algo",
                            v.columnas([f"{d.day}/{d.month}" for d in dia.index], [("personas", list(dia.values), "rayas")],
                                       cada=1 if dias <= 7 else 5), f'<div class="periodos">{enlaces}</div>'),
                  v.tarjeta("Qué hacen", f"Últimos {dias} días", v.barras_h(a["acciones"]))),
        v.rejilla("", v.tarjeta("Los más activos", f"Acciones en los últimos {dias} días", v.barras_h(a["top"]))),
    ])


def detalle_listas(r):
    li = m.listas_resumen(r)
    estados = dict(li["estados"])
    colores = {"Procesada": v.VERDE, "En cola": v.NARANJA, "Analizándose": "#D6A33B", "Error": v.ROJO, "Sin lista": "#B9A59A"}
    personas = sum(estados.values())
    return "".join([
        v.rejilla("r4",
                  v.kpi("estrella", f"{li['media']:g}".replace(".", ","), "Restaurantes por lista", "De media, en las procesadas",
                        destacada=True),
                  v.kpi("check", v.num(li["mayor"]), "La lista más grande", "Restaurantes"),
                  v.kpi("reloj", v.num(estados["En cola"] + estados["Analizándose"]), "Esperando al procesador",
                        "En cola o analizándose ahora"),
                  v.kpi("alerta", v.num(estados["Error"] + li["vacias"]), "Con problemas",
                        f"{v.num(estados['Error'])} con error y {v.num(li['vacias'])} procesadas sin restaurantes",
                        "revisar" if estados["Error"] + li["vacias"] else None, "rojo")),
        v.rejilla("r21",
                  v.tarjeta("Tamaño de las listas", "Restaurantes en cada lista procesada",
                            v.columnas(list(li["tramos"].index), [("listas", [int(x) for x in li["tramos"].values], "rayas")])),
                  v.tarjeta("Estado", f"{v.num(personas)} personas",
                            v.donut([(e, n, colores[e]) for e, n in li["estados"]], _pct(estados["Procesada"], personas) or "0%",
                                    "procesadas"))),
        v.rejilla("", v.tarjeta("Las listas más grandes", "Por número de restaurantes", v.barras_h(li["top"]))),
    ])


@st.cache_data(ttl=600)
def _nombres(ids):
    return m.nombres(_base(), ids)


def _nota(n):
    return "—" if n is None or n != n else f"★ {float(n):g}".replace(".", ",")


def _cuando(f):
    ahora = m.pd.Timestamp.now(tz="Europe/Madrid").tz_localize(None)
    return v.hace(f.tz_convert("Europe/Madrid").tz_localize(None), ahora) if f == f else "—"


def detalle_visitas(r):
    d = m.visitas_detalle(r)
    nom = _nombres(tuple(sorted({i for i, _ in d["top"]} | {f["restaurante"] for f in d["ultimas"]})))
    filas = [{"Persona": f["persona"], "Restaurante": nom.get(f["restaurante"], "?"), "Nota": _nota(f["nota"]),
              "Cuándo": _cuando(f["fecha"])} for f in d["ultimas"]]
    return "".join([
        v.rejilla("r4",
                  v.kpi("usuarios", v.num(d["personas"]), "Personas que han ido", "Con al menos un «He ido»", destacada=True),
                  v.kpi("check", f"{d['total'] / d['personas']:.1f}".replace(".", ",") if d["personas"] else "—",
                        "Visitas por persona", "Entre las que han ido"),
                  v.kpi("pin", v.num(d["restaurantes"]), "Restaurantes distintos", "Visitados al menos una vez"),
                  v.kpi("amigos", v.num(d["en_grupo"]), "Fueron en grupo", "Un amigo les apuntó a su visita",
                        _pct(d["en_grupo"], d["total"]))),
        v.rejilla("r21",
                  v.tarjeta("Qué días se sale a comer", "Visitas por día de la semana",
                            v.columnas(m.DIAS_SEMANA, [("visitas", d["dias"], "rayas")])),
                  v.tarjeta("Los más visitados", "Restaurantes con más «He ido»",
                            v.barras_h([(nom.get(i, "?"), n) for i, n in d["top"]]))),
        v.rejilla("", v.tarjeta("Últimas visitas", "Las más recientes primero",
                                v.tabla(filas, ["Persona", "Restaurante", "Nota", "Cuándo"]))),
    ])


def detalle_resenas(r):
    d = m.resenas_detalle(r)
    nom = _nombres(tuple(sorted({i for i, _, _ in d["mejores"]} | {f["restaurante"] for f in d["comentarios"]})))
    cinco = d["notas"][-1]
    filas = [{"Persona": f["persona"], "Restaurante": nom.get(f["restaurante"], "?"), "Nota": _nota(f["nota"]),
              "Comentario": f["comentario"], "Cuándo": _cuando(f["fecha"])} for f in d["comentarios"]]
    return "".join([
        v.rejilla("r4",
                  v.kpi("estrella", _nota(d["media"]), "Nota media", "De todas las visitas con estrellas", destacada=True),
                  v.kpi("check", v.num(d["con_nota"]), "Con estrellas", "Visitas valoradas"),
                  v.kpi("envio", v.num(d["con_comentario"]), "Con comentario", "Escribieron algo", _pct(d["con_comentario"], d["con_nota"])),
                  v.kpi("corazon", v.num(cinco), "De 5 estrellas", "Las mejores experiencias", _pct(cinco, d["con_nota"]), "verde")),
        v.rejilla("r21",
                  v.tarjeta("Cuántas estrellas ponen", "Reseñas por nota",
                            v.columnas([f"{x:g}".replace(".", ",") for x in m.TRAMOS_NOTA], [("reseñas", d["notas"], "rayas")])),
                  v.tarjeta("Mejor valorados", "Con 2 reseñas o más",
                            v.barras_h([(f"{nom.get(i, '?')} ({n})", media) for i, media, n in d["mejores"]], formato=_nota))),
        v.rejilla("", v.tarjeta("Últimos comentarios", "Para vigilar lo que se publica",
                                v.tabla(filas, ["Persona", "Restaurante", "Nota", "Comentario", "Cuándo"]))),
    ])


def detalle_amistades(r):
    d = m.amistades_detalle(r)
    total = m.usuarios(r)["total"]
    return "".join([
        v.rejilla("r4",
                  v.kpi("amigos", v.num(d["con_amigos"]), "Personas con amigos", "Al menos una amistad aceptada",
                        _pct(d["con_amigos"], total), destacada=True),
                  v.kpi("usuarios", f"{d['media']:g}".replace(".", ","), "Amigos de media", "Entre quienes tienen alguno"),
                  v.kpi("reloj", v.num(d["pendientes"]), "Solicitudes sin responder", "Pendientes de aceptar"),
                  v.kpi("alerta", v.num(d["pendientes_viejas"]), "Sin responder hace +7 días", "Quizá no vieron el aviso",
                        "revisar" if d["pendientes_viejas"] else None, "rojo")),
        v.rejilla("r21",
                  v.tarjeta("Amistades nuevas por semana", f"Últimas {m.SEMANAS} semanas (por la fecha de la solicitud)",
                            v.columnas(_semanas(d["por_semana"]), [("amistades", list(d["por_semana"].values), "rayas")], cada=2)),
                  v.tarjeta("Quién tiene más amigos", "Amistades aceptadas", v.barras_h(d["top"]))),
    ])


def detalle_match(r):
    d = m.match_detalle(r)
    total = m.usuarios(r)["total"]
    nom = _nombres(tuple(sorted({i for i, _ in d["gustan"] + d["rechazados"]})))
    gusta, paso = d["gusta_semana"], d["paso_semana"]
    return "".join([
        v.rejilla("r4",
                  v.kpi("usuarios", v.num(d["personas"]), "Lo han probado", "Personas con algún swipe",
                        _pct(d["personas"], total), destacada=True),
                  v.kpi("rayo", f"{d['por_persona']:g}".replace(".", ","), "Swipes por persona", "Entre quienes lo usan"),
                  v.kpi("corazon", v.num(int(gusta.iloc[-1])), "«Me gusta» esta semana", "Entran en su lista",
                        *v.cambio(gusta.values), serie=gusta.values),
                  v.kpi("cerrado", v.num(int(paso.iloc[-1])), "«Paso» esta semana", "No vuelven a salirles",
                        *v.cambio(paso.values), serie=paso.values)),
        v.rejilla("r21",
                  v.tarjeta("Me gusta y paso por semana", f"Últimas {m.SEMANAS} semanas",
                            v.columnas(_semanas(gusta), [("paso", list(paso.values), "oscura"),
                                                         ("me gusta", list(gusta.values), "rayas")], cada=2)),
                  v.tarjeta("Los que más gustan", "Más «me gusta»", v.barras_h([(nom.get(i, "?"), n) for i, n in d["gustan"]]))),
        v.rejilla("r11",
                  v.tarjeta("Los más rechazados", "Más «paso»", v.barras_h([(nom.get(i, "?"), n) for i, n in d["rechazados"]])),
                  v.tarjeta("Quién desliza más", "Swipes por persona", v.barras_h(d["top"]))),
    ])


def denuncias(filas):
    if not filas:
        return v.rejilla("", v.tarjeta("", "", '<div class="vacio"><b>Todo en orden</b>No hay denuncias sin revisar.</div>'))
    return (v.rejilla("", *[v.denuncia(f) for f in filas])
            + '<div class="aviso">Para resolverla, en Supabase → Table Editor: borra la reseña (tabla visitas, por su ID '
              'visita) o la cuenta si hace falta, y marca la denuncia como revisada (tabla denuncias, revisada = true).</div>')


# ------------------------------------------------------------------ página
_entrar()
datos = _datos()
pendientes = m.denuncias_pendientes(datos.get("denuncias"), datos.get("perfiles"))
esperando = m.resumen_solicitudes(datos.get("solicitudes"))[0]["esperando"]
TITULOS = {
    "analisis": ("Análisis", "Los sitios de Descubrir y lo que piden los usuarios"),
    "uso": ("Usuarios y uso", "Quién usa la app y qué hace en ella"),
    "salud": ("Salud de los datos", "Reseñas leídas, fotos, fichas y espacio"),
    "denuncias": ("Denuncias", f"{len(pendientes)} sin revisar · Apple pide actuar en menos de 24 h"
                  if pendientes else "Reseñas y perfiles denunciados por los usuarios"),
}
seccion = st.query_params.get("s", "analisis")
if seccion not in TITULOS:
    seccion = "analisis"
detalle = st.query_params.get("d") if seccion == "uso" else None
if detalle not in DETALLES:
    detalle = None

lateral, principal = st.columns([1, 4.3], gap="medium")
with lateral:
    st.html(v.nav(seccion, {"denuncias": (len(pendientes), ""), "analisis": (esperando, "suave")}, st.user.get("name")))
    st.button("Cerrar sesión", on_click=st.logout, key="salir")
with principal:
    cab, boton = st.columns([5, 1], vertical_alignment="center")
    cab.html(v.cabecera(*DETALLES[detalle][:2], volver=("?s=uso", "Usuarios y uso")) if detalle
             else v.cabecera(*TITULOS[seccion]))
    if boton.button("↻ Actualizar", key="actualizar", width="stretch"):
        _datos.clear()
        _top_guardados.clear()
        st.rerun()
    for error in datos["_errores"]:
        st.warning(f"No se ha podido leer {error}")
    if detalle == "usuarios":
        detalle_usuarios(datos)
    elif detalle == "actividad":
        st.html(detalle_actividad(datos, 7 if st.query_params.get("p") == "7" else 30))
    elif detalle in ("listas", "visitas", "resenas", "amistades", "match"):
        st.html({"listas": detalle_listas, "visitas": detalle_visitas, "resenas": detalle_resenas,
                 "amistades": detalle_amistades, "match": detalle_match}[detalle](datos))
    else:
        st.html(denuncias(pendientes) if seccion == "denuncias"
                else {"analisis": analisis, "uso": uso, "salud": salud}[seccion](datos))
    st.caption("Datos de hace como mucho 10 minutos · solo lectura")
