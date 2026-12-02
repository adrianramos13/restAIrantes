"""Panel del creador: cómo va el análisis de restaurantes, quién usa la app y la salud de los datos.

Es una web de Streamlit aparte de la app (`streamlit run panel/panel.py`). Solo entran los correos de
`[panel] administradores` en los secrets, con el login de Google ([auth]); lee Supabase con la clave de servicio,
que no sale del servidor. Los números salen de panel/metricas.py."""
import streamlit as st

import metricas as m

st.set_page_config(page_title="Panel · ¿Dónde comemos?", page_icon="📊", layout="wide")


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


def _num(n):
    return "—" if n is None else f"{n:,}".replace(",", ".")


def _horas(h):
    if h is None:
        return "—"
    return f"{round(h * 60)} min" if h < 1 else (f"{h:.1f} h" if h < 48 else f"{h / 24:.1f} días")


def _columna(r, tabla, columna):
    df = r.get(tabla)
    return [] if m._vacio(df) else df[columna]


def pestana_analisis(r):
    lugares = {e: r.get(f"lugares_{e}") or 0 for e in m.ESTADOS_LUGAR}
    abiertos = sum(v for e, v in lugares.items() if e != "cerrado")
    res, tabla = m.resumen_solicitudes(r.get("solicitudes"))

    st.subheader("Sitios de Descubrir")
    c = st.columns(4)
    c[0].metric("Analizados", _num(lugares["analizado"]))
    c[1].metric("Sin analizar", _num(lugares["sin_analizar"]))
    c[2].metric("En cola / analizándose", f"{_num(lugares['pendiente'])} / {_num(lugares['procesando'])}",
                help="Si «analizándose» se queda fijo mucho rato, el procesador se cortó (se rescata al arrancar).")
    c[3].metric("Cerrados", _num(lugares["cerrado"]), help="Según Google Maps u Overture; no se enseñan.")
    if abiertos:
        st.progress(lugares["analizado"] / abiertos,
                    text=f"{lugares['analizado'] / abiertos:.1%} de los {_num(abiertos)} sitios abiertos analizados")

    st.subheader("Solicitudes de los usuarios")
    c = st.columns(4)
    c[0].metric("Sitios pedidos", _num(res["sitios"]),
                help=f"{_num(res['solicitudes'])} solicitudes de {_num(res['personas'])} personas")
    c[1].metric("Esperando", _num(res["esperando"]), help=f"El que más lleva: {_horas(res['espera_max_actual_h'])}")
    c[2].metric("Espera mediana", _horas(res["espera_mediana_h"]), help="Desde que se pide hasta que está analizado.")
    c[3].metric("Fallidos", _num(res["fallidos"]))
    if not tabla.empty:
        st.dataframe(tabla, hide_index=True, width="stretch", height=min(400, 38 + 35 * len(tabla)))

    st.subheader("Ritmo")
    izq, der = st.columns(2)
    with izq:
        st.caption("Sitios analizados por día (últimos 30 días)")
        st.bar_chart(m.por_dia(_columna(r, "analizados_30d", "actualizado_en")), y_label="sitios")
    with der:
        st.caption("Sitios pedidos por semana")
        st.bar_chart(m.por_semana(_columna(r, "solicitudes", "creado_en")), y_label="solicitudes")


def pestana_uso(r):
    u = m.usuarios(r)
    match = m.resumen_match(r.get("deslizados"))
    visitas, amistades = r.get("visitas"), r.get("amistades")
    c = st.columns(4)
    c[0].metric("Usuarios", _num(u["total"]), help=f"{_num(u['cuentas_email'])} con email y contraseña "
                                                   f"({_num(u['sin_confirmar'])} sin confirmar); el resto, con Google")
    c[1].metric("Activos 7 días", _num(u["activos_7d"]),
                help="Han guardado algo, deslizado, pedido un análisis o entrado con contraseña. No se registra "
                     "quién solo mira, así que es un mínimo.")
    c[2].metric("Activos 30 días", _num(u["activos_30d"]))
    c[3].metric("Con lista de Google Maps", _num(u["con_lista"]))

    c = st.columns(4)
    c[0].metric("Visitas («He ido»)", _num(0 if m._vacio(visitas) else len(visitas)))
    c[1].metric("Con reseña", _num(0 if m._vacio(visitas) else
                                   int((visitas["nota"].notna() | visitas["comentario"].notna()).sum())))
    aceptadas = 0 if m._vacio(amistades) else int((amistades["estado"] == "aceptada").sum())
    c[2].metric("Amistades", _num(aceptadas),
                help=f"Más {0 if m._vacio(amistades) else len(amistades) - aceptadas} pendientes")
    me_gusta = "—" if match["me_gusta_pct"] is None else f"{match['me_gusta_pct']} %"
    c[3].metric("Food match", _num(match["swipes"]), help=f"{_num(match['personas'])} personas · «me gusta» {me_gusta}")

    izq, der = st.columns(2)
    with izq:
        st.caption("Altas por semana (solo cuentas con email; las de Google no guardan fecha de alta)")
        st.bar_chart(m.por_semana(_columna(r, "auth", "creado")), y_label="altas")
    with der:
        st.caption("Visitas por semana")
        st.bar_chart(m.por_semana(_columna(r, "visitas", "creado_en")), y_label="visitas")
    st.caption("Food match: swipes por semana")
    st.bar_chart(m.por_semana(_columna(r, "deslizados", "creado_en")), y_label="swipes")

    st.subheader("Los más guardados en listas")
    top = _top_guardados(tuple(sorted(m.guardados(r.get("en_listas")).items())))
    if top:
        st.dataframe([{"Restaurante": n, "Listas": v} for n, v in top], hide_index=True, width="stretch")


def pestana_salud(r):
    rest = m.resumen_restaurantes(r.get("restaurantes"))
    st.subheader("Restaurantes analizados")
    c = st.columns(4)
    c[0].metric("Restaurantes", _num(rest["total"]))
    c[1].metric(f"Con {m.RESENAS_COMPLETO} reseñas", _num(rest["completos"]), help="Análisis completo.")
    c[2].metric(f"Con menos de {m.RESENAS_POCAS} reseñas", _num(rest["pocas_resenas"]),
                help="Análisis poco fiable: candidatos a completar con el procesador.")
    c[3].metric("Reseñas leídas de media", rest["resenas_media"])
    st.caption("Restaurantes según cuántas reseñas se leyeron")
    st.bar_chart(m.tramos_resenas(r.get("restaurantes")), y_label="restaurantes")

    st.subheader("Fotos y fichas")
    c = st.columns(4)
    c[0].metric("Sin foto principal", _num(rest["sin_foto"]))
    c[1].metric("Galería sin mirar", _num(rest["galeria_pendiente"]))
    c[2].metric(f"Galería con menos de {m.FOTOS_EXTRA_COMPLETAS} fotos", _num(rest["galeria_incompleta"]))
    c[3].metric("Sitios sin ficha rápida", _num(r.get("sin_ficha")),
                help=f"Y {_num(r.get('sin_verificar'))} sin comprobar nunca si siguen abiertos")

    tamano = r.get("tamano") or {}
    if tamano:
        st.subheader("Espacio")
        izq, der = st.columns(2)
        en_bd, fotos = tamano.get("base de datos", 0), tamano.get("fotos", 0)
        izq.progress(min(1.0, en_bd / m.LIMITE_BD_GRATIS),
                     text=f"Base de datos: {en_bd / 1024 ** 2:.0f} MB de {m.LIMITE_BD_GRATIS / 1024 ** 2:.0f} MB gratis")
        der.metric("Fotos en Supabase Storage", f"{fotos / 1024 ** 2:.0f} MB",
                   help="Las nuevas van a Cloudflare R2; esto es lo que queda en Supabase.")


def pestana_denuncias(r):
    filas = m.denuncias_pendientes(r.get("denuncias"), r.get("perfiles"))
    if not filas:
        st.success("No hay denuncias sin revisar.")
        return
    st.warning(f"{len(filas)} denuncias sin revisar. Apple pide actuar en menos de 24 h.")
    st.dataframe(filas, hide_index=True, width="stretch")
    st.caption("Para resolverla, en Supabase → Table Editor: borra la reseña (tabla visitas, por su ID visita) o la "
               "cuenta si hace falta, y marca la denuncia como revisada (tabla denuncias, revisada = true).")


_entrar()
cabecera, boton = st.columns([5, 1])
cabecera.title("📊 Panel")
if boton.button("↻ Actualizar", width="stretch"):
    _datos.clear()
    _top_guardados.clear()
datos = _datos()
for error in datos["_errores"]:
    st.warning(f"No se ha podido leer {error}")
analisis, uso, salud, denuncias = st.tabs(["Análisis", "Usuarios y uso", "Salud de los datos", "Denuncias"])
with denuncias:
    pestana_denuncias(datos)
with analisis:
    pestana_analisis(datos)
with uso:
    pestana_uso(datos)
with salud:
    pestana_salud(datos)
st.caption("Datos de hace como mucho 10 minutos · solo lectura")
