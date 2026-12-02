"""Procesador de listas (obtener_datos/procesar_solicitudes.py) con una base de datos falsa en
memoria y sin navegador: descarga y análisis sustituidos. Necesita las dependencias del proceso
de datos (bs4, playwright); si no están, se salta."""

import sys
import types
from pathlib import Path

import pytest

pytest.importorskip("bs4")
pytest.importorskip("playwright")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "obtener_datos"))
import procesar_solicitudes as ps  # noqa: E402

ENLACE = "https://maps.app.goo.gl/5QLC8VhBqetTCbjGA"


class BDFalsa:
    r2 = None   # sin R2: el procesador no saca fotos extra

    def rescatar_interrumpidos(self):
        return 0

    def __init__(self, catalogo=None, listas=None):
        self.catalogo = dict(catalogo or {})          # clave -> fila
        self.listas = listas or []
        self.estados, self.contenido, self.siguiente_id = [], {}, 100

    def marcar(self, lista_id, estado, mensaje=None):
        self.estados.append((lista_id, estado))

    def restaurantes_por_clave(self, claves):
        return {c: self.catalogo[c] for c in claves if c in self.catalogo}

    def guardar_restaurantes(self, filas):
        for f in filas:
            anterior = self.catalogo.get(f["clave"], {})
            self.catalogo[f["clave"]] = {**f, "id": anterior.get("id") or self._nuevo_id()}
        return {f["clave"]: self.catalogo[f["clave"]]["id"] for f in filas}

    def reemplazar_lista(self, lista_id, ids):
        self.contenido[lista_id] = list(ids)

    def gustados_fuera(self, usuario, ids):
        return [i for i in getattr(self, "gustados", []) if i not in ids]

    def subir_foto(self, archivo, contenido):
        pass

    def listas_pendientes(self):
        return self.listas

    def lugares_pendientes(self):
        return getattr(self, "lugares", [])

    def marcar_lugar(self, lugar_id, estado, restaurante_id=None, mensaje=None):
        self.estados.append((lugar_id, estado, restaurante_id))

    def _nuevo_id(self):
        self.siguiente_id += 1
        return self.siguiente_id


def fila_lista(nombre, **extra):
    return {"Nombre": nombre, "Puntuación": 4.5, "Nº Reseñas": 100, "Rango de precios": "20-30 €",
            "Tipo de cocina": "Restaurante", "Estado": "", "Imagen URL": "https://x/foto", **extra}


@pytest.fixture
def analizados(monkeypatch):
    """Sustituye el análisis de restaurantes nuevos (fotos, reseñas, Jev) y apunta a cuáles se piden."""
    pedidos = []

    def analizar(filas, resenas=None):
        pedidos.extend(f["Nombre"] for f in filas)
        return [{"clave": ps.datos.clave_restaurante(f["Nombre"]), "datos": {"Nombre": f["Nombre"]},
                 "platos": [], "imagen": None} for f in filas]

    monkeypatch.setattr(ps, "analizar_nuevos", analizar)
    return pedidos


def test_reutiliza_el_catalogo_y_analiza_solo_los_nuevos(monkeypatch, analizados):
    existente = {"id": 7, "clave": "casa pepe", "imagen": "casa-pepe.jpg",
                 "platos": [{"Plato": "cachopo", "Sentimiento": "Buena"}],
                 "datos": {"Nombre": "Casa Pepe", "Rango de precios": "10-20 €", "Estado": "Cerrado temporalmente",
                           "Categoría (Jev)": "Española"}}
    bd = BDFalsa(catalogo={"casa pepe": existente})
    monkeypatch.setattr(ps, "descargar_filas", lambda enlace: [
        fila_lista("Nuevo Sitio"), fila_lista("Casa Pepe"), fila_lista("Nuevo  Sitio")])   # el 3º repite clave

    resumen = ps.procesar_lista(bd, {"id": 1, "usuario": "ana@ejemplo.com", "enlace": ENLACE})

    assert analizados == ["Nuevo Sitio"]                                   # Casa Pepe no se re-analiza
    actualizado = bd.catalogo["casa pepe"]
    assert actualizado["datos"]["Rango de precios"] == "20-30 €"           # refrescado desde la lista
    assert actualizado["datos"]["Estado"] == ""                            # ha reabierto
    assert actualizado["datos"]["Categoría (Jev)"] == "Española"           # el análisis se conserva
    assert actualizado["platos"] and actualizado["imagen"] == "casa-pepe.jpg"
    assert bd.contenido[1] == [bd.catalogo["nuevo sitio"]["id"], 7]        # orden de Google, sin repetidos
    assert bd.estados == [(1, "procesando"), (1, "lista")]
    assert resumen == "2 restaurantes (1 nuevos)"


def test_resenas_en_varias_pestanas_mantienen_el_orden(monkeypatch):
    import asyncio
    import random

    class PaginaFalsa:
        async def goto(self, *a, **k):
            pass

    class ContextoFalso:
        def __init__(self):
            self.pages = [PaginaFalsa()]

        async def new_page(self):
            self.pages.append(PaginaFalsa())
            return self.pages[-1]

        async def close(self):
            pass

    contexto = ContextoFalso()
    usadas, vistos = set(), []

    async def abrir(p):
        return contexto

    async def asegurar(page, url):
        pass

    async def procesar(page, nombre, i, total, cerca=None):
        usadas.add(id(page))
        vistos.append(nombre)
        await asyncio.sleep(random.uniform(0, 0.02))   # terminan en distinto orden
        return [{"Restaurante": nombre, "Texto": f"reseña {k}"} for k in range(2)]

    class PlaywrightFalso:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *a):
            return False

    import playwright.async_api
    monkeypatch.setattr(playwright.async_api, "async_playwright", lambda: PlaywrightFalso())
    monkeypatch.setattr(ps.extraer_html, "_abrir_chrome_con_sesion", abrir)
    monkeypatch.setattr(ps.extraer_html, "_asegurar_sesion", asegurar)
    monkeypatch.setattr(ps.extraer_resenas, "procesar_restaurante", procesar)

    nombres = [f"Sitio {n}" for n in range(10)]
    filas = asyncio.run(ps._resenas_de(nombres, pestanas=3))
    assert sorted(vistos) == sorted(nombres) and len(vistos) == 10      # cada uno, una vez
    assert len(usadas) == 3                                             # se han usado las 3 pestañas
    assert [f["Restaurante"] for f in filas] == [n for n in nombres for _ in range(2)]   # orden original


def test_enlace_no_valido_no_abre_el_navegador(monkeypatch, analizados):
    monkeypatch.setattr(ps, "descargar_filas", lambda enlace: pytest.fail("no debería descargar nada"))
    with pytest.raises(ps.ErrorLista):
        ps.procesar_lista(BDFalsa(), {"id": 1, "usuario": "x", "enlace": "https://evil.com/lista"})


def test_lista_vacia_es_un_error(monkeypatch, analizados):
    monkeypatch.setattr(ps, "descargar_filas", lambda enlace: [])
    with pytest.raises(ps.ErrorLista):
        ps.procesar_lista(BDFalsa(), {"id": 1, "usuario": "x", "enlace": ENLACE})


def test_un_fallo_no_para_las_demas_listas(monkeypatch, analizados):
    listas = [{"id": 1, "usuario": "mala@ejemplo.com", "enlace": "https://evil.com"},
              {"id": 2, "usuario": "buena@ejemplo.com", "enlace": ENLACE}]
    bd = BDFalsa(listas=listas)
    monkeypatch.setattr(ps, "cliente", lambda: bd)
    monkeypatch.setattr(ps, "descargar_filas", lambda enlace: [fila_lista("Sitio")])
    ps.main([])
    assert (1, "error") in bd.estados
    assert (2, "lista") in bd.estados and bd.contenido[2]


# ---------------------------------------------------------------- Explorar: restaurantes sueltos

def lugar(id_, nombre, lat=40.42, lon=-3.70):
    return {"id": id_, "nombre": nombre, "lat": lat, "lon": lon, "categoria": "Japonesa"}


@pytest.fixture
def fichas(monkeypatch):
    """Sustituye la búsqueda en Google Maps: lo que "se lee" de cada ficha (o que no se encuentra)."""
    leidos = []

    async def resenas(nombres, pestanas=None, cercas=None):
        leidos.extend(zip(nombres, cercas))
        return [{"Restaurante": n, "Estado": "NO ENCONTRADO"} if n == "Fantasma" else
                {"Restaurante": n, "Estado": "CERRADO"} if n == "Cerrado Ya" else
                {"Restaurante": n, "Estado": "OK", "Rating Google": 4.4, "Ficha precio": "20-30 €",
                 "Ficha cocina": "", "Ficha foto": "https://lh3.googleusercontent.com/x", "Texto": "rico"}
                for n in nombres]
    monkeypatch.setattr(ps, "_resenas_de", resenas)
    return leidos


def test_lugares_ya_en_el_catalogo_se_enlazan_sin_analizar(analizados, fichas):
    mismo = {"id": 7, "clave": "kabuki", "datos": {"Nombre": "Kabuki", "Latitud": 40.4201, "Longitud": -3.7001}}
    otro = {"id": 8, "clave": "casa pepe", "datos": {"Nombre": "Casa Pepe", "Latitud": 41.6, "Longitud": -0.9}}
    bd = BDFalsa(catalogo={"kabuki": mismo, "casa pepe": otro})

    ps.procesar_lugares(bd, [lugar("a", "Kabuki"), lugar("b", "Casa Pepe"), lugar("c", "Fantasma"),
                             lugar("d", "Casa  Pepe")])   # "d" repite nombre con "b": a la próxima vuelta

    assert ("a", "analizado", 7) in bd.estados and "Kabuki" not in analizados   # mismo sitio: sin pagar
    assert analizados == ["Casa Pepe"]                                         # Fantasma no se encontró
    assert fichas == [("Casa Pepe", (40.42, -3.70)), ("Fantasma", (40.42, -3.70))]   # buscados por coordenadas
    assert ("c", "error", None) in bd.estados
    nuevo = bd.catalogo["casa pepe @b"]                                        # mismo nombre, otra ciudad
    assert ("b", "analizado", nuevo["id"]) in bd.estados and bd.catalogo["casa pepe"] is otro
    assert not [e for e in bd.estados if e[0] == "d"]                          # sigue pendiente


def test_fila_desde_ficha_usa_la_categoria_de_overture_si_google_no_la_da():
    fila = ps.fila_desde_ficha(lugar("a", "Kabuki"), [{"Rating Google": 4.4, "Nº reseñas Google": 120,
                                                        "Ficha cocina": "", "Ficha precio": "30-40 €"}])
    assert fila == {"Nombre": "Kabuki", "Puntuación": 4.4, "Nº Reseñas": 120, "Rango de precios": "30-40 €",
                    "Tipo de cocina": "Japonesa", "Estado": "", "Imagen URL": ""}


def test_un_fallo_al_analizar_no_deja_lugares_en_procesando(monkeypatch, fichas):
    def falla(filas, resenas=None):
        raise RuntimeError("Jev caído")
    monkeypatch.setattr(ps, "analizar_nuevos", falla)
    bd = BDFalsa()
    ps.procesar_lugares(bd, [lugar("a", "Nuevo")])
    assert bd.estados[-1] == ("a", "error", None)


def test_sin_sesion_de_google_el_sitio_vuelve_a_la_cola(monkeypatch):
    async def sin_sesion(nombres, pestanas=None, cercas=None):
        raise ps.extraer_html.SinSesionGoogle("ERROR: no hay sesión de Google")
    monkeypatch.setattr(ps, "_resenas_de", sin_sesion)
    bd = BDFalsa()
    ps.procesar_lugares(bd, [lugar("a", "Nunuka")])
    assert bd.estados[-1] == ("a", "pendiente", None)   # no es culpa del sitio: no queda en error


def test_un_sitio_cerrado_se_oculta_sin_pasar_por_jev(analizados, fichas):
    bd = BDFalsa()
    ps.procesar_lugares(bd, [lugar("x", "Cerrado Ya")])
    assert analizados == [] and bd.estados[-1] == ("x", "cerrado", None)



# ---------------------------------------------------------------- Análisis por adelantado (--lote)

class ClasifFalso:
    """clasificar_restaurantes_jev sin Jev: cada análisis "gasta" 50.000 tokens (~0,002 $)."""
    PRECIO_USD_POR_MILLON_TOKENS = 0.042
    _tokens_entrada = 0
    MOTOR = "jev"


@pytest.fixture
def lote(monkeypatch, tmp_path):
    monkeypatch.setattr(ps, "GASTO_JEV", tmp_path / "gasto_jev.json")
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)
    monkeypatch.setitem(sys.modules, "clasificar_restaurantes_jev", ClasifFalso)
    estado = {"cola": [lugar(f"l{i}", f"Sitio {i}") for i in range(10)], "resultado": "analizado", "analizados": []}

    def procesar(bd, lugares):
        ClasifFalso._tokens_entrada += 50_000
        estado["analizados"] += [l["id"] for l in lugares]
    monkeypatch.setattr(ps, "procesar_lugares", procesar)

    class BD:
        def lugares_para_analizar(self, limite):
            sacados, estado["cola"] = estado["cola"][:limite], estado["cola"][limite:]
            return sacados

        def lugar_por_id(self, i):
            return {"estado_analisis": estado["resultado"]}
    return estado, BD()


def test_lote_para_al_llegar_al_tope(lote):
    estado, bd = lote
    l = ps.Lote(tope_usd=0.005, por_lote=1)     # ~2 análisis
    while l.uno(bd):
        pass
    assert estado["analizados"] == ["l0", "l1", "l2"] and ps.gastado_en_lote() >= 0.005
    assert ps.Lote(tope_usd=0.005, por_lote=1).uno(bd) is False                    # el gasto se recuerda entre ejecuciones


def test_lote_sin_tope_con_el_clasificador_local(lote, monkeypatch):
    estado, bd = lote
    monkeypatch.setattr(ClasifFalso, "MOTOR", "local")
    ps.GASTO_JEV.write_text('{"usd": 99}', encoding="utf-8")   # lo ya gastado en Jev no frena el análisis gratis
    assert ps.Lote(tope_usd=10, por_lote=1).uno(bd) and estado["analizados"] == ["l0"]


def test_lote_sin_nada_que_analizar_no_bloquea_las_fotos(lote):
    l = ps.Lote(tope_usd=10, por_lote=1)
    assert not l.uno(types.SimpleNamespace(lugares_para_analizar=lambda n: []))
    assert not l.toca() and l.pausa_hasta == 0   # espera para volver a mirar, pero no es descanso anti-robot


def test_lote_descansa_tras_cada_tanda(lote):
    estado, bd = lote
    l = ps.Lote(tope_usd=10, por_tanda=3, pausa_min=12, por_lote=1)
    while l.uno(bd):
        pass
    assert estado["analizados"] == ["l0", "l1", "l2"] and not l.toca()   # 3 y a descansar
    l.pausa_hasta = 0                                                   # pasado el descanso, sigue
    assert l.uno(bd) and estado["analizados"][-1] == "l3"


def test_lote_se_frena_si_falla_seguido(lote):
    estado, bd = lote
    estado["resultado"] = "error"
    l = ps.Lote(tope_usd=10, por_lote=1)
    while l.uno(bd):
        pass
    assert len(estado["analizados"]) == ps.MAX_ERRORES_SEGUIDOS and l.parado   # para y no sigue gastando


def test_lote_analiza_varios_a_la_vez(lote):
    estado, bd = lote
    llamadas = []
    procesar = ps.procesar_lugares
    ps.procesar_lugares = lambda b, lugares: llamadas.append(len(lugares)) or procesar(b, lugares)
    try:
        l = ps.Lote(tope_usd=10, por_tanda=8, por_lote=4)
        while l.uno(bd):
            pass
    finally:
        ps.procesar_lugares = procesar
    assert llamadas == [4, 4] and estado["analizados"] == [f"l{i}" for i in range(8)]   # 2 lotes de 4 y a descansar
    estado["resultado"], l.pausa_hasta = "error", 0
    assert l.uno(bd) and l.parado is False                                # 2 errores (quedan 2): aún no frena


def test_vigilar_atiende_antes_a_los_usuarios(monkeypatch, lote):
    estado, bd_lote = lote
    orden = []
    bd = BDFalsa()
    bd.lugares_para_analizar = bd_lote.lugares_para_analizar
    bd.lugar_por_id = bd_lote.lugar_por_id
    monkeypatch.setattr(ps, "cliente", lambda: bd)
    monkeypatch.setattr(ps, "procesar_explorar", lambda b: orden.append("usuarios"))
    monkeypatch.setattr(ps, "POR_LOTE", 1)
    procesar = ps.procesar_lugares

    def procesar_y_parar(b, lugares):
        procesar(b, lugares)
        orden.append("lote")
        if len(orden) >= 4:
            raise KeyboardInterrupt
    monkeypatch.setattr(ps, "procesar_lugares", procesar_y_parar)
    with pytest.raises(KeyboardInterrupt):
        ps.main(["--vigilar", "0.25", "--lote"])
    assert orden == ["usuarios", "lote", "usuarios", "lote"]           # antes lo pedido, luego uno por adelantado


def test_informe_de_espacio():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "obtener_datos"))
    import espacio
    lineas = espacio.informe({"base de datos": 450 * 1024 * 1024, "fotos": 100 * 1024 * 1024,
                              "tabla lugares": 30 * 1024 * 1024, "tabla visitas": 1024 * 1024})
    assert lineas[0].startswith("Base de datos: 450.0 MB de 500 MB (90%)") and "AVISO" in lineas[0]
    assert "AVISO" not in lineas[1] and lineas[3] == "  lugares: 30.0 MB"


def test_jev_abre_clientes_nuevos_tras_cerrarlos(monkeypatch):
    import clasificar_restaurantes_jev as clasif   # el procesador lo usa varias veces en el mismo proceso

    class ClienteFalso:
        cerrado = False

        def __init__(self, **kw):
            pass

        def close(self):
            self.cerrado = True
    monkeypatch.setattr(clasif, "TypeSafeClient", ClienteFalso)
    primero = clasif._cliente()
    clasif._cerrar_clientes()
    segundo = clasif._cliente()
    assert primero.cerrado and segundo is not primero and not segundo.cerrado
    clasif._cerrar_clientes()



def test_subir_fotos_las_reduce(monkeypatch, tmp_path):
    import io
    from PIL import Image
    Image.new("RGB", (900, 600), "orange").save(tmp_path / "casa-pepe.jpg", "JPEG")
    monkeypatch.setattr(ps.extraer_html, "IMAGENES_DIR", tmp_path)
    subidas = {}

    class BD:
        def subir_foto(self, archivo, contenido):
            subidas[archivo] = contenido
    filas = [{"imagen": "casa-pepe.jpg"}, {"imagen": "no-existe.jpg"}]
    ps.subir_fotos(BD(), filas)
    assert Image.open(io.BytesIO(subidas["casa-pepe.jpg"])).size == (320, 213)
    assert filas[1]["imagen"] is None


def test_reducir_fotos_del_almacenamiento(monkeypatch):
    import io
    from PIL import Image
    import espacio
    grande = io.BytesIO()
    Image.effect_noise((1200, 900), 100).convert("RGB").save(grande, "PNG")   # ruido en PNG: ocupa mucho
    subidas = {}

    class Respuesta:
        content = grande.getvalue()

        def raise_for_status(self):
            pass

    class BD:
        def fotos_en_storage(self):
            return [{"name": "grande.jpg", "size": len(Respuesta.content)}, {"name": "pequena.jpg", "size": 9000}]

        def url_foto(self, archivo):
            return "https://x/" + archivo

        def subir_foto(self, archivo, contenido):
            subidas[archivo] = contenido
    monkeypatch.setattr(espacio.requests, "get", lambda url, timeout: Respuesta())
    cuantas, mb = espacio.reducir_fotos(BD())
    assert cuantas == 1 and list(subidas) == ["grande.jpg"] and mb > 0   # la pequeña ni se descarga
    assert max(Image.open(io.BytesIO(subidas["grande.jpg"])).size) == 320


def test_config_r2(monkeypatch):
    import conexion_supabase as cs
    for campo in ("URL_PUBLICA",) + tuple(c.upper() for c in cs.CAMPOS_R2):
        monkeypatch.delenv(f"R2_{campo}", raising=False)
    completo = {"url_publica": "https://fotos.x", "cuenta": "c", "clave_id": "i", "clave_secreta": "s", "bucket": "b"}
    assert cs.config_r2({"r2": completo}) == ("https://fotos.x", {k: completo[k] for k in cs.CAMPOS_R2})
    assert cs.config_r2({"r2": {**completo, "clave_secreta": ""}}) == (None, None)   # incompleto: sigue en Supabase
    assert cs.config_r2({}) == (None, None)
    monkeypatch.setenv("R2_BUCKET", "otro")                                           # la variable manda
    assert cs.config_r2({"r2": completo})[1]["bucket"] == "otro"


def test_fotos_galeria_url_y_subida(monkeypatch):
    import fotos_galeria as fg
    assert fg.url_grande("https://lh3.googleusercontent.com/gps-cs-s/abc=w203-h152-k-no") == \
        "https://lh3.googleusercontent.com/gps-cs-s/abc=w800-h800-k-no"
    assert fg.url_grande("https://lh3.googleusercontent.com/gps-cs-s/abc").endswith("/abc=w800-h800-k-no")
    monkeypatch.setattr(fg, "descargar", lambda url: None if url == "rota" else b"jpg-" + url.encode())
    subidas = []

    class BD:
        def subir_foto(self, archivo, contenido):
            subidas.append((archivo, contenido))

    # la rota y la vacía no dejan hueco en la numeración
    assert fg.subir(BD(), 7, ["a", "rota", "", "b"]) == ["restaurantes/7/1.jpg", "restaurantes/7/2.jpg"]
    assert subidas == [("restaurantes/7/1.jpg", b"jpg-a"), ("restaurantes/7/2.jpg", b"jpg-b")]


def test_fotos_galeria_trabajar(monkeypatch):
    import asyncio
    import fotos_galeria as fg
    monkeypatch.setattr(fg, "ESPERA_S", (0, 0))
    monkeypatch.setattr(fg, "subir", lambda bd, rid, urls: [f"restaurantes/{rid}/{i}.jpg" for i in range(1, len(urls) + 1)])
    galerias = {"Con fotos": {"principal": "p", "comida": ["c1", "c2", "c3"], "ambiente": ["a"]},
                "Sin galería": {"principal": "p", "comida": [], "ambiente": []}}

    async def buscar(page, nombre, cerca=None):
        return nombre != "No existe"

    async def abrir(page, nombre):
        page.append(nombre)

    async def galeria(page):
        if page[-1] == "Rompe":
            raise RuntimeError("Google cambió algo")
        return galerias[page[-1]]

    monkeypatch.setattr(fg.extraer_resenas, "buscar_restaurante", buscar)
    monkeypatch.setattr(fg.extraer_resenas, "abrir_ficha_desde_resultados", abrir)
    monkeypatch.setattr(fg.extraer_resenas, "obtener_fotos_galeria", galeria)
    guardadas = {}

    class BD:
        def guardar_fotos(self, rid, archivos):
            guardadas[rid] = archivos

    g = fg.Galeria(BD())
    cola = [{"id": i, "nombre": n, "lat": 40.4, "lon": -3.7}
            for i, n in enumerate(["Con fotos", "Sin galería", "No existe", "Rompe"], 1)]
    asyncio.run(g.trabajar([], cola))
    assert guardadas == {1: [f"restaurantes/1/{i}.jpg" for i in range(1, 6)],   # principal + 3 comida + 1 ambiente
                         2: ["restaurantes/2/1.jpg"],                            # sin galería (sitio pequeño): la principal
                         3: []}                                                  # no está en Google: no se repite
    assert g.saltados == {4} and g.hechos == 2   # con error: se reintenta al reiniciar

    parar = asyncio.Event()
    parar.set()
    cola = [{"id": 9, "nombre": "Con fotos", "lat": None, "lon": None}]
    asyncio.run(g.trabajar([], cola, parar))        # el análisis ya acabó: no empieza otro
    assert 9 not in guardadas and len(cola) == 1
