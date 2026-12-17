"""Tests de la lógica de recomendación (algoritmo/logica.py): sin Streamlit, sin red, con datos
inventados. Cubren los filtros estrictos, la puntuación de cocina y el orden."""

import math
import random

import pandas as pd
import pytest

from logica import (COL_CATEGORIA, COL_CATEGORIA_2, COL_VOTOS_1, COL_VOTOS_2, ORDEN_CERCANOS,
                    ORDEN_NOMBRE, ORDEN_PUNTUACION, ORDEN_RESENAS, SCORE_COCINA_DESCONOCIDA,
                    SCORE_COCINA_SECUNDARIA, estadisticas_lista, filtrar_lista, filtrar_y_puntuar,
                    ordenar_resultados, parsear_rango_precio, puntuacion_cocina, solapamiento,
                    sugerencia_plato, hace_cuanto, compatibilidad, cocina_favorita, en_comun,
                    insertar_en_orden, insights_perfil, mejores_visitas, semana_cerrada, sugerir_personas,
                    vista_previa_posicion)


@pytest.mark.parametrize("texto, esperado", [
    ("20-30 €", (20, 30)),
    ("10–20 €", (10, 20)),
    ("Más de 60 €", (60, None)),
    ("60+ €", (60, None)),
    ("10 €", (None, 10)),
    ("", (None, None)),
    (float("nan"), (None, None)),
])
def test_parsear_rango_precio(texto, esperado):
    assert parsear_rango_precio(texto) == esperado


def test_solapamiento():
    assert solapamiento(30, 40, 0, 30) == 0.0             # se tocan pero no se cruzan
    assert solapamiento(20, 30, 0, 30) == pytest.approx(1 / 3)
    assert solapamiento(None, None, 0, 30) == 0.5          # precio desconocido: ni sí ni no
    assert solapamiento(60, None, 0, None) == 1.0          # "más de 60" con presupuesto sin tope


def fila(**campos):
    base = {COL_CATEGORIA: None, COL_CATEGORIA_2: None, COL_VOTOS_1: None, COL_VOTOS_2: None,
            "Tipo de cocina": ""}
    return pd.Series({**base, **campos})


def test_puntuacion_cocina_con_jev():
    assert puntuacion_cocina(fila(**{COL_CATEGORIA: "Italiana"}), "Italiana", True) == 1.0
    assert puntuacion_cocina(fila(**{COL_CATEGORIA: "Japonesa"}), "Italiana", True) == 0.0
    secundaria = fila(**{COL_CATEGORIA: "Japonesa", COL_CATEGORIA_2: "Italiana", COL_VOTOS_1: 0.6, COL_VOTOS_2: 0.3})
    assert puntuacion_cocina(secundaria, "Italiana", True) == SCORE_COCINA_SECUNDARIA
    poca = fila(**{COL_CATEGORIA: "Japonesa", COL_CATEGORIA_2: "Italiana", COL_VOTOS_1: 0.8, COL_VOTOS_2: 0.1})
    assert puntuacion_cocina(poca, "Italiana", True) == 0.0
    empate = fila(**{COL_CATEGORIA: "Japonesa", COL_CATEGORIA_2: "Italiana", COL_VOTOS_1: 0.4, COL_VOTOS_2: 0.4})
    assert puntuacion_cocina(empate, "Italiana", True) == 1.0


def test_puntuacion_cocina_sin_categoria_usa_google_por_raiz():
    assert puntuacion_cocina(fila(**{"Tipo de cocina": "Asiática, Fusión"}), "Asiática (otras)", True) == 1.0
    assert puntuacion_cocina(fila(**{"Tipo de cocina": "Restaurante"}), "Italiana", True) == SCORE_COCINA_DESCONOCIDA
    assert puntuacion_cocina(fila(), "", True) == 0.5   # sin cocina pedida


def maestro_de_prueba():
    return pd.DataFrame([
        {"ID": 1, "Nombre": "Italiano cerca", COL_CATEGORIA: "Italiana", "Rango de precios": "10-20 €",
         "Puntuación": 4.5, "Nº Reseñas": 100},
        {"ID": 2, "Nombre": "Italiano lejos", COL_CATEGORIA: "Italiana", "Rango de precios": "10-20 €",
         "Puntuación": 4.9, "Nº Reseñas": 300},
        {"ID": 3, "Nombre": "Japonés", COL_CATEGORIA: "Japonesa", "Rango de precios": "10-20 €",
         "Puntuación": 4.8, "Nº Reseñas": 200},
        {"ID": 4, "Nombre": "Italiano caro", COL_CATEGORIA: "Italiana", "Rango de precios": "50-60 €",
         "Puntuación": 4.7, "Nº Reseñas": 150},
        {"ID": 5, "Nombre": "Italiano sin precio", COL_CATEGORIA: "Italiana", "Rango de precios": None,
         "Puntuación": 4.0, "Nº Reseñas": 50},
        {"ID": 6, "Nombre": "Italiano sin coordenadas", COL_CATEGORIA: "Italiana", "Rango de precios": "10-20 €",
         "Puntuación": 5.0, "Nº Reseñas": 500},
    ])


PLATOS = pd.DataFrame([
    {"ID_Restaurante": 1, "Plato": "carbonara", "Sentimiento": "Buena"},
    {"ID_Restaurante": 5, "Plato": "carbonara", "Sentimiento": "Mala"},
    {"ID_Restaurante": 5, "Plato": "carbonara", "Sentimiento": "Mala"},
])
MINUTOS = [5, 25, 6, 7, 8, None]   # misma posición que maestro_de_prueba()


def busqueda(**cambios):
    r = {"presupuesto_min": 0, "presupuesto_max": 30, "cocina": "Italiana", "tiempo_maximo_min": 20,
         "plato_deseado": ""}
    return {**r, **cambios}


def test_filtros_estrictos():
    df = filtrar_y_puntuar(maestro_de_prueba(), PLATOS, busqueda(), MINUTOS)
    # fuera: 2 (lejos), 3 (otra cocina), 4 (fuera de presupuesto), 6 (sin tiempo);
    # dentro: 5, porque sin precio conocido no se puede descartar
    assert sorted(df["ID"]) == [1, 5]
    assert df["Score"].between(0, 1).all()


def test_no_rellena_si_no_hay():
    df = filtrar_y_puntuar(maestro_de_prueba(), PLATOS, busqueda(cocina="Mexicana"), MINUTOS)
    assert df.empty


def test_filtro_de_plato_exige_menciones_positivas():
    df = filtrar_y_puntuar(maestro_de_prueba(), PLATOS, busqueda(plato_deseado="carbonara"), MINUTOS)
    assert list(df["ID"]) == [1]   # el 5 solo tiene menciones malas


def test_presupuesto_sin_tope_admite_caros():
    df = filtrar_y_puntuar(maestro_de_prueba(), PLATOS, busqueda(presupuesto_max=None), MINUTOS)
    assert 4 in set(df["ID"])


def test_ordenar_resultados():
    df = filtrar_y_puntuar(maestro_de_prueba(), PLATOS, busqueda(cocina="", presupuesto_max=None), MINUTOS)
    por_nota = ordenar_resultados(df, ORDEN_PUNTUACION)
    assert list(por_nota["Score"]) == sorted(por_nota["Score"], reverse=True)
    por_cercania = ordenar_resultados(df, ORDEN_CERCANOS)
    tiempos = list(por_cercania["Tiempo desplazamiento (min)"])
    assert tiempos == sorted(tiempos) and not any(math.isnan(t) for t in tiempos)


# ---------------------------------------------------------------- "Mi lista", Inicio y Perfil

def test_filtrar_lista():
    m = maestro_de_prueba()
    m["Estado"] = ["", "", "", "Cerrado temporalmente", "", ""]
    todos = filtrar_lista(m, PLATOS, presupuesto_max=None)
    assert len(todos) == 6 and list(todos["ID"])[0] == 6                       # sin filtros, por nota
    assert list(filtrar_lista(m, PLATOS, texto="japones")["ID"]) == [3]        # sin tildes ni mayúsculas
    assert sorted(filtrar_lista(m, PLATOS, cocinas=["Japonesa"])["ID"]) == [3]
    assert 4 not in set(filtrar_lista(m, PLATOS, presupuesto_max=30)["ID"])   # fuera de presupuesto
    assert set(filtrar_lista(m, PLATOS, nota_min=4.8, presupuesto_max=None)["ID"]) == {2, 3, 6}
    assert list(filtrar_lista(m, PLATOS, plato="carbonara")["ID"]) == [1]      # solo menciones buenas
    assert 4 not in set(filtrar_lista(m, PLATOS, ocultar_cerrados=True, presupuesto_max=None)["ID"])
    assert list(filtrar_lista(m, PLATOS, orden=ORDEN_RESENAS, presupuesto_max=None)["ID"])[0] == 6
    assert list(filtrar_lista(m, PLATOS, orden=ORDEN_NOMBRE, presupuesto_max=None)["Nombre"])[0] == "Italiano caro"
    assert filtrar_lista(m, PLATOS, texto="no existe", cocinas=["Italiana"]).empty
    assert filtrar_lista(pd.DataFrame(), PLATOS, texto="x").empty                 # lista vacía


def test_sugerencia_plato():
    m = maestro_de_prueba()
    m["Estado"] = ["", "", "", "", "", "Cerrado permanentemente"]
    platos = pd.DataFrame([
        {"ID_Restaurante": 1, "Plato": "carbonara", "Sentimiento": "Buena"},
        {"ID_Restaurante": 1, "Plato": "carbonara", "Sentimiento": "Buena"},
        {"ID_Restaurante": 2, "Plato": "carbonara", "Sentimiento": "Buena"},
        {"ID_Restaurante": 2, "Plato": "carbonara", "Sentimiento": "Buena"},
        {"ID_Restaurante": 2, "Plato": "carbonara", "Sentimiento": "Buena"},
        {"ID_Restaurante": 3, "Plato": "sushi", "Sentimiento": "Buena"},       # una sola mención: no basta
        {"ID_Restaurante": 6, "Plato": "lasaña", "Sentimiento": "Buena"},      # cerrado
        {"ID_Restaurante": 6, "Plato": "lasaña", "Sentimiento": "Buena"},
        {"ID_Restaurante": 4, "Plato": "tiramisú", "Sentimiento": "Mala"},     # malas no cuentan
        {"ID_Restaurante": 4, "Plato": "tiramisú", "Sentimiento": "Mala"},
        {"ID_Restaurante": 3, "Plato": "India", "Sentimiento": "Buena"},       # es una cocina, no un plato
        {"ID_Restaurante": 3, "Plato": "India", "Sentimiento": "Buena"},
    ])
    rng = random.Random(1)
    assert sugerencia_plato(m, platos, rng) == ("carbonara", 2, 3)              # el que más lo elogia
    assert sugerencia_plato(m, platos, rng, evitar="carbonara") == ("carbonara", 2, 3)   # no hay otro
    assert sugerencia_plato(m, PLATOS, rng) is None
    assert sugerencia_plato(pd.DataFrame(), platos, rng) is None


def test_estadisticas_lista():
    e = estadisticas_lista(maestro_de_prueba())
    assert e["total"] == 6 and e["cocinas"].to_dict() == {"Italiana": 5, "Japonesa": 1}
    assert e["precio_medio"] == pytest.approx((15 * 4 + 55) / 5)
    assert e["nota_media"] == pytest.approx(sum([4.5, 4.9, 4.8, 4.7, 4.0, 5.0]) / 6)
    assert estadisticas_lista(pd.DataFrame()) is None


def test_hace_cuanto():
    from datetime import datetime, timezone
    ahora = datetime(2026, 10, 13, 9, 0, tzinfo=timezone.utc)
    assert hace_cuanto("2026-10-13T08:00:00+00:00", ahora) == "hoy"
    assert hace_cuanto("2026-10-12T23:59:00+00:00", ahora) == "ayer"
    assert hace_cuanto("2026-10-10T12:00:00.123456+00:00", ahora) == "hace 3 días"
    assert hace_cuanto("2026-09-01T12:00:00+00:00", ahora) == "01/09"



def test_cocina_favorita_y_en_comun():
    m = maestro_de_prueba()
    assert cocina_favorita(m) == "Italiana"
    assert cocina_favorita(pd.DataFrame()) is None
    assert en_comun(m, m[m["ID"].isin([2, 3, 9])]) == {2, 3}
    assert en_comun(m, pd.DataFrame()) == set()


def test_compatibilidad():
    m = maestro_de_prueba()                                  # 5 italianos y 1 japonés
    assert compatibilidad(m, m, {}, {}) == 100               # mismas cocinas, sin notas en común
    japones = m[m["ID"] == 3]
    assert compatibilidad(m, japones, {}, {}) == 20          # coseno de (5, 1) y (0, 1) = 1/raíz(26) -> 20 %
    # dos sitios valorados por los dos con 1 estrella de diferencia: notas = 1 - 1/4,5 -> 78 %
    assert compatibilidad(m, m, {1: 5, 2: 4}, {1: 4, 2: 5}) == round(100 * (0.6 + 0.4 * (1 - 1 / 4.5)))
    assert compatibilidad(m, m, {1: 5}, {1: 1}) == 100       # un solo sitio en común: no cuenta todavía
    assert compatibilidad(m, pd.DataFrame(), {}, {}) is None



def test_insertar_en_orden():
    assert insertar_en_orden(["A", "B", "C"], "D", 2) == ["A", "D", "B", "C"]
    assert insertar_en_orden(["A", "B", "C"], "D", 99) == ["A", "B", "C", "D"]      # fuera de rango: al final
    assert insertar_en_orden(["A", "B", "C"], "D", 0) == ["D", "A", "B", "C"]
    assert insertar_en_orden(["A", "B", "C"], "A", 3) == ["B", "C", "A"]            # ya estaba: se mueve
    assert insertar_en_orden([], "D", 5) == ["D"]


def test_vista_previa_posicion():
    # el ejemplo: A, B, C y se quiere poner D en el 2 -> en el 1 queda A y en el 3 queda B
    assert vista_previa_posicion(["A", "B", "C"], "D", 2) == [(1, "A", False), (2, "D", True), (3, "B", False)]
    assert vista_previa_posicion(["A", "B", "C"], "D", 1) == [(1, "D", True), (2, "A", False)]
    assert vista_previa_posicion(["A", "B", "C"], "D", 4) == [(3, "C", False), (4, "D", True)]
    assert vista_previa_posicion([], "D", 1) == [(1, "D", True)]


def test_insights_perfil():
    from datetime import datetime, timezone
    m = maestro_de_prueba()                                   # 6 sitios, 5 italianos
    visitas = pd.DataFrame([
        {"ID": 1, "Nombre": "Italiano cerca", "Nota visita": 4.5, "Fecha visita": "2026-10-18T20:00:00+00:00"},
        {"ID": 3, "Nombre": "Japonés", "Nota visita": 5.0, "Fecha visita": "2026-10-02T20:00:00+00:00"},
        {"ID": 99, "Nombre": "Fuera de mi lista", "Nota visita": None, "Fecha visita": "2026-09-30T20:00:00+00:00"},
    ])
    i = insights_perfil(m, visitas, datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc))
    assert (i["cocina_favorita"], i["sitios_cocina_favorita"]) == ("Italiana", 5)
    assert i["probado"] == pytest.approx(2 / 6)               # el 99 no está en tu lista
    assert i["este_mes"] == 2 and i["nota_media"] == pytest.approx(4.75)
    assert i["favorito"] == ("Japonés", 5.0)
    vacio = insights_perfil(pd.DataFrame(), pd.DataFrame(), datetime(2026, 10, 20, tzinfo=timezone.utc))
    assert vacio["cocina_favorita"] is None and vacio["probado"] is None and vacio["favorito"] is None


def _visitas(*filas):
    return pd.DataFrame([{"ID": i, "Nombre": f"R{i}", "Nota visita": nota, "Fecha visita": fecha} for i, nota, fecha in filas])


def test_mejores_visitas_sin_repetir_y_con_su_mejor_nota():
    df = _visitas((1, 3, "2026-11-01T10:00:00+00:00"), (2, 5, "2026-11-02T10:00:00+00:00"),
                  (1, 4, "2026-11-03T10:00:00+00:00"), (3, None, "2026-11-04T10:00:00+00:00"))
    top = mejores_visitas(df, n=5, rng=1)
    assert top["ID"].tolist() == [2, 1] and top["Nota visita"].tolist() == [5, 4]   # sin nota no cuenta


def test_mejores_visitas_empates_al_azar_y_tope():
    df = _visitas(*[(i, 5, "2026-11-01T10:00:00+00:00") for i in range(10)])
    vistos = {tuple(mejores_visitas(df, n=5, rng=s)["ID"]) for s in range(20)}
    assert all(len(v) == 5 for v in vistos) and len(vistos) > 1


def test_mejores_visitas_solo_los_ultimos_restaurantes():
    df = _visitas((1, 5, "2026-10-01T10:00:00+00:00"), (2, 2, "2026-10-20T10:00:00+02:00"),
                  (3, 4, "2026-10-21T10:00:00+00:00"))
    assert mejores_visitas(df, n=2, rng=0, solo_ultimos=True)["ID"].tolist() == [3, 2]   # el 1 es más antiguo
    assert mejores_visitas(pd.DataFrame(), n=5).empty


def test_sugerir_personas_amigos_de_amigos_y_cercanos_sin_conocidos():
    amistades = [{"solicitante": "bea", "destinatario": "dani"}, {"solicitante": "luis", "destinatario": "dani"},
                 {"solicitante": "eva", "destinatario": "bea"}, {"solicitante": "bea", "destinatario": "yo"},
                 {"solicitante": "bea", "destinatario": "luis"},     # amigo de amigo, pero ya es amigo mío
                 {"solicitante": "bea", "destinatario": "carlos"}]   # solicitud pendiente conmigo
    r = sugerir_personas("yo", amigos={"bea", "luis"}, conocidos={"bea", "luis", "carlos"},
                         amistades_de_amigos=amistades, cercanos=["zoe", "carlos", "eva", "yo"])
    assert r == [{"usuario": "dani", "comunes": ["bea", "luis"], "cerca": False},   # 2 amigos en común
                 {"usuario": "eva", "comunes": ["bea"], "cerca": True},             # 1 en común y vive cerca
                 {"usuario": "zoe", "comunes": [], "cerca": True}]                  # solo vive cerca
    assert sugerir_personas("yo", set(), set(), [], ["zoe", "eva"], limite=1) == [
        {"usuario": "zoe", "comunes": [], "cerca": True}]


def test_semana_cerrada_de_lunes_a_lunes_a_las_3():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    madrid = ZoneInfo("Europe/Madrid")
    lunes_3 = datetime(2026, 11, 9, 3, tzinfo=madrid)                       # el 9/11/2026 es lunes
    assert semana_cerrada(datetime(2026, 11, 8, 20, tzinfo=madrid)) == (datetime(2026, 10, 26, 3, tzinfo=madrid),
                                                                        datetime(2026, 11, 2, 3, tzinfo=madrid))
    assert semana_cerrada(datetime(2026, 11, 9, 2, 59, tzinfo=madrid))[1] == datetime(2026, 11, 2, 3, tzinfo=madrid)
    assert semana_cerrada(lunes_3) == (datetime(2026, 11, 2, 3, tzinfo=madrid), lunes_3)          # justo a las 3: cambia
    desde, hasta = semana_cerrada(datetime(2026, 3, 31, 12, tzinfo=madrid))   # cruza el cambio de hora del 29/3
    assert (desde.hour, hasta.hour) == (3, 3)


# ---------------- «Food match»: recomendar por gustos ----------------
from logica import (PESO_GUSTO_LISTA, PESO_NO_GUSTA, intercalar, motivo_gusto, perfil_de_gustos,
                    platos_destacados, ranking_por_gustos)


def _sitio(id_, cocina, precio="20-30 €", nota=4.0, platos=None, estado=None):
    return {"ID": id_, "Nombre": f"Sitio {id_}", COL_CATEGORIA: cocina, "Rango de precios": precio,
            "Puntuación": nota, "Platos mejor valorados": platos, "Estado": estado}


def test_platos_destacados_lee_la_columna_de_jev():
    assert platos_destacados("burritos (8), lasaña (3), nachos (2)") == ["burritos", "lasaña", "nachos"]
    assert platos_destacados(None) == []


def test_perfil_de_gustos_suma_lista_y_notas_de_visitas():
    lista = pd.DataFrame([_sitio(1, "Japonesa", platos="ramen (5)"), _sitio(2, "Japonesa")])
    visitas = pd.DataFrame([{**_sitio(3, "Italiana"), "Nota visita": 5.0},
                            {**_sitio(4, "Mexicana", precio="50-60 €"), "Nota visita": 1.0}])
    perfil = perfil_de_gustos([(lista, PESO_GUSTO_LISTA), (visitas, None)])
    assert perfil["cocinas"]["Japonesa"] == 2 and perfil["cocinas"]["Italiana"] == 1.5
    assert perfil["cocinas"]["Mexicana"] == -1.5          # 1★: resta
    assert perfil["platos"]["ramen"] == 1
    assert perfil["precio"] == (20, 30)                    # solo cuentan los que te gustan


def test_ranking_por_gustos_prefiere_tu_cocina_y_quita_lo_que_conoces():
    perfil = perfil_de_gustos([(pd.DataFrame([_sitio(1, "Japonesa")] * 3), PESO_GUSTO_LISTA),
                               (pd.DataFrame([_sitio(2, "Hamburguesas")]), PESO_NO_GUSTA)])
    candidatos = pd.DataFrame([_sitio(10, "Hamburguesas", nota=5.0), _sitio(11, "Japonesa", nota=3.5),
                               _sitio(12, "Japonesa", estado="Cerrado permanentemente"), _sitio(13, "Japonesa")])
    orden = ranking_por_gustos(candidatos, perfil, random.Random(1), excluir={13})
    assert orden == [11, 10]   # la japonesa antes que la hamburguesería aunque tenga peor nota; sin cerrados ni vistos


def test_ranking_por_gustos_sin_datos_tira_de_la_nota():
    perfil = perfil_de_gustos([])
    candidatos = pd.DataFrame([_sitio(1, "Tapas", nota=3.0), _sitio(2, "Tapas", nota=4.9)])
    assert ranking_por_gustos(candidatos, perfil, random.Random(0)) == [2, 1]


def test_intercalar_dos_de_cerca_por_uno_de_lejos_y_rellena():
    assert intercalar([1, 2, 3, 4, 5], [10, 11], excluir={2}, n=7) == [1, 3, 10, 4, 5, 11]
    assert intercalar([1, 2], [], excluir=(), n=5) == [1, 2]
    assert intercalar([1, 2, 3], [3, 4], excluir=(), n=4) == [1, 2, 3, 4]   # sin repetir


def test_motivo_gusto():
    perfil = perfil_de_gustos([(pd.DataFrame([_sitio(1, "Japonesa", platos="ramen (5)")]), PESO_GUSTO_LISTA)])
    assert motivo_gusto(_sitio(2, "Japonesa", platos="ramen (2)"), perfil) == "Destacan: ramen"
    assert motivo_gusto(_sitio(3, "Japonesa"), perfil) == "Te suele gustar: Japonesa"
    assert motivo_gusto(_sitio(4, "Tapas", nota=4.7), perfil) == "Muy bien valorado en Google (4,7)"
    assert motivo_gusto(_sitio(5, "Tapas"), perfil) is None


def test_lo_que_guarda_la_gente_sube_y_lo_explica():
    perfil = {**perfil_de_gustos([]), "moda": {2: 5}}
    candidatos = pd.DataFrame([_sitio(1, "Tapas", nota=4.6), _sitio(2, "Tapas", nota=4.2)])
    assert ranking_por_gustos(candidatos, perfil, random.Random(0)) == [2, 1]
    assert motivo_gusto(_sitio(2, "Tapas"), perfil) == "Lo han guardado 5 personas"
    assert motivo_gusto(_sitio(3, "Tapas"), {**perfil, "moda": {3: 1}}) is None   # uno solo no es «de moda»


def test_una_por_cadena_quita_las_vistas_y_las_repetidas():
    from logica import una_por_cadena
    nombres = {1: "VIPS", 2: "Vips ", 3: "Casa Pepe", 4: "VIPS Smart", 5: "Telepizza", 6: None}
    quedan, vistas = una_por_cadena([1, 2, 3, 4, 5, 6], nombres, {"telepizza"})
    assert quedan == [1, 3, 4, 6] and {"vips", "casa pepe", "telepizza"} <= vistas


# ----------------------- LOCALIDAD (Food match) ----------------------- #
from logica import localidad_por_vecinos, nombre_localidad  # noqa: E402

SOL = (40.4169, -3.7035)


def _lugar(dlat_m, ciudad):
    return {"lat": SOL[0] + dlat_m / 111_320, "lon": SOL[1], "ciudad": ciudad}


def test_localidad_gana_la_mayoria_de_los_vecinos_no_el_mas_cercano():
    # el más cercano dice el barrio («Tribunal»); los demás, Madrid
    lugares = [_lugar(5, "Tribunal")] + [_lugar(20 * n, "Madrid") for n in range(1, 5)]
    assert localidad_por_vecinos(*SOL, lugares, radio_m=250) == "Madrid"


def test_localidad_solo_cuenta_los_cercanos_y_los_que_estan_dentro_del_radio():
    lugares = [_lugar(10, "Majadahonda"), _lugar(400, "Madrid"), _lugar(410, "Madrid")]
    assert localidad_por_vecinos(*SOL, lugares, radio_m=250) == "Majadahonda"
    assert localidad_por_vecinos(*SOL, [_lugar(400, "Madrid")], radio_m=250) is None
    cerca = [_lugar(n, "Getafe") for n in range(1, 8)] + [_lugar(100 + n, "Leganés") for n in range(10)]
    assert localidad_por_vecinos(*SOL, cerca, radio_m=250) == "Getafe"   # solo los 7 más cercanos votan


def test_localidad_empate_lo_decide_el_mas_cercano_y_se_unifican_mayusculas():
    lugares = [_lugar(30, "Las Rozas De Madrid"), _lugar(10, "Las Rozas de Madrid"), _lugar(5, "Torrelodones"),
               _lugar(40, "Torrelodones")]
    assert localidad_por_vecinos(*SOL, lugares, radio_m=250) == "Torrelodones"   # 2-2: gana el más cercano
    assert nombre_localidad(" San Lorenzo De El Escorial ") == "San Lorenzo de El Escorial"
    assert nombre_localidad("Villanueva De La Cañada") == "Villanueva de la Cañada"


# ----------------------- «Tienes el mismo gusto que…» (aviso de Food match) ----------------------- #
from logica import mismo_gusto  # noqa: E402


def _amigo(usuario, alias=None, nombre=None):
    return {"usuario": usuario, "alias": alias, "nombre": nombre}


def test_mismo_gusto_ordena_por_comidas_juntos_y_cuenta_el_resto():
    quienes = [_amigo("a", "zoe"), _amigo("b", "bea"), _amigo("c", "carla"), _amigo("d", "dani"), _amigo("e", "eva")]
    primeros, mas = mismo_gusto(quienes, {"a": 1, "c": 5, "e": 1})
    assert [p["usuario"] for p in primeros] == ["c", "e"]   # 5 comidas; luego empate a 1: «eva» antes que «zoe»
    assert mas == 3


def test_filtrar_lista_por_fecha_en_que_se_anadio():
    from datetime import date
    from logica import COL_ANADIDO
    m = pd.DataFrame({"ID": [1, 2, 3], "Nombre": ["a", "b", "c"], "Rango de precios": ["10-20 €"] * 3,
                      "Puntuación": [4.0] * 3, "Nº Reseñas": [1] * 3,
                      COL_ANADIDO: ["2026-11-01T23:30:00+00:00", "2026-10-01T10:00:00+00:00", None]})
    vacio = pd.DataFrame()
    # 23:30 UTC del 1 de noviembre ya es día 2 en Madrid; los que no tienen fecha no pasan
    assert filtrar_lista(m, vacio, anadido_entre=(date(2026, 11, 2), date(2026, 11, 30)))["ID"].tolist() == [1]
    assert filtrar_lista(m, vacio, anadido_entre=(date(2026, 10, 1),))["ID"].tolist() == [2]   # un solo día
    assert len(filtrar_lista(m, vacio)) == 3
    assert filtrar_lista(m.drop(columns=[COL_ANADIDO]), vacio, anadido_entre=(date(2026, 10, 1),)).empty
    from logica import ORDEN_RECIENTES
    assert filtrar_lista(m, vacio, orden=ORDEN_RECIENTES)["ID"].tolist() == [1, 2, 3]   # sin fecha, al final
    assert filtrar_lista(m.iloc[::-1], vacio, orden=ORDEN_RECIENTES)["ID"].tolist() == [1, 2, 3]
    assert len(filtrar_lista(m.drop(columns=[COL_ANADIDO]), vacio, orden=ORDEN_RECIENTES)) == 3


def test_mismo_gusto_con_pocos_y_sin_comidas():
    primeros, mas = mismo_gusto([_amigo("b", None, "Álvaro"), _amigo("a", None, "Bea")], {})
    assert [p["usuario"] for p in primeros] == ["b", "a"] and mas == 0   # por nombre, sin tildes
    assert mismo_gusto([], {"a": 3}) == ([], 0)


# ---- Cocinas de verdad y candidatos de «Todos los restaurantes» ----
from logica import COCINAS, cocina_canonica, mas_cercanos, sitio_de_comer  # noqa: E402


@pytest.mark.parametrize("texto,cocina", [
    ("Americana", "Americana"), ("Hamburguesería", "Americana"), ("Restaurante tex-mex", "Mexicana"),
    ("Pizza para llevar", "Italiana"), ("Restaurante de sushi", "Japonesa"), ("中餐馆", "Asiática (otras)"),
    ("Latinoamericana", "Latinoamericana"), ("Tienda de kebabs", "Oriente Medio"), ("Marisquería", "Pescados y mariscos"),
    ("Restaurante de alta cocina", "Fusión y de autor"), ("Churrería", "Repostería y cafetería"),
    ("Abogado", None), ("Academia de baile", None), ("Agencia inmobiliaria", None), ("Bar", None),
    ("Tienda de tartas", None), ("Restaurante", None), (None, None)])
def test_cocina_canonica(texto, cocina):
    assert cocina_canonica(texto) == cocina
    assert cocina is None or cocina in COCINAS


@pytest.mark.parametrize("texto,es", [("Bar de tapas", True), ("Restaurante", True), ("Pub irlandés", True),
                                      ("Bocatería", True), ("Pollos", True), ("餐馆", True), (None, True), ("Abogado", False),
                                      ("Barbería", False), ("Cibercafé", False), ("Tienda de vinos", False),
                                      ("Pico de montaña", False), ("Discoteca", False)])
def test_sitio_de_comer(texto, es):
    assert sitio_de_comer(texto) is es


def test_mas_cercanos_ordena_por_distancia_y_andando_descarta_los_imposibles():
    df = pd.DataFrame({"ID": [1, 2, 3, 4], "Latitud": [40.50, 40.4205, 40.43, None],
                       "Longitud": [-3.70, -3.70, -3.70, -3.70]})
    assert mas_cercanos(df, 40.42, -3.70, "En coche", 25) == [2, 3, 1]
    assert mas_cercanos(df, 40.42, -3.70, "A pie", 10) == [2]   # 1,1 km andando son más de 10 min
