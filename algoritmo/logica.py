"""
Lógica de recomendación, sin Streamlit ni red: filtros estrictos, puntuación y orden.
Se puede importar y probar sola (tests/test_logica.py).
"""

import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

import pandas as pd

PESO_PRECIO = 0.15
PESO_COCINA = 0.30
PESO_PLATO = 0.20
PESO_CALIDAD = 0.30
PESO_NUM_RESENAS = 0.05
ORDEN_PUNTUACION = "Mejor valorados"
ORDEN_CERCANOS = "Más cerca"
ORDEN_RESENAS = "Más reseñas"   # solo en "Mi lista"
ORDEN_NOMBRE = "Nombre"
ORDEN_RECIENTES = "Recientes"   # solo en tu lista: los últimos que añadiste primero (los sin fecha, al final)
COL_ANADIDO = "Añadido a tu lista"   # ISO con zona (lista_restaurantes.anadido_en, supabase/016); vacío si no se sabe
PRESUPUESTO_SIN_LIMITE = 100   # el máximo del slider de presupuesto significa "sin tope"
# Categoría de cocina calculada con Jev (columnas que trae clasificacion_jev.xlsx).
COL_CATEGORIA = "Categoría (Jev)"
COL_CATEGORIA_2 = "Categoría 2ª (Jev)"
COL_VOTOS_1 = "% votos categoría (Jev)"
COL_VOTOS_2 = "% votos 2ª (Jev)"
SCORE_COCINA_SECUNDARIA = 0.6    # el restaurante tiene la cocina elegida como segunda categoría
SCORE_COCINA_DESCONOCIDA = 0.3   # Jev no pudo clasificarlo (pocas reseñas informativas): ni sí ni no
VOTOS_MIN_SECUNDARIA = 0.25      # la segunda categoría solo cuenta si tiene al menos este % de los votos


def parsear_rango_precio(texto):
    if not isinstance(texto, str) or not texto.strip():
        return None, None
    numeros = [int(n) for n in re.findall(r"\d+", texto)]
    if len(numeros) >= 2:
        return min(numeros), max(numeros)
    if len(numeros) == 1:
        if "más" in texto.lower() or "+" in texto:
            return numeros[0], None
        return None, numeros[0]
    return None, None


def solapamiento(min1, max1, min2, max2):
    if min1 is None and max1 is None:
        return 0.5
    if min2 is None and max2 is None:
        return 0.5
    lo1 = min1 if min1 is not None else 0
    hi1 = max1 if max1 is not None else float("inf")
    lo2 = min2 if min2 is not None else 0
    hi2 = max2 if max2 is not None else float("inf")
    inicio_solape = max(lo1, lo2)
    fin_solape = min(hi1, hi2)
    solape = max(0, fin_solape - inicio_solape)
    ancho_union = max(hi1, hi2) - min(lo1, lo2)
    if ancho_union in (0, float("inf")):
        return 1.0 if solape > 0 else 0.0
    return min(1.0, solape / ancho_union)


def puntuacion_plato(id_restaurante, plato_deseado, df_platos):
    if not plato_deseado:
        return 0.0
    if df_platos.empty or "ID_Restaurante" not in df_platos.columns:
        return 0.0
    menciones = df_platos[
        (df_platos["ID_Restaurante"] == id_restaurante) &
        # regex=False: el plato lo escribe el usuario ("(" rompería la búsqueda; "(a+)+$" la colgaría)
        (df_platos["Plato"].astype(str).str.contains(plato_deseado, case=False, na=False, regex=False))
    ]
    if menciones.empty:
        return 0.0
    buenas = (menciones["Sentimiento"] == "Buena").sum()
    malas = (menciones["Sentimiento"] == "Mala").sum()
    total = len(menciones)
    ratio_positivo = buenas / total if total else 0
    bonus_volumen = min(0.2, 0.05 * total)
    return min(1.0, ratio_positivo + bonus_volumen) if buenas >= malas else max(0.0, ratio_positivo - 0.2)


def calcular_score_calidad(fila):
    score_estrellas = (fila["Puntuación"] or 0) / 5.0
    buenas = fila.get("Reseñas buenas", 0)
    malas = fila.get("Reseñas malas", 0)
    neutras = fila.get("Reseñas neutras", 0)
    buenas = 0 if pd.isna(buenas) else buenas
    malas = 0 if pd.isna(malas) else malas
    neutras = 0 if pd.isna(neutras) else neutras
    total_analizadas = buenas + malas + neutras
    if total_analizadas > 0:
        proporcion_buenas = buenas / total_analizadas
        return 0.6 * score_estrellas + 0.4 * proporcion_buenas
    return score_estrellas


def tiene_categorias_jev(maestro):
    """¿Trae el maestro la categoría de cocina de Jev? Si no (maestro antiguo), se usa la de Google."""
    return COL_CATEGORIA in maestro.columns and maestro[COL_CATEGORIA].notna().any()


def _sin_tildes(texto):
    if not isinstance(texto, str):
        return ""
    return "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
_STOPWORDS_COCINA = {"y", "de", "del", "la", "el", "las", "los", "otras", "otra"}
_RAIZ_MIN = 5   # comparamos por raíz de palabra: "arroces"/"arrocería" o "vegana"/"vegano"
                # no coinciden letra por letra, pero sus 5 primeras letras sí


def _palabras_significativas(texto):
    """Raíces de las palabras de 4+ letras de `texto`, sin tildes ni conectores ('y', 'de',
    'otras'...). Se usa para comparar una etiqueta de Jev tipo "Asiática (otras)" contra el
    texto libre de Google: comparar la frase completa casi nunca coincide, y comparar palabra
    a palabra tampoco (género/número distintos), así que se compara por raíz."""
    palabras = [p for p in re.findall(r"[a-z]+", _sin_tildes(texto)) if len(p) >= 4 and p not in _STOPWORDS_COCINA]
    return [p[:_RAIZ_MIN] for p in palabras]


def _coincide_con_google(etiqueta_elegida, texto_google):
    palabras = _palabras_significativas(etiqueta_elegida)
    if not palabras:
        return False
    texto_norm = _sin_tildes(texto_google)
    return any(p in texto_norm for p in palabras)


def puntuacion_cocina(fila, cocina_elegida, con_jev):
    """
    Encaje (0-1) entre la cocina elegida y la del restaurante.
    Con categorías de Jev: 1 si es su categoría principal (o hay empate con la segunda), 0.6 si es
    la segunda con peso suficiente, 0 si tiene otra cocina, y 0.3 si Jev no pudo clasificarlo
    (salvo que la etiqueta de Google contenga esa cocina, que cuenta como 1).
    Sin categorías de Jev (maestro antiguo): coincidencia de texto con el tipo de Google, como antes.
    """
    if not cocina_elegida:
        return 0.5
    if not con_jev:
        return 1.0 if cocina_elegida.lower() in str(fila["Tipo de cocina"]).lower() else 0.0

    principal = fila.get(COL_CATEGORIA)
    if isinstance(principal, str) and principal.strip():
        if principal == cocina_elegida:
            return 1.0
        if fila.get(COL_CATEGORIA_2) == cocina_elegida:
            v1, v2 = fila.get(COL_VOTOS_1), fila.get(COL_VOTOS_2)
            if pd.notna(v1) and pd.notna(v2) and v2 >= v1:
                return 1.0                     # empate: la "segunda" es tan buena como la principal
            if pd.notna(v2) and v2 >= VOTOS_MIN_SECUNDARIA:
                return SCORE_COCINA_SECUNDARIA
        return 0.0

    return 1.0 if _coincide_con_google(cocina_elegida, fila.get("Tipo de cocina")) else SCORE_COCINA_DESCONOCIDA


def encaja_precio(texto, presupuesto_min, presupuesto_max):
    min_r, max_r = parsear_rango_precio(texto)
    # ponytail: sin precio conocido no se puede descartar, se deja pasar
    return (min_r is None and max_r is None) or solapamiento(min_r, max_r, presupuesto_min, presupuesto_max) > 0


def cerrados(df):
    """Máscara de los restaurantes que Google da por cerrados (temporal o permanentemente)."""
    if "Estado" not in df.columns:
        return pd.Series(False, index=df.index)
    return df["Estado"].fillna("").astype(str).str.contains("cerrado", case=False)


def filtrar_lista(maestro, df_platos, texto="", cocinas=(), presupuesto_min=0, presupuesto_max=None,
                  nota_min=0.0, plato="", ocultar_cerrados=False, orden=ORDEN_PUNTUACION, anadido_entre=()):
    """Pestaña "Mi lista": los restaurantes de la lista que cumplen los filtros (los mismos criterios
    estrictos que el buscador, sin tiempos de viaje), ordenados. `anadido_entre`: (desde, hasta) en fechas de
    Madrid, ambas incluidas (o solo (desde,)); los que no tienen fecha de adición no pasan."""
    df = maestro
    if df.empty:
        return df
    if texto.strip():
        df = df[df["Nombre"].map(_sin_tildes).str.contains(re.escape(_sin_tildes(texto.strip())))]
    if cocinas and not df.empty:
        con_jev = tiene_categorias_jev(maestro)
        df = df[df.apply(lambda f: any(puntuacion_cocina(f, c, con_jev) >= SCORE_COCINA_SECUNDARIA for c in cocinas),
                         axis=1).astype(bool)]
    df = df[df["Rango de precios"].apply(encaja_precio, args=(presupuesto_min, presupuesto_max)).astype(bool)]
    if nota_min:
        df = df[df["Puntuación"].fillna(0) >= nota_min]
    if plato.strip():
        df = df[df["ID"].apply(lambda i: puntuacion_plato(i, plato.strip(), df_platos) > 0).astype(bool)]
    if ocultar_cerrados:
        df = df[~cerrados(df)]
    if anadido_entre and not df.empty:
        dias = fecha_anadido(df)
        df = df[(dias >= pd.Timestamp(anadido_entre[0])) & (dias <= pd.Timestamp(anadido_entre[-1]))]
    if orden == ORDEN_NOMBRE:
        return df.sort_values("Nombre", key=lambda s: s.map(_sin_tildes))
    if orden == ORDEN_RECIENTES:
        momento = pd.to_datetime(df[COL_ANADIDO] if COL_ANADIDO in df.columns else pd.Series(None, index=df.index),
                                 utc=True, errors="coerce")
        return df.loc[momento.sort_values(ascending=False, na_position="last", kind="stable").index]
    if orden == ORDEN_RESENAS:
        return df.sort_values(["Nº Reseñas", "Puntuación"], ascending=False)
    return df.sort_values(["Puntuación", "Nº Reseñas"], ascending=False)


def fecha_anadido(df):
    """Día (de Madrid, a las 00:00 sin zona) en que entró cada restaurante en tu lista; NaT si no se sabe."""
    fechas = df[COL_ANADIDO] if COL_ANADIDO in df.columns else pd.Series(None, index=df.index, dtype=object)
    return (pd.to_datetime(fechas, utc=True, errors="coerce").dt.tz_convert("Europe/Madrid")
            .dt.tz_localize(None).dt.normalize())


# Jev a veces apunta como "plato" el tipo de cocina ("india", "peruana"...): en Inicio quedaría
# "¿Te apetece india?". ponytail: lista a mano; si salen otros, añadirlos aquí.
NO_SON_PLATOS = {"argentina", "china", "coreana", "española", "francesa", "georgiana", "griega", "india",
                 "italiana", "izakaya", "japonesa", "libanesa", "marisquería", "mexicana", "peruana",
                 "tailandesa", "turca", "vietnamita"}


def sugerencia_plato(maestro, df_platos, rng, evitar=None, minimo=2):
    """Inicio: un plato al azar entre los que las reseñas elogian (al menos `minimo` menciones
    buenas en un mismo sitio abierto) y el sitio donde más lo elogian. Devuelve
    (plato, ID del restaurante, nº de menciones buenas) o None si no hay ninguno."""
    if maestro.empty or df_platos.empty or "ID_Restaurante" not in df_platos.columns:
        return None
    abiertos = maestro[~cerrados(maestro)]
    buenas = df_platos[(df_platos["Sentimiento"] == "Buena") & df_platos["ID_Restaurante"].isin(abiertos["ID"])]
    conteo = buenas.dropna(subset=["Plato"]).groupby(["Plato", "ID_Restaurante"]).size().reset_index(name="n")
    conteo = conteo[(conteo["n"] >= minimo) & ~conteo["Plato"].str.lower().isin(NO_SON_PLATOS)]
    platos = sorted(set(conteo["Plato"]) - {evitar}) or sorted(set(conteo["Plato"]))
    if not platos:
        return None
    plato = rng.choice(platos)
    candidatos = conteo[conteo["Plato"] == plato].merge(
        abiertos[["ID", "Puntuación"]], left_on="ID_Restaurante", right_on="ID")
    mejor = candidatos.sort_values(["n", "Puntuación"], ascending=False).iloc[0]
    return plato, int(mejor["ID"]), int(mejor["n"])


def estadisticas_lista(maestro, num_cocinas=6):
    """Perfil: resumen de la lista (nº de sitios, nota media, precio medio y cocinas más repetidas)."""
    if maestro.empty:
        return None
    columna = COL_CATEGORIA if tiene_categorias_jev(maestro) else "Tipo de cocina"
    rangos = [parsear_rango_precio(t) for t in maestro["Rango de precios"]]
    medios = [(lo + hi) / 2 for lo, hi in rangos if lo is not None and hi is not None]
    nota = maestro["Puntuación"].mean()
    return {
        "total": len(maestro),
        "nota_media": None if pd.isna(nota) else float(nota),
        "precio_medio": sum(medios) / len(medios) if medios else None,
        "cocinas": maestro[columna].dropna().value_counts().head(num_cocinas),
    }


def cumplen_filtros(df, df_platos, r, con_jev):
    """Las filas que cumplen lo que no depende del tiempo (cocina, precio y plato). Estrictos: si no hay, no se
    rellena con otros."""
    if df.empty:
        return df
    if r["cocina"]:   # cocina principal o segunda con peso; fuera los de otra cocina y los no clasificados
        df = df[df.apply(lambda f: puntuacion_cocina(f, r["cocina"], con_jev) >= SCORE_COCINA_SECUNDARIA,
                         axis=1).astype(bool)]
    df = df[df["Rango de precios"].apply(encaja_precio, args=(r["presupuesto_min"], r["presupuesto_max"])).astype(bool)]
    if r["plato_deseado"] and not df.empty:
        df = df[df["ID"].apply(lambda i: puntuacion_plato(i, r["plato_deseado"], df_platos) > 0).astype(bool)]
    return df


def filtrar_y_puntuar(maestro, df_platos, r, minutos):
    """`minutos`: tiempo hasta cada restaurante (misma posición que `maestro`, None si no se
    sabe), calculado por servicios.obtener_minutos_*. Devuelve solo los que cumplen todo lo
    pedido, con su columna Score; sin ordenar (eso lo hace ordenar_resultados)."""
    df = maestro.copy()
    df["Tiempo desplazamiento (min)"] = minutos

    df = df[df["Tiempo desplazamiento (min)"].notna() & (df["Tiempo desplazamiento (min)"] <= r["tiempo_maximo_min"])]
    df = cumplen_filtros(df, df_platos, r, tiene_categorias_jev(maestro))
    if df.empty:
        return df

    max_resenas = maestro["Nº Reseñas"].max() or 1
    con_jev = tiene_categorias_jev(maestro)

    # Sin plato concreto, puntuacion_plato() da 0.0 a todos por igual (no discrimina nada), así
    # que ese 20% de PESO_PLATO se perdería sin más. En ese caso lo pasamos a la cocina, que pasa
    # de 0.30 a 0.50; los pesos siguen sumando 1.0 en los dos casos.
    if r["plato_deseado"]:
        peso_cocina_efectivo, peso_plato_efectivo = PESO_COCINA, PESO_PLATO
    else:
        peso_cocina_efectivo, peso_plato_efectivo = PESO_COCINA + PESO_PLATO, 0.0

    def puntuar_fila(fila):
        min_r, max_r = parsear_rango_precio(fila["Rango de precios"])
        score_precio = solapamiento(min_r, max_r, r["presupuesto_min"], r["presupuesto_max"])

        score_cocina = puntuacion_cocina(fila, r["cocina"], con_jev)

        score_plato = puntuacion_plato(fila["ID"], r["plato_deseado"], df_platos)
        score_calidad = calcular_score_calidad(fila)
        num_resenas = fila["Nº Reseñas"] if not pd.isna(fila["Nº Reseñas"]) else 0
        score_resenas = min(1.0, num_resenas / max_resenas)

        return (
            PESO_PRECIO * score_precio + peso_cocina_efectivo * score_cocina + peso_plato_efectivo * score_plato +
            PESO_CALIDAD * score_calidad + PESO_NUM_RESENAS * score_resenas
        )

    df["Score"] = df.apply(puntuar_fila, axis=1)
    return df


def radio_busqueda_km(modo_transporte, minutos):
    """Hasta dónde se puede llegar en ese tiempo, con margen: en coche ~1 km por minuto y andando ~0,1."""
    return max(1.0, minutos * (1.0 if modo_transporte == "En coche" else 0.1) * 1.3)


# Cuántos restaurantes (los más cercanos en línea recta que cumplen cocina y precio) se miden con OSRM/ORS:
# cada 100 son ~1,5 s en coche y cada 50 ~3 s andando; con más, el móvil se cansa de esperar.
# ponytail: con 25 min en coche hay ~20.000 sitios en el radio; si quedan fuera mejores más lejanos, subirlo.
MAX_CANDIDATOS = {"En coche": 300, "A pie": 150}
KMH_ANDANDO_MAX = 6   # nadie llega andando más lejos que esto en línea recta: los demás ni se miden


def mas_cercanos(df, lat, lon, modo_transporte, minutos):
    """IDs de los MAX_CANDIDATOS de `df` (con Latitud/Longitud) más cerca de (lat, lon) en línea recta."""
    con_sitio = df.dropna(subset=["Latitud", "Longitud"])
    la, lo = con_sitio["Latitud"].astype(float).map(math.radians), con_sitio["Longitud"].astype(float).map(math.radians)
    a = ((la - math.radians(lat)) / 2).map(math.sin) ** 2 + \
        math.cos(math.radians(lat)) * la.map(math.cos) * ((lo - math.radians(lon)) / 2).map(math.sin) ** 2
    km = 2 * 6371.0 * a.map(math.sqrt).map(math.asin)
    if modo_transporte != "En coche":
        km = km[km / KMH_ANDANDO_MAX * 60 <= minutos]
    return [int(i) for i in con_sitio.loc[km.sort_values(kind="stable").index, "ID"].head(MAX_CANDIDATOS[modo_transporte])]


# Las cocinas que puede dar Jev (ETIQUETAS_CATEGORIA de clasificar_restaurantes_jev.py, sin tocar su HUELLA).
COCINAS = ("Española", "Tapas y raciones", "Arroces y mediterránea", "Carnes y parrilla", "Pescados y mariscos",
           "Italiana", "Japonesa", "Asiática (otras)", "Mexicana", "Latinoamericana", "Oriente Medio", "Americana",
           "Europea (otras)", "Vegetariana y vegana", "Repostería y cafetería", "Fusión y de autor")
# Cuando Jev no pudo clasificar un sitio, se guardó la categoría de Google tal cual ("Hamburguesería", "Abogado"...).
# Se traduce a una de COCINAS por raíces (sin tildes, en orden: gana la primera); lo que no es una cocina, a None.
_NO_ES_RESTAURANTE = re.compile(r"tienda|mayorista|fabrica|envase|impresora|tostadero|mercado|comercio|supermercado")
_RAICES_COCINA = (
    ("Fusión y de autor", ("fusion", "autor", "alta cocina", "eclectica")),
    ("Japonesa", ("japon", "sushi", "ramen", "izakaya")),
    ("Asiática (otras)", ("asiat", "chin", "中餐", "亚洲", "tailand", "vietnam", "corea", "india", "indio", "cha chaan")),
    ("Mexicana", ("mexic", "tex-mex")),
    ("Latinoamericana", ("latino", "peru", "argentin", "venezol", "colombi", "ecuator", "paraguay", "brasil", "cuban")),
    ("Oriente Medio", ("oriente", "turc", "liban", "grieg", "kebab", "halal", "arabe", "shawarma")),
    ("Italiana", ("italia", "pizz", "pasta")),
    ("Americana", ("american", "hamburgues", "diner", "pancake")),
    ("Pescados y mariscos", ("marisc", "marisq", "pescad")),
    ("Carnes y parrilla", ("parrilla", "brasa", "carnes", "asador")),
    ("Arroces y mediterránea", ("arroc", "mediterr")),
    ("Vegetariana y vegana", ("vegetar", "vegan")),
    ("Repostería y cafetería", ("reposter", "cafeteria", "pasteler", "panader", "brunch", "desayun", "churrer",
                                "helader", "postre", "bufe de dulces", "puesto de cafe")),
    ("Tapas y raciones", ("tapas", "raciones", "taberna", "gastrobar")),
    ("Española", ("espanol", "castellan", "gallego", "cantabr", "asturian", "vasc", "andaluz", "jamoner")),
    ("Europea (otras)", ("europe", "frances", "portugues", "aleman", "britan")),
)
# Sitios de comer o beber sin cocina concreta ("Bar", "Restaurante"): salen con «Cualquiera», no al elegir cocina.
_SITIO_DE_COMER = re.compile(r"\b(restaurantes?|bar|pub|taberna|cervecer\w*|bodega|vinoteca|comida|snack|"
                             r"cocteler\w*|lounge|meson|teteria|cafe|bocadillos|bocateria|pollos?|polleria)\b|餐")


def cocina_canonica(texto):
    """La cocina de COCINAS que corresponde a esa categoría (de Jev o de Google), o None si no es una cocina."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    if texto in COCINAS:
        return texto
    limpio = _sin_tildes(texto) + "".join(c for c in texto if ord(c) > 0x2e80)   # _sin_tildes se come el chino
    if _NO_ES_RESTAURANTE.search(limpio) and "kebab" not in limpio:
        return None
    return next((cocina for cocina, raices in _RAICES_COCINA if any(r in limpio for r in raices)), None)


def sitio_de_comer(texto):
    """¿Es de comer un sitio con esa categoría? Sin categoría no se sabe: sí (Jev no pudo clasificarlo)."""
    if not isinstance(texto, str) or not texto.strip():
        return True
    limpio = _sin_tildes(texto) + "".join(c for c in texto if ord(c) > 0x2e80)
    if cocina_canonica(texto) is not None:
        return True
    return not _NO_ES_RESTAURANTE.search(limpio) and bool(_SITIO_DE_COMER.search(limpio))


def resumen_mencion_plato(id_restaurante, plato_deseado, df_platos):
    if df_platos.empty or "ID_Restaurante" not in df_platos.columns:
        return "(Sin datos de reseñas analizadas)"
    menciones = df_platos[
        (df_platos["ID_Restaurante"] == id_restaurante) &
        (df_platos["Plato"].astype(str).str.contains(plato_deseado, case=False, na=False, regex=False))
    ]
    if menciones.empty:
        return "No se menciona explícitamente en las reseñas analizadas"
    partes = [f"{n} {texto}" for texto, n in (("bien", (menciones["Sentimiento"] == "Buena").sum()),
                                               ("mal", (menciones["Sentimiento"] == "Mala").sum()),
                                               ("neutra", (menciones["Sentimiento"] == "Neutra").sum())) if n]
    return f"Mencionado {len(menciones)} veces en reseñas ({', '.join(partes)})"


def ordenar_resultados(df, orden):
    """El orden se elige ya en la vista de resultados: cambiarlo no repite la búsqueda."""
    if orden == ORDEN_CERCANOS:
        return df.sort_values(["Tiempo desplazamiento (min)", "Score"], ascending=[True, False])
    return df.sort_values("Score", ascending=False)



def hace_cuanto(fecha_iso, ahora):
    """"hoy", "ayer", "hace 3 días" o la fecha (12/10) si hace más de una semana. `ahora` con zona horaria."""
    dias = (ahora.date() - datetime.fromisoformat(fecha_iso).astimezone(ahora.tzinfo).date()).days
    if dias <= 0:
        return "hoy"
    if dias == 1:
        return "ayer"
    if dias < 7:
        return f"hace {dias} días"
    return datetime.fromisoformat(fecha_iso).astimezone(ahora.tzinfo).strftime("%d/%m")


def mejores_visitas(visitas, n=5, rng=None, solo_ultimos=False):
    """Descubrir: los `n` restaurantes mejor valorados por los usuarios ("Nota visita", la de "He ido", no la de
    Google), cada uno una sola vez y con su mejor valoración; los empates, al azar (`rng`: semilla o Generator).
    `solo_ultimos`: antes de ordenar, se queda con los `n` últimos restaurantes a los que se ha ido."""
    df = visitas.dropna(subset=["Nota visita"]) if not visitas.empty else visitas
    if df.empty:
        return df
    if solo_ultimos:
        fechas = pd.to_datetime(df["Fecha visita"], utc=True, format="ISO8601")
        ultimos = df.assign(_f=fechas).sort_values("_f", ascending=False)["ID"].drop_duplicates().head(n)
        df = df[df["ID"].isin(ultimos)]
    df = df.sample(frac=1, random_state=rng)   # barajar antes de un orden estable = empates al azar
    return df.sort_values("Nota visita", ascending=False, kind="stable").drop_duplicates("ID").head(n)


HORA_CAMBIO_SEMANA = 3   # "Lo mejor de la semana" cambia los lunes a las 3:00


def semana_cerrada(ahora):
    """(desde, hasta) de la última semana completa: del lunes a las 3:00 al lunes siguiente a la misma hora
    (en la zona horaria de `ahora`). Durante toda la semana siguiente devuelve lo mismo."""
    hasta = (ahora - timedelta(days=ahora.weekday())).replace(hour=HORA_CAMBIO_SEMANA, minute=0, second=0, microsecond=0)
    if hasta > ahora:   # lunes antes de las 3:00: aún vale la semana anterior
        hasta -= timedelta(days=7)
    return hasta - timedelta(days=7), hasta


def _columna_cocina(maestro):
    return COL_CATEGORIA if tiene_categorias_jev(maestro) else "Tipo de cocina"


def cocina_favorita(maestro):
    """La cocina que más se repite en una lista, o None."""
    if maestro.empty or _columna_cocina(maestro) not in maestro.columns:
        return None
    cocinas = maestro[_columna_cocina(maestro)].dropna()
    return cocinas.value_counts().index[0] if not cocinas.empty else None


def en_comun(maestro_a, maestro_b):
    """IDs de los restaurantes que están en las dos listas."""
    if maestro_a.empty or maestro_b.empty:
        return set()
    return set(maestro_a["ID"]) & set(maestro_b["ID"])


PESO_NOTAS_COMPATIBILIDAD = 0.4   # el resto, lo parecidas que son vuestras cocinas
MIN_NOTAS_EN_COMUN = 2            # con menos sitios valorados por los dos, solo cuentan las cocinas


def compatibilidad(maestro_a, maestro_b, notas_a, notas_b):
    """% (0-100) de gustos en común entre dos personas, o None si alguna no tiene lista.
    Cocinas: lo parecidas que son las proporciones de cada cocina en sus listas (similitud del coseno).
    Notas (`notas_*`: {id restaurante: nota de "He ido"}): si han valorado al menos 2 sitios en común,
    1 - diferencia media / 4,5, y cuenta un 40 %."""
    if maestro_a.empty or maestro_b.empty:
        return None
    va = maestro_a[_columna_cocina(maestro_a)].dropna().value_counts()
    vb = maestro_b[_columna_cocina(maestro_b)].dropna().value_counts()
    norma = (sum(v * v for v in va) ** 0.5) * (sum(v * v for v in vb) ** 0.5)
    cocinas = sum(va.get(c, 0) * vb.get(c, 0) for c in set(va.index) | set(vb.index)) / norma if norma else 0.0
    comunes = [i for i in set(notas_a) & set(notas_b) if notas_a[i] is not None and notas_b[i] is not None]
    if len(comunes) < MIN_NOTAS_EN_COMUN:
        return round(100 * cocinas)
    notas = 1 - sum(abs(notas_a[i] - notas_b[i]) for i in comunes) / len(comunes) / 4.5
    return round(100 * ((1 - PESO_NOTAS_COMPATIBILIDAD) * cocinas + PESO_NOTAS_COMPATIBILIDAD * notas))


def sugerir_personas(usuario, amigos, conocidos, amistades_de_amigos, cercanos, limite=6):
    """"Te recomendamos ir a cenar con": amigos de tus amigos y gente de tu zona que no conoces todavía.
    `amigos`: tus amigos; `conocidos`: todos con los que ya tienes relación (amigos y solicitudes);
    `amistades_de_amigos`: amistades aceptadas [{solicitante, destinatario}] de tus amigos; `cercanos`: gente de tu
    zona, de más cerca a más lejos. Devuelve [{usuario, comunes (amigos en común), cerca}]: primero quien tiene
    más amigos en común (y, a igualdad, quien además vive cerca); luego, la gente de tu zona por cercanía."""
    fuera = set(conocidos) | {usuario}
    comunes = {}
    for f in amistades_de_amigos:
        for amigo, otro in ((f["solicitante"], f["destinatario"]), (f["destinatario"], f["solicitante"])):
            if amigo in amigos and otro not in fuera and otro not in amigos:
                comunes.setdefault(otro, set()).add(amigo)
    cerca = {u: i for i, u in enumerate(dict.fromkeys(cercanos)) if u not in fuera}
    candidatos = set(comunes) | set(cerca)
    orden = sorted(candidatos, key=lambda u: (-len(comunes.get(u, ())), u not in cerca, cerca.get(u, 0), u))
    return [{"usuario": u, "comunes": sorted(comunes.get(u, ())), "cerca": u in cerca} for u in orden[:limite]]


def insertar_en_orden(ids, nuevo, posicion):
    """`ids` en orden con `nuevo` en el puesto `posicion` (1 = el primero); si ya estaba, se mueve allí.
    Un puesto fuera de rango va al principio o al final."""
    resto = [i for i in ids if i != nuevo]
    puesto = max(1, min(int(posicion), len(resto) + 1))
    return resto[:puesto - 1] + [nuevo] + resto[puesto - 1:]


def vista_previa_posicion(ids, nuevo, posicion):
    """Cómo quedaría la lista alrededor de `nuevo` si se pone en `posicion`: [(puesto, id, es_el_nuevo)] con el
    de justo antes, el nuevo y el de justo después (los que existan)."""
    orden = insertar_en_orden(ids, nuevo, posicion)
    i = orden.index(nuevo)
    return [(j + 1, orden[j], j == i) for j in range(max(0, i - 1), min(len(orden), i + 2))]


def insights_perfil(maestro, visitas, ahora):
    """Datos directos para el Perfil. `visitas`: tus valoraciones de "He ido" (columnas del restaurante más
    "Nota visita" y "Fecha visita", de la más reciente a la más antigua); `ahora` con zona horaria."""
    favorita = cocina_favorita(maestro)
    columna = _columna_cocina(maestro) if not maestro.empty else None
    idos = set(visitas["ID"]) if not visitas.empty else set()
    notas = visitas["Nota visita"].dropna() if not visitas.empty else pd.Series(dtype=float)
    este_mes = 0 if visitas.empty else sum(
        1 for f in visitas["Fecha visita"]
        if (d := datetime.fromisoformat(f).astimezone(ahora.tzinfo)).year == ahora.year and d.month == ahora.month)
    mejor = None
    if not notas.empty:
        fila = visitas.loc[notas.idxmax()]
        mejor = (str(fila.get("Nombre", "")), float(fila["Nota visita"]))
    stats = estadisticas_lista(maestro)
    return {
        "cocina_favorita": favorita,
        "sitios_cocina_favorita": int((maestro[columna] == favorita).sum()) if favorita else 0,
        "probado": len(idos & set(maestro["ID"])) / len(maestro) if not maestro.empty else None,
        "este_mes": este_mes,
        "nota_media": float(notas.mean()) if not notas.empty else None,
        "favorito": mejor,
        "precio_medio": stats["precio_medio"] if stats else None,
    }


# ---------------- «Food match»: restaurantes que encajan con tus gustos ----------------
PESO_GUSTO_LISTA = 1.0       # está en tu lista
PESO_GUSTO_EATLIST = 1.5     # en tu eatlist: tienes ganas de ir
PESO_GUSTO_DESLIZADO = 1.5   # te ha gustado deslizando
PESO_NO_GUSTA = -1.0         # deslizado a la izquierda
NOTA_NEUTRA = 3.0            # en "He ido": por encima suma y por debajo resta (5★ = +1,5; 1★ = -1,5)
PESOS_DESLIZAR = {"cocina": 0.5, "precio": 0.12, "platos": 0.13, "calidad": 0.12, "moda": 0.13}
MODA_TOPE = 3                # lo guardan en su lista estas personas (o más): cuenta como «de moda» del todo
MODA_MOTIVO = 2              # desde cuántas personas sale «Lo han guardado N personas»
AZAR_DESLIZAR = 0.08         # un poco de azar: que no salga siempre lo mismo en el mismo orden
_PATRON_PLATO = re.compile(r"([^,(]+?)\s*\(\d+\)")


def cocina_de(fila):
    """La cocina de un restaurante: la de Jev o, si no hay, la de Google."""
    for columna in (COL_CATEGORIA, "Tipo de cocina"):
        valor = fila.get(columna)
        if isinstance(valor, str) and valor.strip():
            return valor.strip()
    return None


def etiqueta_cocina(fila):
    """Cocina que se muestra en la tarjeta: la de Jev (con la segunda si pesa lo suficiente, para
    explicar por qué sale al buscar esa cocina) o, si no hay, la de Google ("N/D" si tampoco)."""
    principal = fila.get(COL_CATEGORIA)
    if isinstance(principal, str) and principal.strip():
        segunda, v2 = fila.get(COL_CATEGORIA_2), fila.get(COL_VOTOS_2)
        if isinstance(segunda, str) and segunda.strip() and pd.notna(v2) and v2 >= VOTOS_MIN_SECUNDARIA:
            return f"{principal} · también {segunda}"
        return principal
    google = fila.get("Tipo de cocina")
    return google if isinstance(google, str) and google.strip() else "N/D"


def platos_destacados(texto):
    """"burritos (8), lasaña (3)" (columna "Platos mejor valorados") -> ["burritos", "lasaña"]."""
    if not isinstance(texto, str):
        return []
    return [p.strip().lower() for p in _PATRON_PLATO.findall(texto) if p.strip()]


def _peso_visita(nota):
    if nota is None or pd.isna(nota):
        return PESO_GUSTO_LISTA   # fuiste y no lo valoraste: cuenta como uno de tu lista
    return (float(nota) - NOTA_NEUTRA) * 0.75


def perfil_de_gustos(fuentes):
    """Tus gustos a partir de [(DataFrame con columnas del restaurante, peso)]: con peso None, el de cada fila sale
    de su "Nota visita". Devuelve {"cocinas": {cocina: peso}, "platos": {plato: peso}, "precio": (min, max) o None},
    donde el precio es la mediana de los rangos de los sitios que te gustan."""
    cocinas, platos, minimos, maximos = {}, {}, [], []
    for df, peso in fuentes:
        if df is None or df.empty:
            continue
        for fila in df.to_dict("records"):
            p = _peso_visita(fila.get("Nota visita")) if peso is None else peso
            if (cocina := cocina_de(fila)) is not None:
                cocinas[cocina] = cocinas.get(cocina, 0) + p
            for plato in platos_destacados(fila.get("Platos mejor valorados")):
                platos[plato] = platos.get(plato, 0) + p
            if p > 0:
                minimo, maximo = parsear_rango_precio(fila.get("Rango de precios"))
                minimos += [minimo] if minimo is not None else []
                maximos += [maximo] if maximo is not None else []
    precio = None
    if minimos or maximos:
        mediana = lambda v: sorted(v)[len(v) // 2] if v else None
        precio = (mediana(minimos), mediana(maximos))
    return {"cocinas": cocinas, "platos": platos, "precio": precio}


def puntuar_por_gustos(candidatos, perfil, azar):
    """Cuánto encaja cada candidato con tus gustos (Serie con su índice; más alto, mejor). Sin gustos conocidos
    (cuenta nueva) pesan sobre todo la nota de Google y el azar. `azar`: un random.Random."""
    if candidatos.empty:
        return pd.Series(dtype=float)
    tope_cocina = max((abs(v) for v in perfil["cocinas"].values()), default=0) or 1
    tope_platos = max((v for v in perfil["platos"].values() if v > 0), default=0) or 1

    def puntos(fila):
        cocina = perfil["cocinas"].get(cocina_de(fila), 0) / tope_cocina if perfil["cocinas"] else 0.5
        minimo, maximo = parsear_rango_precio(fila.get("Rango de precios"))
        precio = solapamiento(minimo, maximo, *perfil["precio"]) if perfil["precio"] else 0.5
        platos = min(1.0, sum(max(0, perfil["platos"].get(p, 0))
                              for p in platos_destacados(fila.get("Platos mejor valorados"))) / tope_platos)
        nota = fila.get("Puntuación")
        calidad = 0.0 if nota is None or pd.isna(nota) else float(nota) / 5
        moda = min(1.0, perfil.get("moda", {}).get(fila.get("ID"), 0) / MODA_TOPE)
        return (PESOS_DESLIZAR["cocina"] * cocina + PESOS_DESLIZAR["precio"] * precio
                + PESOS_DESLIZAR["platos"] * platos + PESOS_DESLIZAR["calidad"] * calidad
                + PESOS_DESLIZAR["moda"] * moda + AZAR_DESLIZAR * azar.random())
    return pd.Series([puntos(f) for f in candidatos.to_dict("records")], index=candidatos.index)


def ranking_por_gustos(candidatos, perfil, azar, excluir=()):
    """IDs de los candidatos de más a menos afines, sin los de `excluir` ni los cerrados."""
    if candidatos.empty:
        return []
    fuera = set(excluir)
    abiertos = candidatos[~candidatos["ID"].isin(fuera)]
    if "Estado" in abiertos.columns:
        abiertos = abiertos[~abiertos["Estado"].astype(str).str.lower().str.contains("cerrado", na=False)]
    puntos = puntuar_por_gustos(abiertos, perfil, azar)
    return [int(i) for i in abiertos.loc[puntos.sort_values(ascending=False, kind="stable").index, "ID"]]


def intercalar(cerca, lejos, excluir, n, de_cerca=2):
    """Hasta `n` IDs sin repetir ni los de `excluir`: `de_cerca` de `cerca` por cada uno de `lejos`. Si una lista
    se acaba, la otra rellena."""
    fuera, elegidos = set(excluir), []
    fuentes = [iter(cerca)] * de_cerca + [iter(lejos)]   # el mismo iterador repetido: avanza de verdad
    agotadas = set()
    while len(elegidos) < n and len(agotadas) < 2:
        for fuente in fuentes:
            if len(elegidos) >= n:
                break
            siguiente = next((i for i in fuente if i not in fuera), None)
            if siguiente is None:
                agotadas.add(id(fuente))
                continue
            fuera.add(siguiente)
            elegidos.append(siguiente)
    return elegidos


def clave_cadena(nombre):
    """El nombre sin tildes, mayúsculas ni signos: los locales de una cadena («VIPS», «Vips ») dan la misma."""
    return re.sub(r"[^a-z0-9]+", " ", _sin_tildes(nombre)).strip()


def una_por_cadena(ids, nombre_de, vistas):
    """`ids` sin los de una cadena (mismo nombre) ya vista ni dos de la misma. Devuelve (ids, cadenas vistas
    contando estas). Sin nombre no se quita."""
    fuera, quedan = set(vistas), []
    for i in ids:
        cadena = clave_cadena(nombre_de.get(i))
        if cadena in fuera:
            continue
        if cadena:
            fuera.add(cadena)
        quedan.append(i)
    return quedan, fuera


def motivo_gusto(fila, perfil):
    """Por qué sale este restaurante, en pocas palabras (o None)."""
    platos = [p for p in platos_destacados(fila.get("Platos mejor valorados")) if perfil["platos"].get(p, 0) > 0]
    if platos:
        return f"Destacan: {', '.join(platos[:2])}"
    if (guardado := perfil.get("moda", {}).get(fila.get("ID"), 0)) >= MODA_MOTIVO:
        return f"Lo han guardado {guardado} personas"
    cocina = cocina_de(fila)
    if cocina and perfil["cocinas"].get(cocina, 0) > 0:
        return f"Te suele gustar: {cocina}"
    nota = fila.get("Puntuación")
    if nota is not None and not pd.isna(nota) and float(nota) >= 4.5:
        return f"Muy bien valorado en Google ({float(nota):.1f})".replace(".", ",")
    return None


MAX_PERFILES_GUSTO = 2   # «Tienes el mismo gusto que…»: los que se ven; el resto, «+X»


def mismo_gusto(quienes, comidas, maximo=MAX_PERFILES_GUSTO):
    """De los amigos que también tienen el restaurante (`quienes`: perfiles con «usuario»), los `maximo` con los que
    más veces has ido a comer (`comidas`: {usuario: veces}; empate, por nombre) y cuántos más hay."""
    orden = sorted(quienes, key=lambda p: (-comidas.get(p["usuario"], 0),
                                           _sin_tildes(p.get("alias") or p.get("nombre") or "")))
    return orden[:maximo], max(0, len(orden) - maximo)


# ----------------------- LOCALIDAD (tarjetas de Food match) ----------------------- #
VECINOS_LOCALIDAD = 7
METROS_POR_GRADO = 111_320


def nombre_localidad(ciudad):
    """Overture mezcla «Las Rozas De Madrid» y «Las Rozas de Madrid»: los enlaces, en minúscula («El» no: «San
    Lorenzo de El Escorial»)."""
    return re.sub(r"(?<=\s)(De|Del|La|Las|Los|Y)(?=\s)", lambda m: m.group().lower(), str(ciudad).strip())


def localidad_por_vecinos(lat, lon, lugares, radio_m, vecinos=VECINOS_LOCALIDAD):
    """La localidad que más se repite entre los `vecinos` lugares ({lat, lon, ciudad}) más cercanos a (lat, lon), a
    menos de `radio_m`; en empate, la del más cercano. None si no hay ninguno. Se vota con la posición del propio
    restaurante y no con su lugar enlazado: hay enlaces a otra sucursal de la misma cadena y lugares con el barrio
    («Tribunal», «Hortaleza») como ciudad."""
    escala = math.cos(math.radians(lat))
    cerca = sorted(
        (d, nombre_localidad(l["ciudad"])) for l in lugares if l.get("ciudad")
        for d in [METROS_POR_GRADO * math.hypot(l["lat"] - lat, (l["lon"] - lon) * escala)] if d <= radio_m
    )[:vecinos]
    if not cerca:
        return None
    votos = Counter(c for _, c in cerca)   # Counter guarda el orden de llegada: en empate gana el más cercano
    return votos.most_common(1)[0][0]
