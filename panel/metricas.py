"""Números del panel del creador (panel/panel.py). Sin Streamlit: `recoger` lee Supabase con la clave de servicio
y el resto son funciones puras que se prueban en tests/test_panel.py.

Los correos de los usuarios solo se usan para contar personas distintas: nunca salen de aquí."""
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "algoritmo"))
import datos as bd  # noqa: E402

ESTADOS_LUGAR = ["sin_analizar", "pendiente", "procesando", "analizado", "error", "cerrado"]
RESENAS_COMPLETO = 30          # lo que lee el procesador con la sesión de Google
RESENAS_POCAS = 10             # por debajo, el análisis es poco fiable
FOTOS_EXTRA_COMPLETAS = 5      # la principal + 3 de comida + 1 de ambiente
LIMITE_BD_GRATIS = 500 * 1024 ** 2   # plan gratis de Supabase
SEMANAS = 12
DIAS_RECIENTES = 30
TODO = 1_000_000


def _ahora():
    return datetime.now(timezone.utc)


# ---------------- lectura (red) ----------------

def contar(base, tabla, **filtros):
    """Cuántas filas cumplen los filtros (PostgREST), sin descargarlas."""
    r = requests.head(f"{base.url}/rest/v1/{tabla}", params={"select": "*", **filtros}, timeout=bd.TIMEOUT_S,
                      headers={**base._cabeceras, "Prefer": "count=exact", "Range": "0-0"})
    if not r.ok:
        raise bd.ErrorSupabase(f"contar {tabla}: {r.status_code}")
    return int(r.headers.get("Content-Range", "*/0").split("/")[-1])


def _usuarios_auth(base):
    """[{correo, creado, ultima_entrada, confirmado}] de las cuentas de email + contraseña (Supabase Auth)."""
    filas, pagina = [], 1
    while True:
        try:
            r = requests.get(f"{base.url}/auth/v1/admin/users", params={"page": pagina, "per_page": 1000},
                             headers=base._cabeceras, timeout=bd.TIMEOUT_S)
        except requests.RequestException as e:
            raise bd.ErrorSupabase(f"usuarios de Auth: sin respuesta ({type(e).__name__})") from e
        if not r.ok:
            raise bd.ErrorSupabase(f"usuarios de Auth: {r.status_code}")
        nuevos = r.json().get("users", [])
        filas += [{"correo": (u.get("email") or "").lower(), "creado": u.get("created_at"),
                   "ultima_entrada": u.get("last_sign_in_at"), "confirmado": bool(u.get("email_confirmed_at"))}
                  for u in nuevos]
        if len(nuevos) < 1000:
            return filas
        pagina += 1


def _tareas(base):
    hace_30 = (_ahora() - timedelta(days=DIAS_RECIENTES)).isoformat()
    pag = base._paginado
    return {
        **{f"lugares_{e}": (lambda e=e: contar(base, "lugares", estado_analisis=f"eq.{e}")) for e in ESTADOS_LUGAR},
        "sin_ficha": lambda: contar(base, "lugares", ficha_en="is.null", estado_analisis="neq.cerrado"),
        "sin_verificar": lambda: contar(base, "lugares", verificado_en="is.null", estado_analisis="neq.cerrado"),
        "restaurantes": lambda: pag("restaurantes", {
            "select": "id,leidas:datos->>Reseñas leídas,imagen,fotos_en,fotos", "order": "id"}, TODO),
        "analizados_30d": lambda: pag("lugares", {
            "select": "actualizado_en", "estado_analisis": "eq.analizado", "actualizado_en": f"gte.{hace_30}",
            "order": "id"}, TODO),
        "solicitudes": lambda: pag("solicitudes_analisis", {
            "select": "usuario,creado_en,lugar:lugares(nombre,estado_analisis,actualizado_en)",
            "order": "creado_en.desc"}, TODO),
        "listas": lambda: pag("listas", {"select": "id,usuario,estado,actualizado_en", "order": "id"}, TODO),
        "en_listas": lambda: pag("lista_restaurantes", {
            "select": "lista_id,restaurante_id", "order": "lista_id,restaurante_id"}, TODO),
        "perfiles": lambda: pag("perfiles", {"select": "usuario,nombre,alias,zona", "order": "usuario"}, TODO),
        "visitas": lambda: pag("visitas", {"select": "usuario,restaurante_id,nota,comentario,anadido_por,creado_en",
                                            "order": "creado_en"}, TODO),
        "deslizados": lambda: pag("deslizados", {"select": "usuario,restaurante_id,gusta,creado_en", "order": "creado_en"}, TODO),
        "amistades": lambda: pag("amistades", {"select": "solicitante,destinatario,estado,creado_en", "order": "creado_en"}, TODO),
        "dispositivos": lambda: pag("dispositivos", {"select": "usuario,plataforma,visto_en", "order": "token"}, TODO),
        "eatlist": lambda: pag("eatlist", {"select": "usuario,creado_en", "order": "creado_en"}, TODO),
        "denuncias": lambda: pag("denuncias", {
            "select": "denunciante,denunciado,motivo,detalle,contenido,visita_id,revisada,creado_en", "order": "id"}, TODO),
        "auth": lambda: _usuarios_auth(base),
        "tamano": base.tamano,
    }


def recoger(base):
    """Todo lo que enseña el panel, leído a la vez: {nombre: DataFrame | int | dict | None} + "_errores"."""
    with ThreadPoolExecutor(max_workers=8) as hilos:
        futuros = {nombre: hilos.submit(f) for nombre, f in _tareas(base).items()}
    resultado = {"_errores": []}
    for nombre, futuro in futuros.items():
        try:
            valor = futuro.result()
        except bd.ErrorSupabase as e:   # una tabla que falta (migración sin ejecutar) no tumba el panel
            resultado["_errores"].append(f"{nombre}: {e}")
            valor = None
        resultado[nombre] = pd.DataFrame(valor) if isinstance(valor, list) else valor
    return resultado


def nombres(base, ids):
    """{restaurante_id: nombre} (lo que no se encuentre, sin nombre)."""
    return base.nombres_de(list(ids)) if ids else {}


def nombres_top(base, conteo, n=10):
    """[(nombre, veces)] de los `n` restaurantes con más `conteo` ({id: veces})."""
    top = sorted(conteo.items(), key=lambda par: (-par[1], par[0]))[:n]
    nombres = base.nombres_de([i for i, _ in top]) if top else {}
    return [(nombres.get(i) or f"#{i}", veces) for i, veces in top]


# ---------------- cálculos (puros) ----------------

def _vacio(df):
    return df is None or df.empty


def _fechas(serie):
    return pd.to_datetime(pd.Series(serie, dtype="object"), utc=True, errors="coerce", format="ISO8601")


def por_semana(fechas, semanas=SEMANAS, ahora=None):
    """Serie {lunes de la semana: cuántos} de las últimas `semanas` (las vacías salen con 0)."""
    hoy = pd.Timestamp(ahora or _ahora()).tz_convert("UTC").normalize()
    lunes = hoy - pd.Timedelta(days=hoy.weekday())
    eje = pd.date_range(lunes - pd.Timedelta(weeks=semanas - 1), lunes, freq="7D")
    f = _fechas(fechas).dropna()
    cuenta = (f.dt.normalize() - pd.to_timedelta(f.dt.weekday, unit="D")).value_counts()
    return pd.Series([int(cuenta.get(d, 0)) for d in eje], index=eje.date, name="cuántos")


def por_dia(fechas, dias=DIAS_RECIENTES, ahora=None):
    """Serie {día: cuántos} de los últimos `dias`."""
    hoy = pd.Timestamp(ahora or _ahora()).tz_convert("UTC").normalize()
    eje = pd.date_range(hoy - pd.Timedelta(days=dias - 1), hoy, freq="D")
    cuenta = _fechas(fechas).dropna().dt.normalize().value_counts()
    return pd.Series([int(cuenta.get(d, 0)) for d in eje], index=eje.date, name="cuántos")


def _leidas(df):
    return pd.to_numeric(df["leidas"], errors="coerce").fillna(0) if "leidas" in df else pd.Series(0, index=df.index)


def resumen_restaurantes(df):
    """Calidad del catálogo: reseñas leídas y fotos."""
    if _vacio(df):
        return {"total": 0, "completos": 0, "pocas_resenas": 0, "sin_foto": 0, "galeria_pendiente": 0,
                "galeria_incompleta": 0, "resenas_media": 0.0}
    leidas = _leidas(df)
    n_fotos = df["fotos"].map(lambda f: len(f) if isinstance(f, list) else 0) if "fotos" in df else 0
    mirada = df["fotos_en"].notna() if "fotos_en" in df else pd.Series(False, index=df.index)
    return {
        "total": len(df),
        "completos": int((leidas >= RESENAS_COMPLETO).sum()),
        "pocas_resenas": int((leidas < RESENAS_POCAS).sum()),
        "sin_foto": int(df["imagen"].isna().sum()) if "imagen" in df else 0,
        "galeria_pendiente": int((~mirada).sum()),
        "galeria_incompleta": int((mirada & (n_fotos < FOTOS_EXTRA_COMPLETAS)).sum()),
        "resenas_media": round(float(leidas.mean()), 1),
    }


TRAMOS = ["0", "1-5", "6-9", "10-19", "20-29", "30 o más"]


def tramos_resenas(df):
    """Serie {tramo de reseñas leídas: restaurantes}, con todos los tramos."""
    if _vacio(df):
        return pd.Series(0, index=TRAMOS, name="restaurantes")
    tramos = pd.cut(_leidas(df), bins=[-1, 0, 5, 9, 19, 29, 10_000], labels=TRAMOS)
    return tramos.value_counts().reindex(TRAMOS, fill_value=0).rename("restaurantes")


def resumen_solicitudes(df, ahora=None):
    """Solicitudes de análisis: cuántas, cuántos sitios, en qué estado y cuánto tardan. Devuelve (dict, tabla)."""
    tabla_vacia = pd.DataFrame(columns=["Sitio", "Estado", "Pedido", "Veces"])
    if _vacio(df):
        return {"solicitudes": 0, "sitios": 0, "personas": 0, "esperando": 0, "hechos": 0, "fallidos": 0,
                "espera_mediana_h": None, "espera_max_actual_h": None}, tabla_vacia
    lugar = df["lugar"].map(lambda l: l or {})
    d = pd.DataFrame({"usuario": df["usuario"], "creado": _fechas(df["creado_en"]),
                      "nombre": lugar.map(lambda l: l.get("nombre") or "?"),
                      "estado": lugar.map(lambda l: l.get("estado_analisis")),
                      "hecho_en": _fechas(lugar.map(lambda l: l.get("actualizado_en")))})
    sitios = d.groupby("nombre").agg(estado=("estado", "first"), pedido=("creado", "min"),
                                     hecho_en=("hecho_en", "first"), veces=("usuario", "size"))
    esperando = sitios["estado"].isin(["pendiente", "procesando"])
    hechos = sitios["estado"] == "analizado"
    espera = (sitios.loc[hechos, "hecho_en"] - sitios.loc[hechos, "pedido"]).dt.total_seconds() / 3600
    espera = espera[espera >= 0]
    en_cola = (pd.Timestamp(ahora or _ahora()) - sitios.loc[esperando, "pedido"]).dt.total_seconds() / 3600
    tabla = (sitios.reset_index().sort_values("pedido", ascending=False)
             .assign(Pedido=lambda t: t["pedido"].dt.tz_convert("Europe/Madrid").dt.strftime("%d/%m/%Y %H:%M"))
             .rename(columns={"nombre": "Sitio", "estado": "Estado", "veces": "Veces"})[tabla_vacia.columns])
    return {
        "solicitudes": len(d), "sitios": len(sitios), "personas": int(d["usuario"].nunique()),
        "esperando": int(esperando.sum()), "hechos": int(hechos.sum()),
        "fallidos": int((sitios["estado"] == "error").sum()),
        "espera_mediana_h": round(float(espera.median()), 1) if len(espera) else None,
        "espera_max_actual_h": round(float(en_cola.max()), 1) if len(en_cola) else None,
    }, tabla


# (tabla, columna de fecha que cuenta como actividad o None)
_FUENTES_USUARIOS = [("perfiles", None), ("listas", "actualizado_en"), ("visitas", "creado_en"),
                     ("deslizados", "creado_en"), ("eatlist", "creado_en"), ("solicitudes", "creado_en"),
                     ("dispositivos", "visto_en")]   # abrir la app (018_notificaciones.sql) también cuenta


def _actividad(r):
    """(correos conocidos, DataFrame {u: correo, f: fecha} de todo lo que cuenta como actividad)."""
    conocidos, actividad = set(), []
    for nombre, fecha in _FUENTES_USUARIOS:
        df = r.get(nombre)
        if _vacio(df):
            continue
        quien = df["usuario"].str.lower()
        if nombre != "solicitudes":
            conocidos |= set(quien)
        if fecha:
            actividad.append(pd.DataFrame({"u": quien, "f": _fechas(df[fecha])}))
    auth = r.get("auth")
    if not _vacio(auth):
        conocidos |= set(auth["correo"])
        actividad.append(pd.DataFrame({"u": auth["correo"], "f": _fechas(auth["ultima_entrada"])}))
    act = pd.concat(actividad).dropna() if actividad else pd.DataFrame({"u": [], "f": _fechas([])})
    return conocidos - {""}, act


def usuarios(r, ahora=None):
    """Personas distintas (por correo, que no sale de aquí) y cuántas han hecho algo en 7 y 30 días."""
    ahora = pd.Timestamp(ahora or _ahora())
    conocidos, act = _actividad(r)
    auth, listas = r.get("auth"), r.get("listas")

    def activos(dias):
        return int(act.loc[act["f"] >= ahora - pd.Timedelta(days=dias), "u"].nunique())

    return {
        "total": len(conocidos),
        "activos_7d": activos(7),
        "activos_30d": activos(30),
        "con_lista": 0 if _vacio(listas) else int((listas["estado"] == "lista").sum()),
        "cuentas_email": 0 if _vacio(auth) else len(auth),
        "sin_confirmar": 0 if _vacio(auth) else int((~auth["confirmado"]).sum()),
    }


def resumen_match(df):
    """Food match: swipes, personas y porcentaje de «me gusta»."""
    if _vacio(df):
        return {"swipes": 0, "personas": 0, "me_gusta_pct": None}
    return {"swipes": len(df), "personas": int(df["usuario"].nunique()),
            "me_gusta_pct": round(100 * float(df["gusta"].mean()), 1)}


def denuncias_pendientes(df, perfiles):
    """Las denuncias sin revisar, la más nueva primero, con @alias en vez de correos (supabase/017)."""
    if _vacio(df):
        return []
    alias = {} if _vacio(perfiles) else {u: a for u, a in zip(perfiles["usuario"], perfiles["alias"]) if isinstance(a, str) and a}
    quien = lambda c: f"@{alias[c]}" if c in alias else "(sin @alias)"  # noqa: E731
    pendientes = df[~df["revisada"]].sort_values("creado_en", ascending=False)
    return [{"Fecha": str(f["creado_en"])[:16].replace("T", " "), "Denunciado": quien(f["denunciado"]),
             "Por": quien(f["denunciante"]), "Motivo": bd.MOTIVOS_DENUNCIA.get(f["motivo"], f["motivo"]),
             "Reseña denunciada": f.get("contenido") or "", "Detalle": f.get("detalle") or "",
             "ID visita": f.get("visita_id")} for _, f in pendientes.iterrows()]


def guardados(en_listas):
    """{restaurante_id: en cuántas listas está}."""
    if _vacio(en_listas):
        return {}
    return {int(k): int(v) for k, v in en_listas["restaurante_id"].value_counts().items()}


def _por_usuario(df, columna="usuario"):
    """{correo: filas} de un DataFrame (vacío si no hay datos o falta la columna)."""
    if _vacio(df) or columna not in df:
        return pd.Series(dtype="int64")
    return df[columna].str.lower().value_counts()


ESTADOS_LISTA = {"lista": "Procesada", "pendiente": "En cola", "procesando": "Analizándose", "error": "Error",
                 "sin_lista": "Sin lista"}


def fichas_usuarios(r):
    """Una fila por persona para el detalle «Usuarios» del panel, SIN su correo (solo sirve para cruzar tablas):
    quién es (@alias o nombre), tipo de cuenta, alta, última actividad, lista, visitas, reseñas, amigos, swipes y
    el móvil con el que abre la app. Las fechas, en hora de Madrid y sin zona."""
    conocidos, act = _actividad(r)
    perfiles, auth, listas = r.get("perfiles"), r.get("auth"), r.get("listas")
    visitas, amistades, moviles = r.get("visitas"), r.get("amistades"), r.get("dispositivos")
    perfil = {} if _vacio(perfiles) else {u.lower(): f for u, f in zip(perfiles["usuario"], perfiles.to_dict("records"))}
    cuenta = {} if _vacio(auth) else {c: f for c, f in zip(auth["correo"], auth.to_dict("records"))}
    lista = {} if _vacio(listas) else {u.lower(): f for u, f in zip(listas["usuario"], listas.to_dict("records"))}
    en_listas = r.get("en_listas")
    por_lista = ({} if _vacio(en_listas) or "lista_id" not in en_listas
                 else en_listas["lista_id"].value_counts().to_dict())
    con_resena = (pd.Series(dtype="int64") if _vacio(visitas) else
                  _por_usuario(visitas[visitas["nota"].notna() | visitas["comentario"].notna()]))
    amigos = pd.Series(dtype="int64")
    if not _vacio(amistades) and {"solicitante", "destinatario"} <= set(amistades):
        aceptadas = amistades[amistades["estado"] == "aceptada"]
        amigos = pd.concat([aceptadas["solicitante"], aceptadas["destinatario"]]).str.lower().value_counts()
    movil = ({} if _vacio(moviles) else
             moviles.assign(u=moviles["usuario"].str.lower()).groupby("u")["plataforma"]
             .agg(lambda p: " + ".join(sorted({x for x in p if isinstance(x, str)})) or "sí").to_dict())
    ultima = act.groupby("u")["f"].max() if len(act) else pd.Series(dtype="datetime64[ns, UTC]")
    madrid = lambda f: f.tz_convert("Europe/Madrid").tz_localize(None) if pd.notna(f) else pd.NaT  # noqa: E731
    cuentas = {k: _por_usuario(r.get(k)) for k in ("visitas", "deslizados")}
    filas = []
    for u in sorted(conocidos):
        p, a, li = perfil.get(u, {}), cuenta.get(u), lista.get(u, {})
        alias = p.get("alias") if isinstance(p.get("alias"), str) and p.get("alias") else None
        nombre = p.get("nombre") if isinstance(p.get("nombre"), str) else None
        filas.append({
            "Usuario": f"@{alias}" if alias else (nombre or "Sin perfil"),
            "Nombre": nombre or "",
            "Cuenta": "Google" if a is None else ("Email" if a.get("confirmado") else "Email sin confirmar"),
            "Alta": madrid(_fechas([a.get("creado")])[0]) if a else pd.NaT,
            "Última actividad": madrid(ultima.get(u)),
            "Lista": ESTADOS_LISTA.get(li.get("estado"), "Sin lista"),
            "Restaurantes": int(por_lista.get(li.get("id"), 0)),
            "Visitas": int(cuentas["visitas"].get(u, 0)),
            "Reseñas": int(con_resena.get(u, 0)),
            "Amigos": int(amigos.get(u, 0)),
            "Swipes": int(cuentas["deslizados"].get(u, 0)),
            "Móvil": movil.get(u, "—"),
            "Zona": "sí" if isinstance(p.get("zona"), str) and p.get("zona").strip() else "no",   # NaN no cuenta
        })
    df = pd.DataFrame(filas, columns=["Usuario", "Nombre", "Cuenta", "Alta", "Última actividad", "Lista", "Restaurantes",
                                      "Visitas", "Reseñas", "Amigos", "Swipes", "Móvil", "Zona"])
    return df.sort_values("Última actividad", ascending=False, na_position="last").reset_index(drop=True)


def _etiquetas(r):
    """{correo: "@alias" o nombre}: cómo se nombra a cada persona en el panel (nunca por su correo)."""
    perfiles = r.get("perfiles")
    if _vacio(perfiles):
        return {}
    nombres = perfiles["nombre"] if "nombre" in perfiles else pd.Series(None, index=perfiles.index)
    return {u.lower(): (f"@{a}" if isinstance(a, str) and a else (n if isinstance(n, str) and n else "Sin perfil"))
            for u, a, n in zip(perfiles["usuario"], perfiles["alias"], nombres)}


# (tabla, columna de fecha, cómo se llama la acción en el panel)
ACCIONES = [("visitas", "creado_en", "Visitas («He ido»)"), ("deslizados", "creado_en", "Swipes"),
            ("eatlist", "creado_en", "A la eatlist"), ("solicitudes", "creado_en", "Análisis pedidos"),
            ("listas", "actualizado_en", "Listas nuevas")]


def actividad(r, dias=DIAS_RECIENTES, ahora=None):
    """Lo que pasa en la app en los últimos `dias`: personas activas por día, cuántas veces se hace cada cosa y
    quién hace más (por @alias o nombre)."""
    ahora = pd.Timestamp(ahora or _ahora())
    desde = ahora - pd.Timedelta(days=dias)
    _, act = _actividad(r)
    act = act[act["f"] >= desde]
    hoy = ahora.tz_convert("UTC").normalize()
    eje = pd.date_range(hoy - pd.Timedelta(days=dias - 1), hoy, freq="D")
    cada_dia = act.assign(d=act["f"].dt.normalize()).groupby("d")["u"].nunique() if len(act) else {}
    acciones = []
    for tabla, columna, nombre in ACCIONES:
        df = r.get(tabla)
        acciones.append((nombre, 0 if _vacio(df) else int((_fechas(df[columna]) >= desde).sum())))
    etiquetas = _etiquetas(r)
    return {
        "por_dia": pd.Series([int(cada_dia.get(d, 0)) for d in eje], index=eje.date, name="personas"),
        "acciones": sorted(acciones, key=lambda a: -a[1]),
        "top": [(etiquetas.get(u, "Sin perfil"), int(n)) for u, n in act["u"].value_counts().head(8).items()],
        "personas": int(act["u"].nunique()),
        "eventos": len(act),
    }


TRAMOS_LISTA = ["1-10", "11-50", "51-100", "101-300", "Más de 300"]


def listas_resumen(r):
    """Las listas de Google Maps: en qué estado están (con quien aún no tiene ninguna), cuántos restaurantes
    tienen las procesadas y las más grandes."""
    conocidos, _ = _actividad(r)
    listas, en_listas = r.get("listas"), r.get("en_listas")
    estados = dict.fromkeys(ESTADOS_LISTA.values(), 0)
    con_lista, tamanos, top = set(), pd.Series(dtype="int64"), []
    if not _vacio(listas):
        for e in listas["estado"]:
            estados[ESTADOS_LISTA.get(e, "Sin lista")] += 1
        con_lista = set(listas["usuario"].str.lower())
        if not _vacio(en_listas) and "lista_id" in en_listas:
            por_lista = en_listas["lista_id"].value_counts()
            hechas = listas[listas["estado"] == "lista"]
            tamanos = pd.Series([int(por_lista.get(i, 0)) for i in hechas["id"]], index=hechas["usuario"].str.lower())
            etiquetas = _etiquetas(r)
            top = [(etiquetas.get(u, "Sin perfil"), int(n)) for u, n in tamanos.sort_values(ascending=False).head(8).items()]
    estados["Sin lista"] += len(conocidos - con_lista)
    tramos = pd.cut(tamanos[tamanos > 0], bins=[0, 10, 50, 100, 300, 10 ** 9], labels=TRAMOS_LISTA)
    return {
        "estados": list(estados.items()),
        "tramos": tramos.value_counts().reindex(TRAMOS_LISTA, fill_value=0),
        "media": round(float(tamanos.mean()), 1) if len(tamanos) else 0.0,
        "mayor": int(tamanos.max()) if len(tamanos) else 0,
        "vacias": int((tamanos == 0).sum()),
        "top": top,
    }


# ---------------- detalles de la segunda fila de «Usuarios y uso» ----------------
# Devuelven restaurantes por id (el panel pone los nombres) y personas por @alias o nombre (nunca su correo).
DIAS_SEMANA = ["L", "M", "X", "J", "V", "S", "D"]


def _con(df, *columnas):
    """El DataFrame si tiene datos y esas columnas; si no, None."""
    return None if _vacio(df) or not set(columnas) <= set(df) else df


def _ids_top(serie, n=8):
    return [(int(i), int(v)) for i, v in serie.head(n).items()]


def _ultimas(df, r, n, *extra):
    etiquetas = _etiquetas(r)
    df = df.assign(_f=_fechas(df["creado_en"])).sort_values("_f", ascending=False).head(n)
    return [{"persona": etiquetas.get(f["usuario"].lower(), "Sin perfil"), "restaurante": int(f["restaurante_id"]),
             "fecha": f["_f"], **{c: f.get(c) for c in extra}} for _, f in df.iterrows()]


def visitas_detalle(r, n=10):
    v = _con(r.get("visitas"), "usuario", "restaurante_id", "creado_en")
    if v is None:
        return {"total": 0, "personas": 0, "restaurantes": 0, "en_grupo": 0, "dias": [0] * 7, "top": [], "ultimas": []}
    dia = _fechas(v["creado_en"]).dt.tz_convert("Europe/Madrid").dt.weekday.value_counts()
    return {
        "total": len(v), "personas": int(v["usuario"].nunique()), "restaurantes": int(v["restaurante_id"].nunique()),
        "en_grupo": int(v["anadido_por"].notna().sum()) if "anadido_por" in v else 0,
        "dias": [int(dia.get(d, 0)) for d in range(7)],
        "top": _ids_top(v["restaurante_id"].value_counts()),
        "ultimas": _ultimas(v, r, n, "nota"),
    }


TRAMOS_NOTA = [x / 2 for x in range(1, 11)]   # 0,5 … 5 estrellas


def resenas_detalle(r, n=8, minimo=2):
    v = _con(r.get("visitas"), "usuario", "restaurante_id", "nota", "comentario", "creado_en")
    if v is None:
        return {"con_nota": 0, "media": None, "con_comentario": 0, "notas": [0] * 10, "mejores": [], "comentarios": []}
    notas = pd.to_numeric(v["nota"], errors="coerce")
    texto = v["comentario"].fillna("").astype(str).str.strip()
    cuenta = notas.dropna().round(1).value_counts()
    por_sitio = v.assign(n=notas).dropna(subset=["n"]).groupby("restaurante_id")["n"].agg(["mean", "size"])
    mejores = por_sitio[por_sitio["size"] >= minimo].sort_values(["mean", "size"], ascending=False).head(8)
    con_texto = v[texto != ""]
    return {
        "con_nota": int(notas.notna().sum()), "media": round(float(notas.mean()), 2) if notas.notna().any() else None,
        "con_comentario": len(con_texto),
        "notas": [int(cuenta.get(x, 0)) for x in TRAMOS_NOTA],
        "mejores": [(int(i), round(float(f["mean"]), 1), int(f["size"])) for i, f in mejores.iterrows()],
        "comentarios": _ultimas(con_texto, r, n, "nota", "comentario"),
    }


def amistades_detalle(r, ahora=None):
    a = _con(r.get("amistades"), "solicitante", "destinatario", "estado", "creado_en")
    vacio = {"aceptadas": 0, "pendientes": 0, "pendientes_viejas": 0, "con_amigos": 0, "media": 0.0,
             "por_semana": por_semana([], ahora=ahora), "top": []}
    if a is None:
        return vacio
    ahora = pd.Timestamp(ahora or _ahora())
    ok = a[a["estado"] == "aceptada"]
    pend = a[a["estado"] == "pendiente"]
    amigos = pd.concat([ok["solicitante"], ok["destinatario"]]).str.lower().value_counts()
    etiquetas = _etiquetas(r)
    return {
        "aceptadas": len(ok), "pendientes": len(pend),
        "pendientes_viejas": int((_fechas(pend["creado_en"]) < ahora - pd.Timedelta(days=7)).sum()),
        "con_amigos": len(amigos), "media": round(float(amigos.mean()), 1) if len(amigos) else 0.0,
        "por_semana": por_semana(ok["creado_en"], ahora=ahora),
        "top": [(etiquetas.get(u, "Sin perfil"), int(n)) for u, n in amigos.head(8).items()],
    }


def match_detalle(r, ahora=None):
    d = _con(r.get("deslizados"), "usuario", "restaurante_id", "gusta", "creado_en")
    if d is None:
        return {"personas": 0, "por_persona": 0.0, "gusta_semana": por_semana([], ahora=ahora),
                "paso_semana": por_semana([], ahora=ahora), "gustan": [], "rechazados": [], "top": []}
    gusta = d["gusta"].astype(bool)
    etiquetas = _etiquetas(r)
    quien = d["usuario"].str.lower().value_counts()
    return {
        "personas": len(quien), "por_persona": round(len(d) / len(quien), 1),
        "gusta_semana": por_semana(d.loc[gusta, "creado_en"], ahora=ahora),
        "paso_semana": por_semana(d.loc[~gusta, "creado_en"], ahora=ahora),
        "gustan": _ids_top(d.loc[gusta, "restaurante_id"].value_counts()),
        "rechazados": _ids_top(d.loc[~gusta, "restaurante_id"].value_counts(), 5),
        "top": [(etiquetas.get(u, "Sin perfil"), int(n)) for u, n in quien.head(8).items()],
    }
