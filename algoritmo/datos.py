"""
Base de datos del modo multiusuario (Supabase), sin Streamlit: la usan la app (algoritmo/app.py),
el procesador de listas (obtener_datos/procesar_solicitudes.py) y la migración inicial.

Habla con la API REST de Supabase (PostgREST y Storage) con `requests` y la clave de servicio:
SOLO desde el servidor de Streamlit o tu ordenador, nunca en el navegador. Las tablas están en
supabase/esquema.sql.
"""

import base64
import io
import math
import re
import unicodedata
import urllib.parse
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

from logica import COL_ANADIDO, COL_CATEGORIA, METROS_POR_GRADO, cocina_canonica, localidad_por_vecinos, sitio_de_comer

BUCKET_FOTOS = "fotos"
FOTOS_PORTADA_MIN = 5   # con menos fotos propias, la cinta de la portada usa las predeterminadas
# Supabase.localidades: en el centro sobran vecinos a 150 m (mismo resultado que 250 m, la mitad de tiempo: ~1 s por
# tanda de 15); en el campo no hay ninguno y se mira a 1,5 km
RADIOS_LOCALIDAD_M = (150, 1500)
TIMEOUT_S = 30
FILAS_POR_PETICION = 100   # al guardar o buscar por clave, para no hacer URLs/peticiones enormes
COLUMNAS_PLATOS = ["ID_Restaurante", "Plato", "Sentimiento"]


class ErrorSupabase(Exception):
    pass


def clave_restaurante(nombre):
    """Clave del catálogo compartido: el nombre de Google normalizado (NFKC, espacios colapsados,
    minúsculas). Es la misma normalización que el cruce exacto del clasificador."""
    if not isinstance(nombre, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", nombre)).strip().lower()


def valor_para_json(valor):
    """JSON no admite NaN ni tipos de numpy/pandas: NaN -> None y numpy -> Python."""
    if valor is None:
        return None
    if isinstance(valor, np.bool_):
        return bool(valor)
    if isinstance(valor, np.integer):
        return int(valor)
    if isinstance(valor, (np.floating, float)):
        return None if math.isnan(valor) else float(valor)
    if isinstance(valor, pd.Timestamp):
        return valor.isoformat()
    try:
        if pd.isna(valor):
            return None
    except (TypeError, ValueError):   # listas, dicts...: pd.isna no da un único booleano
        pass
    return valor


def fila_para_json(fila):
    return {str(k): valor_para_json(v) for k, v in dict(fila).items()}


def filas_a_dataframes(filas):
    """Filas de lista_restaurantes (con su restaurante embebido) -> (maestro, df_platos), con las
    mismas columnas que las hojas "Restaurantes" y "Platos mencionados" de clasificacion_jev.xlsx.
    El ID de cada restaurante es su id del catálogo, que no cambia aunque cambie la lista."""
    registros, platos = [], []
    for f in sorted(filas, key=lambda f: f["posicion"]):
        r = f["restaurantes"]
        d = r.get("datos") or {}
        registros.append({**d, COL_CATEGORIA: cocina_canonica(d.get(COL_CATEGORIA)), "ID": r["id"], "Imagen archivo": r.get("imagen"),
                          **({COL_ANADIDO: f["anadido_en"]} if "anadido_en" in f else {})})
        for p in r.get("platos") or []:
            platos.append({"ID_Restaurante": r["id"], "Plato": p.get("Plato"), "Sentimiento": p.get("Sentimiento")})
    return pd.DataFrame(registros), pd.DataFrame(platos, columns=COLUMNAS_PLATOS)


# Solo enlaces de listas de Google Maps: el procesador abre el enlace en TU Chrome, con TU sesión
# de Google iniciada, así que no puede aceptar cualquier web que pegue un usuario.
_PATRON_ENLACE_LISTA = re.compile(
    r"^https://(maps\.app\.goo\.gl/[A-Za-z0-9_-]+|goo\.gl/maps/[A-Za-z0-9_-]+|(www\.)?google\.(com|es)/maps/\S+)$")


LARGO_MAX_NOMBRE = 40   # el mismo límite que la tabla perfiles


PREFERENCIAS_DEFECTO = {"transporte": "En coche", "tiempo": 20, "presupuesto": [0, 30]}


def _es_paso_de_5(valor, minimo, maximo):
    return isinstance(valor, int) and not isinstance(valor, bool) and minimo <= valor <= maximo and valor % 5 == 0


def preferencias_validas(guardadas):
    """Preferencias de búsqueda (Perfil) listas para usar como valores iniciales del buscador: lo que
    falte o no valga (vienen de la base de datos) se queda con el valor por defecto."""
    guardadas = guardadas if isinstance(guardadas, dict) else {}
    p = dict(PREFERENCIAS_DEFECTO)
    if guardadas.get("transporte") in ("En coche", "A pie"):
        p["transporte"] = guardadas["transporte"]
    if _es_paso_de_5(guardadas.get("tiempo"), 5, 60):
        p["tiempo"] = guardadas["tiempo"]
    presupuesto = guardadas.get("presupuesto")
    if (isinstance(presupuesto, (list, tuple)) and len(presupuesto) == 2
            and all(_es_paso_de_5(x, 0, 100) for x in presupuesto) and presupuesto[0] <= presupuesto[1]):
        p["presupuesto"] = list(presupuesto)
    return p


def validar_nombre(nombre):
    """Nombre visible del usuario, limpio. Lanza ValueError con un mensaje para el usuario si no vale."""
    nombre = re.sub(r"\s+", " ", nombre or "").strip()
    if not nombre:
        raise ValueError("Escribe un nombre.")
    if len(nombre) > LARGO_MAX_NOMBRE:
        raise ValueError(f"El nombre puede tener como mucho {LARGO_MAX_NOMBRE} caracteres.")
    if any(c in nombre for c in "<>"):   # se muestra en la portada: nada de etiquetas HTML
        raise ValueError("El nombre no puede llevar los caracteres < ni >.")
    return nombre


def enlace_lista_valido(enlace):
    return isinstance(enlace, str) and bool(_PATRON_ENLACE_LISTA.match(enlace.strip()))


def filas_catalogo_desde_excel(df_rest, df_platos):
    """Hojas "Restaurantes" y "Platos mencionados" (las de clasificacion_jev.xlsx) -> filas del
    catálogo {clave, datos, platos, imagen}, en el orden de df_rest. Un restaurante repetido
    (misma clave) se guarda una vez: Postgres no deja actualizar la misma fila dos veces en una
    misma petición."""
    platos_por_id = {}
    for p in df_platos.to_dict("records") if not df_platos.empty else []:
        platos_por_id.setdefault(p["ID_Restaurante"], []).append(
            {"Plato": valor_para_json(p["Plato"]), "Sentimiento": valor_para_json(p["Sentimiento"])})
    filas, vistas = [], set()
    for fila in df_rest.to_dict("records"):
        clave = clave_restaurante(fila.get("Nombre"))
        if not clave or clave in vistas:
            continue
        vistas.add(clave)
        imagen = valor_para_json(fila.get("Imagen archivo"))
        datos = fila_para_json({k: v for k, v in fila.items() if k not in ("ID", "Imagen archivo")})
        filas.append({"clave": clave, "datos": datos, "platos": platos_por_id.get(fila.get("ID"), []),
                      "imagen": imagen or None})
    return filas


def url_foto(url_supabase, archivo):
    if not archivo:
        return None
    return f"{url_supabase.rstrip('/')}/storage/v1/object/public/{BUCKET_FOTOS}/{urllib.parse.quote(archivo)}"


def _ahora():
    return datetime.now(timezone.utc).isoformat()


def _filtro_in(valores):
    """Valores para el filtro in.(...) de PostgREST, entre comillas (los nombres llevan comas, paréntesis...)."""
    return "(" + ",".join('"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' for v in valores) + ")"


def _par(a, b, uno="solicitante", otro="destinatario"):
    """Filtro or/and de PostgREST para la relación entre a y b (columnas `uno` y `otro`), en los dos sentidos."""
    return (f"(and({uno}.eq.{_comillas(a)},{otro}.eq.{_comillas(b)}),"
            f"and({uno}.eq.{_comillas(b)},{otro}.eq.{_comillas(a)}))")


MOTIVOS_DENUNCIA = {"spam": "Spam o publicidad", "ofensivo": "Ofensivo o de odio", "acoso": "Acoso",
                    "falso": "Información falsa", "otro": "Otro motivo"}   # = check de supabase/017


def _falta_tabla(e):
    """El error de PostgREST cuando la tabla aún no existe (migración sin ejecutar)."""
    return "PGRST205" in str(e) or "42P01" in str(e)


def _comillas(valor):
    return '"' + str(valor).replace("\\", "\\\\").replace('"', '\\"') + '"'


def texto_busqueda(texto):
    """Nombre para buscar: minúsculas, sin tildes y solo letras, números y espacios. Es lo que se guarda en
    lugares.nombre_busqueda y lo que se hace con lo que escribe el usuario (que así no puede colar comodines
    ni filtros de PostgREST)."""
    if not isinstance(texto, str):
        return ""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w ]|_", " ", sin_tildes.lower())).strip()


def caja_alrededor(lat, lon, radio_km):
    """(lat_min, lat_max, lon_min, lon_max) de un cuadrado de `radio_km` alrededor del punto."""
    dlat = radio_km / 111.32
    dlon = radio_km / (111.32 * max(math.cos(math.radians(lat)), 0.01))
    return lat - dlat, lat + dlat, lon - dlon, lon + dlon


COLUMNAS_LUGAR = "id,nombre,categoria,lat,lon,direccion,ciudad,pais,web,telefono,estado_analisis,restaurante_id"
COLUMNAS_FICHA = "nota_google,cocina_google,foto"   # la ficha rápida (supabase/012_ficha_rapida.sql)
DIAS_ENTRE_VERIFICACIONES = 30   # cada cuánto se vuelve a comprobar en Google Maps si un sitio sigue abierto


# Fotos de perfil: la de la cuenta de Google o una propia subida a nuestro almacenamiento (perfiles/<hex>.jpg).
# Se enseñan a los amigos como <img>, así que no vale cualquier URL (lo mismo exige 007_foto_propia.sql).
_FOTO_GOOGLE = re.compile(r"^https://[a-z0-9.-]+\.googleusercontent\.com/[^\s\"'<>]*$")
_FOTO_PROPIA = re.compile(r"^https://[a-z0-9-]+\.supabase\.co/storage/v1/object/public/fotos/perfiles/[0-9a-f]{32}\.jpg$")
LADO_FOTO_PERFIL = 256                  # px: se guarda cuadrada y pequeña
MAX_BYTES_FOTO = 5 * 1024 * 1024        # lo más grande que se acepta al subirla
MAX_PIXELES_FOTO = 40_000_000           # imágenes enormes (o "bombas" de descompresión): fuera


def foto_valida(url):
    """La URL de la foto si es una foto de Google o una propia de nuestro almacenamiento; si no, None."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    return url if _FOTO_GOOGLE.match(url) or _FOTO_PROPIA.match(url) else None


_DATA_URL_FOTO = re.compile(r"^data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/]+={0,2})$")


def foto_desde_data_url(texto):
    """La foto que manda el navegador ("data:image/jpeg;base64,...") -> sus bytes. ValueError si no vale."""
    if not isinstance(texto, str) or len(texto) > MAX_BYTES_FOTO * 4 // 3 + 100:
        raise ValueError(f"La foto tiene que ocupar menos de {MAX_BYTES_FOTO // (1024 * 1024)} MB.")
    encontrada = _DATA_URL_FOTO.match(texto)
    if not encontrada:
        raise ValueError("No parece una foto: usa una imagen JPG, PNG o WEBP.")
    return base64.b64decode(encontrada.group(1))


def es_foto_propia(url):
    return isinstance(url, str) and bool(_FOTO_PROPIA.match(url))


def preparar_foto_perfil(contenido):
    """Foto subida por el usuario -> JPEG cuadrado de 256 px (recortada al centro, girada según el móvil y
    sin metadatos: ni GPS ni nada). ValueError con un mensaje para el usuario si no vale."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not contenido or len(contenido) > MAX_BYTES_FOTO:
        raise ValueError(f"La foto tiene que ocupar menos de {MAX_BYTES_FOTO // (1024 * 1024)} MB.")
    try:
        with Image.open(io.BytesIO(contenido)) as img:
            if img.width * img.height > MAX_PIXELES_FOTO:
                raise ValueError("La foto es demasiado grande.")
            img = ImageOps.exif_transpose(img).convert("RGB")
            img = ImageOps.fit(img, (LADO_FOTO_PERFIL, LADO_FOTO_PERFIL), method=Image.Resampling.LANCZOS)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("No parece una foto: usa una imagen JPG, PNG o WEBP.") from e
    salida = io.BytesIO()
    img.save(salida, format="JPEG", quality=85)
    return salida.getvalue()


ALIAS_VALIDO = re.compile(r"^[a-z0-9_.]{3,20}$")   # el mismo check que la tabla perfiles


def validar_alias(alias):
    """@usuario elegido por el usuario -> el que se guarda (sin @, en minúsculas). ValueError si no vale."""
    alias = (alias or "").strip().lstrip("@").lower()
    if not ALIAS_VALIDO.match(alias):
        raise ValueError("El nombre de usuario debe tener de 3 a 20 caracteres: letras sin tildes, números, "
                         "'_' o '.'.")
    return alias


LARGO_MAX_COMENTARIO = 280   # el mismo límite que la tabla visitas


def validar_nota(nota):
    """Nota de "He ido": obligatoria, de 0,5 a 5 en pasos de media estrella. ValueError si no vale."""
    if nota is None:
        raise ValueError("Pon las estrellas: ¿qué tal fue?")
    if isinstance(nota, bool) or not isinstance(nota, (int, float)) or not 0.5 <= nota <= 5 or (nota * 2) % 1:
        raise ValueError("La nota tiene que ir de 0,5 a 5 estrellas, en medias estrellas.")
    return float(nota)


def validar_comentario(comentario):
    comentario = re.sub(r"\s+", " ", comentario or "").strip()
    if len(comentario) > LARGO_MAX_COMENTARIO:
        raise ValueError(f"El comentario puede tener como mucho {LARGO_MAX_COMENTARIO} caracteres.")
    return comentario or None


def momento_visita(fecha=None):
    """creado_en de una visita (es la fecha que se ve en el Diario y en el Inicio de los amigos): ahora si fue
    hoy (o no se dice) y, si fue otro día, ese día a las 14:00 de Madrid. Nunca en el futuro."""
    try:
        from zoneinfo import ZoneInfo
        zona = ZoneInfo("Europe/Madrid")
    except Exception:   # sistema sin base de zonas horarias
        zona = timezone.utc
    hoy = datetime.now(zona).date()
    if fecha is None or fecha == hoy:
        return _ahora()
    if fecha > hoy:
        raise ValueError("La fecha no puede ser de un día que aún no ha llegado.")
    return datetime(fecha.year, fecha.month, fecha.day, 14, tzinfo=zona).isoformat()


def visitas_a_dataframe(visitas, nombres):
    """Visitas de amigos (con su restaurante embebido) -> DataFrame como el maestro, más las columnas
    "Amigo" (su nombre, de `nombres`: {usuario: nombre}), "Nota visita" y "Fecha visita"."""
    filas = []
    for v in visitas:
        r = v.get("restaurantes")
        if not r:
            continue
        filas.append({**(r.get("datos") or {}), "ID": r["id"], "Imagen archivo": r.get("imagen"),
                      "Amigo": nombres.get(v["usuario"], "Un amigo"), "Nota visita": v.get("nota"),
                      "Comentario visita": v.get("comentario"), "Fecha visita": v["creado_en"],
                      # para denunciar/bloquear y filtrar a los bloqueados; el correo nunca sale del servidor
                      "ID visita": v.get("id"), "Usuario visita": v["usuario"]})
    return pd.DataFrame(filas)


def eatlist_a_dataframe(filas):
    """Filas de la eatlist (con su restaurante embebido, ya en orden) -> DataFrame como el maestro, más
    "Posición" (1 = el que más te apetece)."""
    registros = [{**(f["restaurantes"].get("datos") or {}), "ID": f["restaurantes"]["id"],
                  "Imagen archivo": f["restaurantes"].get("imagen"), "Posición": f["posicion"]}
                 for f in filas if f.get("restaurantes")]
    return pd.DataFrame(registros)


def _lotes(elementos, tamano=FILAS_POR_PETICION):
    for i in range(0, len(elementos), tamano):
        yield elementos[i:i + tamano]


def _caja_postgrest(lat, lon, radio_m):
    """Filtro PostgREST (para dentro de un or=) de la caja de lado 2*radio_m centrada en (lat, lon)."""
    dlat = radio_m / METROS_POR_GRADO
    dlon = dlat / max(math.cos(math.radians(lat)), 0.01)
    return (f"and(lat.gte.{lat - dlat:.6f},lat.lte.{lat + dlat:.6f},"
            f"lon.gte.{lon - dlon:.6f},lon.lte.{lon + dlon:.6f})")


# Trozos de categorías de Google que no son sitios de comer (tiendas, empresas, salones de eventos...): el análisis por
# adelantado se los salta. "tienda" va aparte porque "Tienda de kebabs" sí es de comer.
NO_COMIDA = ("poller", "pescader", "carnicer", "charcuter", "jamoner", "fiambre", "comercio", "oficina", "fábrica",
             "fabricante", "productor", "supermercado", "hipermercado", "mayorista", "proveedor", "distribuidor",
             "frutería", "quesería", "farmacia", "gimnasio", "eventos", "bodas", "banquetes", "catering",
             "centro comercial", "inmobiliaria", "médico", "peluquer", "barbería", "taller", "almacén", "locutorio",
             "estanco", "museo", "iglesia", "agencia", "empresa", "zapater", "muebles")


def _filtro_comida():
    """Filtro `or` de PostgREST: sin categoría (no se sabe: se analiza) o con una que no esté en NO_COMIDA."""
    no = ",".join(f"cocina_google.not.ilike.*{trozo}*" for trozo in NO_COMIDA)
    return f"(cocina_google.is.null,and(or(cocina_google.not.ilike.*tienda*,cocina_google.ilike.*kebab*),{no}))"


# Una sola conexión (keep-alive) para todas las consultas: abrir una nueva cada vez costaba ~0,7 s por consulta.
_SESION = requests.Session()
_SESION.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=32))   # la API atiende en varios hilos


class Supabase:
    def __init__(self, url, clave_servicio, fotos_url=None, r2=None):
        """`fotos_url`: URL pública del bucket de R2 (las fotos de restaurantes y sitios se leen de ahí; sin ella,
        de Supabase Storage). `r2`: {cuenta, clave_id, clave_secreta, bucket} para subirlas (solo los scripts de
        obtener_datos/). Las fotos de perfil se quedan siempre en Supabase."""
        self.url = url.rstrip("/")
        self.fotos_url = fotos_url.rstrip("/") if fotos_url else None
        self.r2 = r2
        self._s3 = None
        self._cabeceras = {"apikey": clave_servicio}
        # Las claves antiguas (service_role, "eyJ...") son JWT y van también como Bearer; las nuevas
        # (sb_secret_...) no son JWT y Supabase solo las acepta en la cabecera apikey.
        if not clave_servicio.startswith("sb_"):
            self._cabeceras["Authorization"] = f"Bearer {clave_servicio}"

    def _rest(self, metodo, tabla, *, params=None, json=None, prefer=None):
        cabeceras = dict(self._cabeceras)
        if prefer:
            cabeceras["Prefer"] = prefer
        try:
            r = _SESION.request(metodo, f"{self.url}/rest/v1/{tabla}", params=params, json=json,
                                headers=cabeceras, timeout=TIMEOUT_S)
        except requests.RequestException as e:   # sin red, tiempo agotado...: la app ya sabe manejar ErrorSupabase
            raise ErrorSupabase(f"{metodo} {tabla}: sin respuesta de Supabase ({type(e).__name__})") from e
        if not r.ok:
            raise ErrorSupabase(f"{metodo} {tabla}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    # ---------------- listas (una por usuario) ----------------

    def lista_de(self, usuario):
        filas = self._rest("GET", "listas", params={"usuario": f"eq.{usuario}", "select": "*"})
        return filas[0] if filas else None

    def guardar_lista(self, usuario, *, enlace=None, estado, mensaje=None):
        """Crea o actualiza la lista del usuario. Devuelve la fila guardada."""
        fila = {"usuario": usuario, "estado": estado, "mensaje": mensaje, "actualizado_en": _ahora()}
        if enlace is not None:
            fila["enlace"] = enlace
        filas = self._rest("POST", "listas", params={"on_conflict": "usuario"}, json=fila,
                           prefer="resolution=merge-duplicates,return=representation")
        return filas[0]

    def pedir_actualizacion(self, usuario, enlace):
        """El usuario pega (o vuelve a pedir) su lista. Si otra persona ya tiene ESA MISMA lista
        procesada, se copia al momento (estado "lista"); si no, queda pendiente para el procesador."""
        lista = self.guardar_lista(usuario, enlace=enlace, estado="pendiente")
        igual = self.lista_procesada_con_enlace(enlace, excepto_usuario=usuario)
        ids = self.ids_de_lista(igual["id"]) if igual else []
        if not ids:
            return lista
        self.reemplazar_lista(lista["id"], ids + self.gustados_fuera(usuario, ids))
        self.marcar(lista["id"], "lista", f"{len(ids)} restaurantes (copiada de una lista ya procesada)")
        return {**lista, "estado": "lista"}

    def lista_procesada_con_enlace(self, enlace, excepto_usuario):
        filas = self._rest("GET", "listas", params={"enlace": f"eq.{enlace}", "estado": "eq.lista",
                                                    "usuario": f"neq.{excepto_usuario}", "select": "*", "limit": 1})
        return filas[0] if filas else None

    def ids_de_lista(self, lista_id):
        filas = self._rest("GET", "lista_restaurantes", params={
            "lista_id": f"eq.{lista_id}", "select": "restaurante_id,posicion", "order": "posicion.asc"})
        return [f["restaurante_id"] for f in filas]

    def listas_pendientes(self):
        return self._rest("GET", "listas", params={"estado": "eq.pendiente", "select": "*",
                                                   "order": "actualizado_en.asc"})

    def listas_con_enlace(self):
        return self._rest("GET", "listas", params={"enlace": "not.is.null", "select": "*",
                                                   "order": "actualizado_en.asc"})

    def marcar(self, lista_id, estado, mensaje=None):
        self._rest("PATCH", "listas", params={"id": f"eq.{lista_id}"},
                   json={"estado": estado, "mensaje": mensaje, "actualizado_en": _ahora()})

    def restaurantes_de(self, usuario):
        """(maestro, df_platos, lista) del usuario; DataFrames vacíos si aún no tiene restaurantes."""
        lista = self.lista_de(usuario)
        if not lista:
            return pd.DataFrame(), pd.DataFrame(columns=COLUMNAS_PLATOS), None
        fecha = ",anadido_en" if self.con_fecha_en_lista() else ""
        filas = self._rest("GET", "lista_restaurantes", params={
            "lista_id": f"eq.{lista['id']}", "select": f"posicion{fecha},restaurantes(id,datos,platos,imagen)"})
        maestro, df_platos = filas_a_dataframes(filas)
        return maestro, df_platos, lista

    def con_fecha_en_lista(self):
        """¿Está ya supabase/016_fecha_en_lista.sql? (se mira una vez): sin ella, las listas no llevan fecha."""
        if getattr(self, "_con_fecha_en_lista", None) is None:
            try:
                self._rest("GET", "lista_restaurantes", params={"select": "anadido_en", "limit": 1})
                self._con_fecha_en_lista = True
            except ErrorSupabase:
                self._con_fecha_en_lista = False
        return self._con_fecha_en_lista

    def reemplazar_lista(self, lista_id, ids_en_orden):
        """La lista del usuario pasa a tener exactamente estos restaurantes, en este orden. Los que ya estaban
        conservan cuándo se añadieron (016); los nuevos, ahora."""
        antes = {}
        if self.con_fecha_en_lista():
            antes = {f["restaurante_id"]: f.get("anadido_en") for f in self._rest("GET", "lista_restaurantes", params={
                "lista_id": f"eq.{lista_id}", "select": "restaurante_id,anadido_en"}) or []}
        vistos, filas, ahora = set(), [], _ahora()
        for posicion, id_r in enumerate(ids_en_orden, start=1):
            if id_r in vistos:   # mismo restaurante dos veces en la lista de Google
                continue
            vistos.add(id_r)
            filas.append({"lista_id": lista_id, "restaurante_id": id_r, "posicion": posicion,
                          **({"anadido_en": antes[id_r] if id_r in antes else ahora}   # sin fecha (de antes de
                             if self.con_fecha_en_lista() else {})})                     # la 016) sigue sin ella
        self._rest("DELETE", "lista_restaurantes", params={"lista_id": f"eq.{lista_id}"})
        for lote in _lotes(filas):
            self._rest("POST", "lista_restaurantes", json=lote)

    def quitar_de_lista(self, lista_id, restaurante_id):
        """Quita un restaurante de UNA lista (solo esa relación lista-restaurante). El restaurante sigue en el
        catálogo, con sus datos y reseñas, en las listas de los demás y en las valoraciones de quien haya ido."""
        self._rest("DELETE", "lista_restaurantes", params={"lista_id": f"eq.{int(lista_id)}",
                                                           "restaurante_id": f"eq.{int(restaurante_id)}"})

    # ---------------- perfil (datos personales) ----------------

    def perfil_de(self, usuario):
        filas = self._rest("GET", "perfiles", params={"usuario": f"eq.{usuario}", "select": "*"})
        return filas[0] if filas else None

    def guardar_perfil(self, usuario, nombre, preferencias=None):
        fila = {"usuario": usuario, "nombre": nombre, "actualizado_en": _ahora()}
        if preferencias is not None:
            fila["preferencias"] = preferencias_validas(preferencias)
        filas = self._rest("POST", "perfiles", params={"on_conflict": "usuario"}, json=fila,
                           prefer="resolution=merge-duplicates,return=representation")
        return filas[0]

    def borrar_usuario(self, usuario):
        """Borra todo lo de un usuario que elimina su cuenta: lista, perfil (y su foto propia), amigos, visitas,
        eatlist, deslizados, invitaciones y peticiones de análisis. El catálogo compartido no se toca. Las tablas de
        migraciones que aún no se hayan ejecutado se saltan."""
        u = _comillas(usuario)
        perfil = self.perfil_de(usuario) or {}
        pasos = [("visitas", {"usuario": f"eq.{usuario}"}, False), ("eatlist", {"usuario": f"eq.{usuario}"}, False),
                 ("amistades", {"or": f"(solicitante.eq.{u},destinatario.eq.{u})"}, False),
                 ("deslizados", {"usuario": f"eq.{usuario}"}, True),
                 ("solicitudes_analisis", {"usuario": f"eq.{usuario}"}, True),
                 ("invitaciones_visita", {"or": f"(de.eq.{u},para.eq.{u})"}, True),
                 ("bloqueos", {"or": f"(usuario.eq.{u},bloqueado.eq.{u})"}, True),
                 ("denuncias", {"or": f"(denunciante.eq.{u},denunciado.eq.{u})"}, True),
                 ("dispositivos", {"usuario": f"eq.{usuario}"}, True),
                 ("avisos_enviados", {"usuario": f"eq.{usuario}"}, True),
                 ("listas", {"usuario": f"eq.{usuario}"}, False), ("perfiles", {"usuario": f"eq.{usuario}"}, False)]
        for tabla, filtro, opcional in pasos:
            try:
                self._rest("DELETE", tabla, params=filtro)
            except ErrorSupabase:
                if not opcional:
                    raise
        try:   # en las visitas de sus amigos ya no consta que fueron con él (011_comensales.sql)
            self._rest("PATCH", "visitas", params={"anadido_por": f"eq.{usuario}"}, json={"anadido_por": None})
        except ErrorSupabase:
            pass
        self._borrar_foto_propia(perfil.get("foto"))

    # ---------------- amigos y "He ido" ----------------
    # Los usuarios son correos: se usan en las consultas, pero a la app solo le llegan nombre y @alias.

    def guardar_alias(self, usuario, nombre, alias):
        """Guarda el @usuario (ya validado con validar_alias). ValueError si ya lo tiene otra persona."""
        try:
            self._rest("POST", "perfiles", params={"on_conflict": "usuario"},
                       json={"usuario": usuario, "nombre": nombre, "alias": alias, "actualizado_en": _ahora()},
                       prefer="resolution=merge-duplicates")
        except ErrorSupabase as e:
            if ": 409 " in str(e):   # unique (alias) de la tabla perfiles
                raise ValueError(f"El nombre de usuario @{alias} ya lo tiene otra persona.") from e
            raise

    def directorio(self, excepto, limite=1000):
        """Toda la gente con @alias menos `excepto`: [{usuario, nombre, alias}], para el buscador de amigos
        (filtra el navegador mientras se escribe). ponytail: con más de `limite` usuarios, buscar en el servidor."""
        return self._rest("GET", "perfiles", params={
            "alias": "not.is.null", "usuario": f"neq.{excepto}", "select": "usuario,nombre,alias",
            "order": "alias.asc", "limit": limite})

    def perfiles_de(self, usuarios):
        """{usuario: {nombre, alias, foto...}} de esos usuarios. Con "*" para no fallar si aún no existe la
        columna foto (006_fotos_perfil.sql): son datos del servidor, a la app solo le llegan nombre, alias y foto."""
        if not usuarios:
            return {}
        filas = self._rest("GET", "perfiles", params={"usuario": f"in.{_filtro_in(sorted(usuarios))}", "select": "*"})
        return {f["usuario"]: f for f in filas}

    def guardar_foto(self, usuario, nombre, foto):
        """Foto de perfil del usuario (la ven sus amigos): la de Google o una propia (subir_foto_perfil)."""
        if foto_valida(foto) is None:
            raise ValueError("Solo se guardan fotos de Google o subidas a la app.")
        self._rest("POST", "perfiles", params={"on_conflict": "usuario"}, prefer="resolution=merge-duplicates",
                   json={"usuario": usuario, "nombre": nombre, "foto": foto, "actualizado_en": _ahora()})

    def guardar_zona(self, usuario, nombre, zona, lat, lon):
        """"De dónde eres" (013_zona_perfil.sql): el texto elegido y su punto; None en los tres para quitarla."""
        self._rest("POST", "perfiles", params={"on_conflict": "usuario"}, prefer="resolution=merge-duplicates",
                   json={"usuario": usuario, "nombre": nombre, "zona": zona, "zona_lat": lat, "zona_lon": lon,
                         "actualizado_en": _ahora()})

    def gente_cerca(self, lat, lon, radio_km, excepto, limite=200):
        """Perfiles con @alias cuya zona cae en el cuadrado de `radio_km` alrededor de (lat, lon), menos `excepto`.
        El círculo exacto se recorta después (logica.sugerir_personas)."""
        dlat, dlon = radio_km / 111.0, radio_km / (111.0 * max(math.cos(math.radians(lat)), 0.01))
        return self._rest("GET", "perfiles", params={
            "alias": "not.is.null", "usuario": f"neq.{excepto}", "select": "usuario,nombre,alias,foto,zona_lat,zona_lon",
            "and": f"(zona_lat.gte.{lat - dlat},zona_lat.lte.{lat + dlat},zona_lon.gte.{lon - dlon},zona_lon.lte.{lon + dlon})",
            "limit": limite})

    def amistades_aceptadas_de(self, usuarios):
        """Amistades aceptadas en las que está alguno de esos usuarios: [{solicitante, destinatario}]."""
        if not usuarios:
            return []
        dentro = _filtro_in(sorted(usuarios))
        return self._rest("GET", "amistades", params={
            "or": f"(solicitante.in.{dentro},destinatario.in.{dentro})", "estado": "eq.aceptada",
            "select": "solicitante,destinatario", "limit": 5000})

    def amistades_de(self, usuario):
        """Filas de amistades donde participa el usuario (enviadas, recibidas y aceptadas)."""
        u = _comillas(usuario)
        return self._rest("GET", "amistades", params={"or": f"(solicitante.eq.{u},destinatario.eq.{u})",
                                                      "select": "*", "order": "creado_en.desc"})

    def relaciones_de(self, usuario):
        """Amigos y solicitudes del usuario: [{usuario, nombre, alias, estado, enviada}], donde `usuario`
        es el otro (su correo, solo para las consultas) y `enviada` dice si la pidió el usuario."""
        filas = self.amistades_de(usuario)
        otros = [f["destinatario"] if f["solicitante"] == usuario else f["solicitante"] for f in filas]
        perfiles = self.perfiles_de(set(otros))
        return [{"usuario": otro, "nombre": perfiles.get(otro, {}).get("nombre"),
                 "alias": perfiles.get(otro, {}).get("alias"), "foto": foto_valida(perfiles.get(otro, {}).get("foto")),
                 "estado": f["estado"], "enviada": f["solicitante"] == usuario} for otro, f in zip(otros, filas)]

    def solicitar_amistad(self, de, a):
        """Envía una solicitud de `de` a `a`. Si `a` ya se la había enviado a `de`, se aceptan las
        dos. Devuelve el estado final: "pendiente" o "aceptada"."""
        if de == a:
            raise ValueError("No puedes añadirte a ti mismo.")
        existentes = self._rest("GET", "amistades", params={"or": _par(de, a), "select": "*"})
        for fila in existentes:
            if fila["estado"] == "pendiente" and fila["solicitante"] == a:
                self.responder_solicitud(de, a, aceptar=True)
                return "aceptada"
            return fila["estado"]
        self._rest("POST", "amistades", json={"solicitante": de, "destinatario": a})
        return "pendiente"

    def responder_solicitud(self, usuario, de, aceptar):
        """El usuario acepta o rechaza (borra) la solicitud que le envió `de`."""
        filtro = {"solicitante": f"eq.{de}", "destinatario": f"eq.{usuario}", "estado": "eq.pendiente"}
        if aceptar:
            self._rest("PATCH", "amistades", params=filtro, json={"estado": "aceptada"})
        else:
            self._rest("DELETE", "amistades", params=filtro)

    def quitar_amistad(self, usuario, otro):
        """Deja de ser amigo (o cancela una solicitud enviada), en cualquiera de los dos sentidos."""
        self._rest("DELETE", "amistades", params={"or": _par(usuario, otro)})

    # ---------------- notificaciones push (supabase/018_notificaciones.sql) ----------------

    def guardar_dispositivo(self, usuario, token, plataforma):
        """La app se ha abierto en el móvil `token` con la cuenta `usuario` (visto_en = ahora). Si el token era de
        otra cuenta (se cambió de sesión en ese móvil), pasa a esta: los avisos van a quien está dentro."""
        self._rest("POST", "dispositivos", params={"on_conflict": "token"}, prefer="resolution=merge-duplicates",
                   json={"token": token, "usuario": usuario, "plataforma": plataforma, "visto_en": _ahora()})

    def borrar_dispositivo(self, token, usuario=None):
        """Quita un token (al cerrar sesión, o cuando Expo dice que ya no existe). Con `usuario`, solo si es suyo."""
        params = {"token": f"eq.{token}"}
        if usuario:
            params["usuario"] = f"eq.{usuario}"
        self._rest("DELETE", "dispositivos", params=params)

    def dispositivos(self, usuarios=None):
        """[{token, usuario, plataforma, creado_en, visto_en}] de esos usuarios (None = todos). Sin la tabla, []."""
        params = {"select": "*", "order": "token.asc"}
        if usuarios is not None:
            if not usuarios:
                return []
            params["usuario"] = f"in.{_filtro_in(sorted(usuarios))}"
        try:
            return self._paginado("dispositivos", params, 100_000)
        except ErrorSupabase as e:
            if _falta_tabla(e):
                return []
            raise

    def avisos_enviados(self, tipo):
        """{(usuario, clave)} de los avisos `tipo` ya mandados."""
        filas = self._paginado("avisos_enviados", {"select": "usuario,clave", "tipo": f"eq.{tipo}",
                                                   "order": "usuario.asc,clave.asc"}, 1_000_000)
        return {(f["usuario"], f["clave"]) for f in filas}

    def marcar_avisos(self, tipo, pares):
        """Apunta los avisos `tipo` mandados: pares = {(usuario, clave)}."""
        if pares:
            self._rest("POST", "avisos_enviados", params={"on_conflict": "usuario,tipo,clave"},
                       prefer="resolution=ignore-duplicates",
                       json=[{"usuario": u, "tipo": tipo, "clave": c} for u, c in sorted(pares)])

    def tiene_restaurantes(self, usuario):
        """¿Hay al menos un restaurante en la lista del usuario?"""
        lista = self.lista_de(usuario)
        if not lista:
            return False
        return bool(self._rest("GET", "lista_restaurantes", params={"lista_id": f"eq.{lista['id']}",
                                                                   "select": "restaurante_id", "limit": 1}))

    # ---------------- bloquear y denunciar (supabase/017_denuncias_bloqueos.sql) ----------------

    def bloqueados_de(self, usuario):
        """Correos con los que el usuario no se ve: los que ha bloqueado y los que le han bloqueado a él.
        Sin la tabla (017 sin ejecutar), ninguno; cualquier otro error se propaga (mejor fallar que enseñarlos)."""
        u = _comillas(usuario)
        try:
            filas = self._rest("GET", "bloqueos", params={"or": f"(usuario.eq.{u},bloqueado.eq.{u})",
                                                          "select": "usuario,bloqueado"})
        except ErrorSupabase as e:
            if _falta_tabla(e):
                return set()
            raise
        return {f["bloqueado"] if f["usuario"] == usuario else f["usuario"] for f in filas}

    def mis_bloqueos(self, usuario):
        """A quién ha bloqueado el usuario: [{id, bloqueado}], el último primero."""
        return self._rest("GET", "bloqueos", params={"usuario": f"eq.{usuario}", "select": "id,bloqueado",
                                                     "order": "creado_en.desc"})

    def bloquear(self, usuario, otro):
        """Dejan de verse: se guarda el bloqueo y se borran su amistad y las invitaciones entre los dos."""
        if usuario == otro:
            raise ValueError("No puedes bloquearte a ti mismo.")
        self._rest("POST", "bloqueos", params={"on_conflict": "usuario,bloqueado"},
                   prefer="resolution=ignore-duplicates", json={"usuario": usuario, "bloqueado": otro})
        self.quitar_amistad(usuario, otro)
        self._rest("DELETE", "invitaciones_visita", params={"or": _par(usuario, otro, "de", "para")})

    def desbloquear(self, usuario, bloqueo_id):
        self._rest("DELETE", "bloqueos", params={"id": f"eq.{int(bloqueo_id)}", "usuario": f"eq.{usuario}"})

    def visita_por_id(self, visita_id):
        """{usuario, comentario} de una visita (para denunciar o bloquear desde una reseña), o None."""
        filas = self._rest("GET", "visitas", params={"id": f"eq.{int(visita_id)}", "select": "usuario,comentario"})
        return filas[0] if filas else None

    def denunciar(self, usuario, denunciado, motivo, detalle=None, visita_id=None, contenido=None):
        if motivo not in MOTIVOS_DENUNCIA:
            raise ValueError("Elige un motivo.")
        if usuario == denunciado:
            raise ValueError("No puedes denunciarte a ti mismo.")
        self._rest("POST", "denuncias", json={
            "denunciante": usuario, "denunciado": denunciado, "motivo": motivo,
            "detalle": (detalle or "").strip()[:500] or None, "visita_id": visita_id,
            "contenido": (contenido or "")[:1000] or None})

    def registrar_visita(self, usuario, restaurante_id, nota=None, comentario=None, fecha=None, anadido_por=None):
        """"He ido": una valoración por persona y restaurante; si ya existía, se actualiza. `fecha`: el día que
        fue (por defecto hoy; ver momento_visita). `anadido_por`: quién le invitó, al aceptar una invitación."""
        fila = {"usuario": usuario, "restaurante_id": int(restaurante_id), "nota": validar_nota(nota),
                "comentario": validar_comentario(comentario), "creado_en": momento_visita(fecha)}
        if anadido_por:   # solo entonces (la columna es de supabase/011_comensales.sql)
            fila["anadido_por"] = anadido_por
        self._rest("POST", "visitas", params={"on_conflict": "usuario,restaurante_id"},
                   prefer="resolution=merge-duplicates", json=fila)

    # ---------------- "He ido con..." (invitaciones; supabase/011_comensales.sql) ----------------

    def invitar_comensales(self, usuario, restaurante_id, amigos, fecha=None):
        """Pregunta a esos amigos si fueron con el usuario: hasta que no lo aceptan, no les sale nada en su perfil.
        Quien llama comprueba que son amigos suyos."""
        amigos = sorted(set(amigos) - {usuario})
        if amigos:
            dia = (fecha or datetime.now(timezone.utc).date()).isoformat()
            self._rest("POST", "invitaciones_visita", params={"on_conflict": "de,para,restaurante_id"},
                       prefer="resolution=merge-duplicates",
                       json=[{"de": usuario, "para": a, "restaurante_id": int(restaurante_id), "fecha": dia}
                             for a in amigos])

    def invitados_de(self, usuario, restaurante_id):
        """A quién ha invitado el usuario en ese restaurante y aún no ha contestado (correos)."""
        return [f["para"] for f in self._rest("GET", "invitaciones_visita", params={
            "de": f"eq.{usuario}", "restaurante_id": f"eq.{int(restaurante_id)}", "select": "para"})]

    def invitaciones_para(self, usuario):
        """Las que tiene que contestar el usuario, con el restaurante embebido (las últimas primero)."""
        return self._rest("GET", "invitaciones_visita", params={
            "para": f"eq.{usuario}", "order": "creado_en.desc",
            "select": "de,restaurante_id,fecha,restaurantes(id,datos)"})

    def borrar_invitacion(self, de, para, restaurante_id):
        self._rest("DELETE", "invitaciones_visita", params={"de": f"eq.{de}", "para": f"eq.{para}",
                                                            "restaurante_id": f"eq.{int(restaurante_id)}"})

    def aceptar_invitacion(self, usuario, de, restaurante_id, nota=None, comentario=None, fecha=None):
        """Sí, fue con `de`: se le guarda su visita (con su nota y su comentario; si ya la tenía, se actualiza esa
        misma: una sola entrada) y la invitación desaparece."""
        self.registrar_visita(usuario, restaurante_id, nota, comentario, fecha=fecha, anadido_por=de)
        self.borrar_invitacion(de, usuario, restaurante_id)

    def comensales_de(self, usuario, restaurante_id):
        """Los amigos (correos) que aceptaron que fueron con el usuario a ese restaurante."""
        return [f["usuario"] for f in self._rest("GET", "visitas", params={
            "anadido_por": f"eq.{usuario}", "restaurante_id": f"eq.{int(restaurante_id)}", "select": "usuario"})]

    def anadido_por(self, usuario, restaurante_id):
        """Con quién fue el usuario a ese restaurante, si aceptó una invitación suya (correo), o None."""
        filas = self._rest("GET", "visitas", params={"usuario": f"eq.{usuario}", "restaurante_id": f"eq.{int(restaurante_id)}",
                                                     "anadido_por": "not.is.null", "select": "anadido_por"})
        return filas[0]["anadido_por"] if filas else None

    def quitar_visita(self, usuario, restaurante_id):
        self._rest("DELETE", "visitas", params={"usuario": f"eq.{usuario}",
                                                "restaurante_id": f"eq.{int(restaurante_id)}"})

    def visitas_de(self, usuarios, limite=10, desde=None):
        """Últimas visitas de esos usuarios (solo las de `desde` en adelante, si se da: un datetime con zona
        horaria), con su restaurante del catálogo embebido."""
        if not usuarios:
            return []
        params = {"usuario": f"in.{_filtro_in(sorted(usuarios))}", "order": "creado_en.desc", "limit": limite,
                  "select": "id,usuario,nota,comentario,creado_en,restaurantes(id,datos,imagen)"}
        if desde is not None:
            params["creado_en"] = f"gte.{desde.isoformat()}"
        return self._rest("GET", "visitas", params=params)

    def resenas_de(self, restaurante_id, limite=100):
        """Las visitas a un restaurante con nota o comentario (de todos los usuarios), de la más reciente."""
        return self._rest("GET", "visitas", params={
            "restaurante_id": f"eq.{int(restaurante_id)}", "or": "(nota.not.is.null,comentario.not.is.null)",
            "order": "creado_en.desc", "limit": limite, "select": "id,usuario,nota,comentario,creado_en"})

    def visitas_valoradas(self, hasta, desde=None, limite=200):
        """Visitas con nota de todos los usuarios anteriores a `hasta` (datetime con zona), con su restaurante
        embebido: con `desde`, las de ese intervalo de mejor a peor nota; sin él, las últimas."""
        params = {"nota": "not.is.null", "limit": limite, "order": "nota.desc,creado_en.desc" if desde else "creado_en.desc",
                  "select": "id,usuario,nota,comentario,creado_en,restaurantes(id,datos,imagen)"}
        params["and"] = f"(creado_en.lt.{hasta.isoformat()}" + (f",creado_en.gte.{desde.isoformat()})" if desde else ")")
        return self._rest("GET", "visitas", params=params)

    # ---------------- eatlist (los que quieres probar, en orden) ----------------

    def eatlist_de(self, usuario):
        return self._rest("GET", "eatlist", params={"usuario": f"eq.{usuario}", "order": "posicion.asc",
                                                    "select": "posicion,restaurantes(id,datos,imagen)"})

    def guardar_eatlist(self, usuario, ids):
        """Deja la eatlist del usuario con esos restaurantes y en ese orden (el primero, el nº 1)."""
        ids = list(dict.fromkeys(int(i) for i in ids))
        if ids:
            self._rest("POST", "eatlist", params={"on_conflict": "usuario,restaurante_id"},
                       prefer="resolution=merge-duplicates",
                       json=[{"usuario": usuario, "restaurante_id": i, "posicion": n} for n, i in enumerate(ids, 1)])
        sobran = {"usuario": f"eq.{usuario}"}
        if ids:
            sobran["restaurante_id"] = f"not.in.({','.join(map(str, ids))})"
        self._rest("DELETE", "eatlist", params=sobran)

    # ---------------- «Food match»: restaurantes deslizados (supabase/014_deslizar.sql) ----------------

    # ---------------- fotos extra (supabase/015_fotos_extra.sql) ----------------

    def con_fotos_extra(self):
        """¿Está ya supabase/015_fotos_extra.sql? (se mira una vez): sin ella, ni se buscan ni se enseñan."""
        if getattr(self, "_con_fotos_extra", None) is None:
            try:
                self._rest("GET", "restaurantes", params={"select": "fotos_en", "limit": 1})
                self._con_fotos_extra = True
            except ErrorSupabase:
                self._con_fotos_extra = False
        return self._con_fotos_extra

    def restaurantes_sin_fotos(self, limite):
        """[{id, nombre, lat, lon}] de los restaurantes cuya galería aún no se ha mirado."""
        return self._rest("GET", "restaurantes", params={
            "select": "id,nombre:datos->>Nombre,lat,lon", "fotos_en": "is.null", "order": "id", "limit": limite})

    def guardar_fotos(self, restaurante_id, archivos):
        """Apunta las fotos de un restaurante (lista de archivos, puede estar vacía: ya se miró y no había)."""
        self._rest("PATCH", "restaurantes", params={"id": f"eq.{int(restaurante_id)}"},
                   json={"fotos": list(archivos), "fotos_en": _ahora()})

    def fotos_de(self, restaurante_id):
        """Archivos de las fotos extra de un restaurante ([] si no tiene o sin la 015)."""
        return self.fotos_de_varios([restaurante_id]).get(int(restaurante_id), [])

    def fotos_de_varios(self, ids):
        """{id: archivos} de las fotos extra de esos restaurantes, en una petición (los que no tienen no salen)."""
        if not ids or not self.con_fotos_extra():
            return {}
        filas = self._rest("GET", "restaurantes", params={"id": f"in.({','.join(str(int(i)) for i in set(ids))})",
                                                          "select": "id,fotos"})
        return {int(f["id"]): f["fotos"] for f in filas if f.get("fotos")}

    def en_listas_de(self, usuarios, ids):
        """{restaurante_id: [usuario]}: cuáles de esos restaurantes tiene en su lista cada uno de esos usuarios."""
        if not usuarios or not ids:
            return {}
        listas = self._rest("GET", "listas", params={"usuario": f"in.{_filtro_in(sorted(usuarios))}",
                                                     "select": "id,usuario"})
        dueno = {f["id"]: f["usuario"] for f in listas}
        if not dueno:
            return {}
        filas = self._rest("GET", "lista_restaurantes", params={
            "lista_id": f"in.({','.join(str(int(i)) for i in dueno)})",
            "restaurante_id": f"in.({','.join(str(int(i)) for i in set(ids))})", "select": "lista_id,restaurante_id"})
        resultado = {}
        for f in filas:
            resultado.setdefault(int(f["restaurante_id"]), []).append(dueno[f["lista_id"]])
        return resultado

    def comidas_juntos(self, usuario):
        """{otro: veces} que habéis ido juntos a comer: visitas que uno confirmó por invitación del otro
        (visitas.anadido_por, supabase/011_comensales.sql), en los dos sentidos."""
        u = _comillas(usuario)
        filas = self._rest("GET", "visitas", params={"or": f"(usuario.eq.{u},anadido_por.eq.{u})",
                                                     "anadido_por": "not.is.null", "select": "usuario,anadido_por",
                                                     "limit": 5000})
        return dict(Counter(f["anadido_por"] if f["usuario"] == usuario else f["usuario"] for f in filas))

    def con_deslizar(self):
        """¿Está ya supabase/014_deslizar.sql? (se mira una vez): sin ella, el botón no sale."""
        if getattr(self, "_con_deslizar", None) is None:
            try:
                self._rest("GET", "deslizados", params={"select": "usuario", "limit": 1})
                self._con_deslizar = True
            except ErrorSupabase:
                self._con_deslizar = False
        return self._con_deslizar

    def deslizados_de(self, usuario):
        """{id del restaurante: gusta} de todo lo que ha deslizado."""
        filas = self._paginado("deslizados", {"usuario": f"eq.{usuario}", "select": "restaurante_id,gusta",
                                              "order": "restaurante_id"}, 100_000)
        return {f["restaurante_id"]: f["gusta"] for f in filas}

    def nombres_de(self, ids):
        """{id: nombre} de esos restaurantes (solo el nombre: Food match no repite cadenas ya deslizadas)."""
        nombres = {}
        for lote in _lotes(sorted({int(i) for i in ids}), 500):
            for f in self._rest("GET", "restaurantes", params={"id": f"in.({','.join(map(str, lote))})",
                                                               "select": "id,nombre:datos->>Nombre"}):
                nombres[f["id"]] = f["nombre"]
        return nombres

    def guardados_en_listas(self):
        """{restaurante_id: en cuántas listas está}: lo que más guarda la gente (Food match: «de moda»)."""
        filas = self._paginado("lista_restaurantes", {"select": "restaurante_id", "order": "lista_id,restaurante_id"},
                               1_000_000)
        return dict(Counter(f["restaurante_id"] for f in filas))

    def guardar_deslizado(self, usuario, restaurante_id, gusta):
        self._rest("POST", "deslizados", params={"on_conflict": "usuario,restaurante_id"},
                   prefer="resolution=merge-duplicates",
                   json={"usuario": usuario, "restaurante_id": int(restaurante_id), "gusta": bool(gusta)})

    def no_me_gusta_ya(self, usuario, restaurante_id):
        """Lo has quitado de tu lista: deja de contar como «te gusta» (y no vuelve al sincronizar la lista)."""
        self._rest("PATCH", "deslizados", params={"usuario": f"eq.{usuario}", "restaurante_id": f"eq.{int(restaurante_id)}"},
                   json={"gusta": False})

    def gustados_fuera(self, usuario, ids):
        """Los que te gustaron deslizando y no están en `ids`, para no perderlos al reemplazar la lista con la de
        Google Maps. [] si aún no está supabase/014_deslizar.sql."""
        try:
            filas = self._rest("GET", "deslizados", params={"usuario": f"eq.{usuario}", "gusta": "is.true",
                                                            "select": "restaurante_id", "order": "creado_en"}) or []
        except ErrorSupabase:
            return []
        dentro = set(ids)
        return [f["restaurante_id"] for f in filas if f["restaurante_id"] not in dentro]

    def anadir_a_lista(self, lista_id, restaurante_id):
        """Añade un restaurante al final de una lista (si ya está, no hace nada)."""
        ultima = self._rest("GET", "lista_restaurantes", params={
            "lista_id": f"eq.{int(lista_id)}", "select": "posicion", "order": "posicion.desc", "limit": 1}) or []
        self._rest("POST", "lista_restaurantes", params={"on_conflict": "lista_id,restaurante_id"},
                   prefer="resolution=ignore-duplicates",
                   json={"lista_id": int(lista_id), "restaurante_id": int(restaurante_id),
                         "posicion": (ultima[0]["posicion"] if ultima else 0) + 1})

    def crear_lista_vacia(self, usuario):
        """Para quien aún no tiene lista y le gusta algo deslizando: una lista sin enlace de Google Maps."""
        return self.guardar_lista(usuario, estado="lista", mensaje="Creada al deslizar")

    # ---------------- catálogo compartido ----------------

    def todos_los_restaurantes(self):
        """(maestro, df_platos) con TODO el catálogo compartido (opción "Todos los restaurantes")."""
        filas, desde = [], 0
        while True:   # PostgREST devuelve como mucho 1000 filas por petición
            lote = self._rest("GET", "restaurantes", params={
                "select": "id,datos,platos,imagen", "order": "id.asc", "limit": 1000, "offset": desde})
            filas += lote
            if len(lote) < 1000:
                break
            desde += 1000
        return filas_a_dataframes([{"posicion": i, "restaurantes": f} for i, f in enumerate(filas)])

    def restaurantes_por_clave(self, claves):
        """{clave: fila del catálogo} para las claves que ya existen."""
        encontrados = {}
        for lote in _lotes(sorted({c for c in claves if c})):
            for fila in self._rest("GET", "restaurantes", params={
                    "clave": f"in.{_filtro_in(lote)}", "select": "id,clave,datos,platos,imagen"}):
                encontrados[fila["clave"]] = fila
        return encontrados

    def guardar_restaurantes(self, filas):
        """Crea o actualiza restaurantes del catálogo (por clave). Cada fila: {clave, datos,
        platos, imagen}. Devuelve {clave: id}."""
        ids = {}
        for lote in _lotes([{**f, "actualizado_en": _ahora()} for f in filas]):
            guardadas = self._rest("POST", "restaurantes", params={"on_conflict": "clave"}, json=lote,
                                   prefer="resolution=merge-duplicates,return=representation")
            ids.update({g["clave"]: g["id"] for g in guardadas})
        return ids

    def restaurantes_por_ids(self, ids):
        """(maestro, df_platos) de esos restaurantes del catálogo."""
        filas = []
        for lote in _lotes(sorted({int(i) for i in ids}), 500):   # ids cortos: caben 500 por URL (los filtros de Descubrir piden ~2.000)
            filas += self._rest("GET", "restaurantes", params={"id": f"in.({','.join(map(str, lote))})",
                                                               "select": "id,datos,platos,imagen"})
        return filas_a_dataframes([{"posicion": i, "restaurantes": f} for i, f in enumerate(filas)])

    def localidades(self, puntos):
        """{id: localidad} de cada (id, lat, lon): la que más se repite entre los lugares de Overture de alrededor
        (logica.localidad_por_vecinos; el catálogo no la tiene). Una petición por radio para todos los puntos: primero
        RADIOS_LOCALIDAD_M[0] y, solo para los que no tienen vecinos (zonas poco densas), el siguiente. Los que
        siguen sin vecinos (p. ej. fuera de la zona importada) no salen."""
        resultado, quedan = {}, list(puntos)
        for radio in RADIOS_LOCALIDAD_M:
            for lote in _lotes(quedan, 20):   # 20 cajas caben de sobra en la URL
                cajas = ",".join(_caja_postgrest(lat, lon, radio) for _, lat, lon in lote)
                cerca = self._paginado("lugares", {"select": "lat,lon,ciudad", "ciudad": "not.is.null",
                                                   "or": f"({cajas})", "order": "id"}, 20_000)
                for i, lat, lon in lote:
                    localidad = localidad_por_vecinos(lat, lon, cerca, radio)
                    if localidad:
                        resultado[i] = localidad
            quedan = [p for p in quedan if p[0] not in resultado]
        return resultado

    # ---------------- explorar: lugares de Overture (supabase/009_lugares.sql) ----------------

    def con_ficha_rapida(self):
        """¿Está ya supabase/012_ficha_rapida.sql? (se mira una vez): sin ella, todo funciona como antes."""
        if getattr(self, "_con_ficha", None) is None:
            try:
                self._rest("GET", "lugares", params={"select": "ficha_en", "limit": 1})
                self._con_ficha = True
            except ErrorSupabase:
                self._con_ficha = False
        return self._con_ficha

    def _columnas_lugar(self):
        return COLUMNAS_LUGAR + ("," + COLUMNAS_FICHA if self.con_ficha_rapida() else "")

    def buscar_lugares(self, texto="", cerca=None, radio_km=2.0, limite=200):
        """Lugares cuyo nombre lleva las palabras de `texto` (en ese orden) y/o dentro del cuadrado de
        `radio_km` alrededor de `cerca` (lat, lon). Sin ordenar por distancia: eso lo hace quien llama."""
        palabras = texto_busqueda(texto).split()
        if not palabras and not cerca:
            return []
        params = {"select": self._columnas_lugar(), "limit": limite, "order": "confianza.desc.nullslast",
                  "estado_analisis": "neq.cerrado"}
        if palabras:
            params["nombre_busqueda"] = "ilike.*" + "*".join(palabras) + "*"
        if cerca:
            a, b, c, d = caja_alrededor(cerca[0], cerca[1], radio_km)
            params["and"] = f"(lat.gte.{a:.6f},lat.lte.{b:.6f},lon.gte.{c:.6f},lon.lte.{d:.6f})"
        return self._paginado("lugares", {**params, "order": "confianza.desc.nullslast,id"}, limite)

    def _paginado(self, tabla, params, limite):
        """GET de hasta `limite` filas, de 1000 en 1000 (lo máximo que da Supabase por petición)."""
        filas = []
        while len(filas) < limite:
            pagina = min(1000, limite - len(filas))
            nuevas = self._rest("GET", tabla, params={**params, "limit": pagina, "offset": len(filas)})
            filas += nuevas
            if len(nuevas) < pagina:
                break
        return filas

    def _todo_en_paralelo(self, tabla, params, hilos=8):
        """GET de todas las filas, `hilos` páginas de 1000 a la vez (`params` con un "order" estable)."""
        filas, desde = [], 0
        with ThreadPoolExecutor(hilos) as grupo:
            while True:
                paginas = list(grupo.map(lambda o: self._rest("GET", tabla, params={**params, "limit": 1000, "offset": o}),
                                         range(desde, desde + hilos * 1000, 1000)))
                filas += [f for p in paginas for f in p]
                if any(len(p) < 1000 for p in paginas):
                    return filas
                desde += hilos * 1000

    def guardar_lugares(self, filas, tamano=1000):
        """Crea o actualiza lugares por id. Todas las filas de una llamada con las mismas columnas."""
        for lote in _lotes(filas, tamano):
            self._rest("POST", "lugares", params={"on_conflict": "id"}, json=lote,
                       prefer="resolution=merge-duplicates")

    def pedir_analisis(self, usuario, lugar_id):
        """Apunta que el usuario quiere ese sitio analizado y lo deja en la cola (si no estaba ya en ella o hecho)."""
        self._rest("POST", "solicitudes_analisis", params={"on_conflict": "lugar_id,usuario"},
                   prefer="resolution=ignore-duplicates", json={"lugar_id": lugar_id, "usuario": usuario})
        self._rest("PATCH", "lugares", params={"id": f"eq.{lugar_id}", "estado_analisis": "in.(sin_analizar,error)"},
                   json={"estado_analisis": "pendiente", "mensaje": None, "actualizado_en": _ahora()})

    def lugares_pendientes(self, limite=50):
        """Los que hay que analizar: primero los que más gente ha pedido y, a igualdad, los más antiguos."""
        lugares = self._rest("GET", "lugares", params={"estado_analisis": "eq.pendiente", "select": COLUMNAS_LUGAR,
                                                       "order": "actualizado_en.asc", "limit": limite})
        if not lugares:
            return []
        pedidas = self._rest("GET", "solicitudes_analisis", params={
            "lugar_id": f"in.{_filtro_in([l['id'] for l in lugares])}", "select": "lugar_id"})
        cuantos = Counter(p["lugar_id"] for p in pedidas)
        return sorted(lugares, key=lambda l: -cuantos[l["id"]])

    # ---------------- Explorar al día (supabase/010_lugares_al_dia.sql) ----------------

    def lugares_a_verificar(self, limite=60, dias=DIAS_ENTRE_VERIFICACIONES):
        """Los que toca mirar en Google Maps: los que aún no tienen ficha rápida y los comprobados hace más de
        `dias`; primero los más viejos."""
        hace = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
        if self.con_ficha_rapida():
            filtro, orden = f"(ficha_en.is.null,verificado_en.lt.{hace})", "ficha_en.asc.nullsfirst"
        else:
            filtro, orden = f"(verificado_en.is.null,verificado_en.lt.{hace})", "verificado_en.asc.nullsfirst"
        return self._rest("GET", "lugares", params={"select": "id,nombre,lat,lon", "estado_analisis": "neq.cerrado",
                                                    "limit": limite, "or": filtro, "order": orden})

    def quedan_sin_ficha(self):
        """¿Queda algún sitio abierto sin ficha rápida? (para encadenar la carga inicial en GitHub Actions)"""
        return self.con_ficha_rapida() and bool(self._rest("GET", "lugares", params={
            "select": "id", "ficha_en": "is.null", "estado_analisis": "neq.cerrado", "limit": 1}))

    def marcar_verificado(self, lugar_id, cerrado=False, ficha=None):
        """Apunta que se ha mirado en Google Maps; si ha cerrado, lo oculta. `ficha`: {nota_google, cocina_google,
        foto} leídos de su ficha (solo si es el mismo sitio)."""
        cambios = {"verificado_en": _ahora()}
        if self.con_ficha_rapida():
            cambios["ficha_en"] = cambios["verificado_en"]
            cambios.update(ficha or {})
        if cerrado:
            cambios.update(estado_analisis="cerrado", mensaje="Cerrado permanentemente según Google Maps")
        self._rest("PATCH", "lugares", params={"id": f"eq.{lugar_id}"}, json=cambios)

    def lugares_para_analizar(self, limite=1):
        """Los siguientes a analizar por adelantado: sin analizar y con ficha rápida, los mejor valorados primero,
        saltándose los que Google no da por sitio de comer (NO_COMIDA; Descubrir los sigue enseñando)."""
        return self._rest("GET", "lugares", params={
            "select": COLUMNAS_LUGAR, "estado_analisis": "eq.sin_analizar", "restaurante_id": "is.null",
            "nota_google": "not.is.null", "or": _filtro_comida(), "order": "nota_google.desc", "limit": limite})

    # ---------------- "Todos los restaurantes" por zona y espacio (supabase/012_ficha_rapida.sql) ----------------

    def restaurantes_cerca(self, lat, lon, radio_km, limite=3000):
        """(maestro, df_platos) de los restaurantes del catálogo dentro del cuadrado de `radio_km` alrededor."""
        a, b, c, d = caja_alrededor(lat, lon, radio_km)
        filas = self._paginado("restaurantes", {   # de 1000 en 1000: más por petición, Supabase no da
            "select": "id,datos,platos,imagen", "order": "id",
            "and": f"(lat.gte.{a:.6f},lat.lte.{b:.6f},lon.gte.{c:.6f},lon.lte.{d:.6f})"}, limite)
        filas = [f for f in filas if sitio_de_comer((f.get("datos") or {}).get(COL_CATEGORIA))]   # fuera abogados…
        return filas_a_dataframes([{"posicion": i, "restaurantes": f} for i, f in enumerate(filas)])

    def candidatos_cerca(self, lat, lon, radio_km):
        """Todos los sitios de comer del catálogo dentro del cuadrado, solo con lo que hace falta para filtrar por
        cocina y precio y ordenar por distancia (sin reseñas ni platos: con 25 min en coche son ~20.000)."""
        a, b, c, d = caja_alrededor(lat, lon, radio_km)
        filtro = {"select": 'id,lat,lon,cocina,c2:datos->>"Categoría 2ª (Jev)",v1:datos->>"% votos categoría (Jev)",'
                            'v2:datos->>"% votos 2ª (Jev)",tipo:datos->>"Tipo de cocina",precio:datos->>"Rango de precios"',
                  "order": "id", "and": f"(lat.gte.{a:.6f},lat.lte.{b:.6f},lon.gte.{c:.6f},lon.lte.{d:.6f})"}
        filas = self._todo_en_paralelo("restaurantes", filtro)
        df = pd.DataFrame([{
            "ID": f["id"], "Latitud": f["lat"], "Longitud": f["lon"], COL_CATEGORIA: cocina_canonica(f["cocina"]),
            "Categoría 2ª (Jev)": f["c2"], "% votos categoría (Jev)": pd.to_numeric(f["v1"], errors="coerce"),
            "% votos 2ª (Jev)": pd.to_numeric(f["v2"], errors="coerce"), "Tipo de cocina": f["tipo"],
            "Rango de precios": f["precio"]} for f in filas if sitio_de_comer(f["cocina"])],
            columns=["ID", "Latitud", "Longitud", COL_CATEGORIA, "Categoría 2ª (Jev)", "% votos categoría (Jev)",
                     "% votos 2ª (Jev)", "Tipo de cocina", "Rango de precios"])
        return df

    def fotos_predeterminadas(self, cuantas):
        """Fotos de la cinta para quien aún no tiene FOTOS_PORTADA_MIN propias: las primeras del catálogo
        (siempre las mismas)."""
        filas = self._rest("GET", "restaurantes", params={"select": "imagen", "imagen": "not.is.null",
                                                          "order": "id.asc", "limit": cuantas})
        return [f["imagen"] for f in filas]

    def cocinas_del_catalogo(self):
        """(cocinas distintas, nº de restaurantes) de todo el catálogo, sin bajarse sus datos."""
        filas = self._todo_en_paralelo("restaurantes", {"select": "cocina", "order": "id.asc"})
        # solo cocinas de verdad: sin "Abogado", "Bar"... (logica.cocina_canonica)
        return sorted({c for c in map(cocina_canonica, {f.get("cocina") for f in filas}) if c}), len(filas)

    def tamano(self):
        """{qué: bytes} de la base de datos, cada tabla y las fotos."""
        r = requests.post(f"{self.url}/rest/v1/rpc/tamano_bd", headers=self._cabeceras, json={}, timeout=TIMEOUT_S)
        if not r.ok:
            raise ErrorSupabase(f"tamano_bd: {r.status_code} {r.text[:200]}")
        return {f["que"]: f["bytes"] for f in r.json()}

    def avisar_cerrado(self, lugar_id):
        """Un usuario avisa de que ha cerrado: deja de salir en Explorar para todos."""
        self._rest("PATCH", "lugares", params={"id": f"eq.{lugar_id}"},
                   json={"estado_analisis": "cerrado", "mensaje": "Avisado por un usuario", "actualizado_en": _ahora()})

    def cerrar_lugares(self, ids, mensaje):
        """Marca como cerrados esos lugares (los que existan); para el importador."""
        for lote in _lotes(sorted(ids)):
            self._rest("PATCH", "lugares", params={"id": f"in.{_filtro_in(lote)}"},
                       json={"estado_analisis": "cerrado", "mensaje": mensaje, "actualizado_en": _ahora()})

    def estados_de_lugares_en(self, caja):
        """{id: estado_analisis} de todos los lugares dentro de la caja (oeste, sur, este, norte)."""
        oeste, sur, este, norte = caja
        estados, desde = {}, 0
        while True:   # PostgREST devuelve como mucho 1000 filas por petición
            lote = self._rest("GET", "lugares", params={
                "select": "id,estado_analisis", "order": "id.asc", "limit": 1000, "offset": desde,
                "and": f"(lat.gte.{sur},lat.lte.{norte},lon.gte.{oeste},lon.lte.{este})"})
            estados.update({f["id"]: f["estado_analisis"] for f in lote})
            if len(lote) < 1000:
                return estados
            desde += 1000

    def lugar_por_id(self, lugar_id):
        filas = self._rest("GET", "lugares", params={"id": f"eq.{lugar_id}", "select": COLUMNAS_LUGAR})
        return filas[0] if filas else None

    def rescatar_interrumpidos(self):
        """Vuelve a "pendiente" lo que se quedó en "procesando" (el ordenador se apagó a medias). Devuelve cuántos."""
        cambios = {"mensaje": "interrumpido; se volverá a intentar", "actualizado_en": _ahora()}
        listas = self._rest("PATCH", "listas", params={"estado": "eq.procesando"}, json={"estado": "pendiente", **cambios},
                            prefer="return=representation")
        lugares = self._rest("PATCH", "lugares", params={"estado_analisis": "eq.procesando"},
                             json={"estado_analisis": "pendiente", **cambios}, prefer="return=representation")
        return len(listas or []) + len(lugares or [])

    def marcar_lugar(self, lugar_id, estado, restaurante_id=None, mensaje=None):
        cambios = {"estado_analisis": estado, "mensaje": mensaje, "actualizado_en": _ahora()}
        if restaurante_id is not None:
            cambios["restaurante_id"] = int(restaurante_id)
        self._rest("PATCH", "lugares", params={"id": f"eq.{lugar_id}"}, json=cambios)

    # ---------------- fotos ----------------

    def subir_foto(self, archivo, contenido):
        """Foto de restaurante o sitio: a R2 si está configurado; si no, a Supabase Storage."""
        if not self.r2:
            return self._subir_a_supabase(archivo, contenido)
        try:
            self._cliente_r2().put_object(Bucket=self.r2["bucket"], Key=archivo, Body=contenido,
                                          ContentType="image/jpeg", CacheControl="public, max-age=604800")
        except Exception as e:   # botocore lanza varios tipos (red, credenciales, bucket)
            raise ErrorSupabase(f"subir foto {archivo} a R2: {type(e).__name__}: {str(e)[:200]}") from e

    def _cliente_r2(self):
        if self._s3 is None:
            import boto3   # solo en obtener_datos/requirements.txt: la app no sube a R2
            self._s3 = boto3.client("s3", endpoint_url=f"https://{self.r2['cuenta']}.r2.cloudflarestorage.com",
                                    aws_access_key_id=self.r2["clave_id"],
                                    aws_secret_access_key=self.r2["clave_secreta"], region_name="auto")
        return self._s3

    def fotos_en_r2(self):
        """Nombres de todos los archivos que ya hay en el bucket de R2."""
        nombres = set()
        for pagina in self._cliente_r2().get_paginator("list_objects_v2").paginate(Bucket=self.r2["bucket"]):
            nombres.update(o["Key"] for o in pagina.get("Contents", []))
        return nombres

    def _subir_a_supabase(self, archivo, contenido):
        r = requests.post(f"{self.url}/storage/v1/object/{BUCKET_FOTOS}/{urllib.parse.quote(archivo)}",
                          data=contenido, timeout=TIMEOUT_S,
                          headers={**self._cabeceras, "Content-Type": "image/jpeg", "x-upsert": "true"})
        if not r.ok:
            raise ErrorSupabase(f"subir foto {archivo}: {r.status_code} {r.text[:200]}")

    def subir_foto_perfil(self, usuario, nombre, contenido, anterior=None):
        """Sube una foto propia (ya preparada aquí: cuadrada, pequeña y sin metadatos) y la pone en el perfil.
        El nombre del archivo es aleatorio; si había otra propia, se borra. Devuelve la URL."""
        archivo = f"perfiles/{uuid.uuid4().hex}.jpg"
        self._subir_a_supabase(archivo, preparar_foto_perfil(contenido))
        url = url_foto(self.url, archivo)
        self.guardar_foto(usuario, nombre, url)
        self._borrar_foto_propia(anterior)
        return url

    def quitar_foto_perfil(self, usuario, nombre, anterior=None):
        """Sin foto propia: se ve la de Google (si entra con Google) o la inicial."""
        self._rest("POST", "perfiles", params={"on_conflict": "usuario"}, prefer="resolution=merge-duplicates",
                   json={"usuario": usuario, "nombre": nombre, "foto": None, "actualizado_en": _ahora()})
        self._borrar_foto_propia(anterior)

    def _borrar_foto_propia(self, url):
        if not es_foto_propia(url):
            return
        archivo = url.split(f"/public/{BUCKET_FOTOS}/", 1)[1]
        try:
            requests.delete(f"{self.url}/storage/v1/object/{BUCKET_FOTOS}/{archivo}", headers=self._cabeceras,
                            timeout=TIMEOUT_S)
        except requests.RequestException:
            pass   # solo queda un archivo sin usar en el almacenamiento: no merece fallar por eso

    def url_foto(self, archivo):
        if self.fotos_url and archivo:
            return f"{self.fotos_url}/{urllib.parse.quote(archivo)}"
        return url_foto(self.url, archivo)

    def fotos_en_storage(self, carpeta=""):
        """[{name, size}] de las fotos de esa carpeta del almacenamiento (sin entrar en subcarpetas)."""
        fotos, desde = [], 0
        while True:
            r = requests.post(f"{self.url}/storage/v1/object/list/{BUCKET_FOTOS}", headers=self._cabeceras,
                              json={"prefix": carpeta, "limit": 1000, "offset": desde}, timeout=TIMEOUT_S)
            if not r.ok:
                raise ErrorSupabase(f"listar fotos: {r.status_code} {r.text[:200]}")
            filas = r.json()
            fotos += [{"name": carpeta + f["name"], "size": (f.get("metadata") or {}).get("size", 0)}
                      for f in filas if f.get("id")]   # sin id = subcarpeta
            if len(filas) < 1000:
                return fotos
            desde += 1000
