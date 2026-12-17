"""
Procesa las listas que los usuarios piden desde la app ("Mi lista" en modo multiusuario) y los
restaurantes sueltos que piden analizar desde "Explorar" (tabla lugares, supabase/009_lugares.sql).

Para cada lista: la descarga de Google Maps (con TU sesión de Google, que es la que enseña los
precios), reutiliza los restaurantes que ya están en el catálogo compartido (solo refresca nota,
precio, cocina y si está cerrado: no se vuelven a analizar ni cuestan nada) y analiza los nuevos
con los scripts de siempre: foto (extraer_html.py), reseñas (extraer_resenas.py) y clasificación
con Jev (clasificar_restaurantes_jev.py). Al final guarda la lista del usuario en Supabase.
Los de Explorar pasan por lo mismo, pero se buscan en Google Maps por sus coordenadas y lo que de una
lista saldría en la lista (nota, precio, cocina, foto) se lee de su ficha.

Para que vaya solo, una tarea de Windows lo arranca con --vigilar al iniciar sesión (ver el README).

USO (desde la raíz del proyecto):
    python obtener_datos/procesar_solicitudes.py           # las listas pendientes
    python obtener_datos/procesar_solicitudes.py --todas   # vuelve a procesar todas (para refrescarlas)

REQUISITOS:
    - Credenciales de Supabase (ver conexion_supabase.py).
    - Sesión de Google guardada: la primera vez se abre Chrome para que inicies sesión.
    - TYPESAFE_API_KEY (solo si hay restaurantes nuevos que clasificar).
    - Chrome visible: no lo cierres mientras trabaja.
"""

import argparse
import asyncio
import json
import math
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
from bs4 import BeautifulSoup

import extraer_html
import extraer_resenas
import verificar_lugares
from conexion_supabase import cliente, datos

# Datos que enseña la propia lista y pueden cambiar con el tiempo: se refrescan en los
# restaurantes que ya están en el catálogo, sin volver a analizarlos.
CAMPOS_DE_LA_LISTA = ("Puntuación", "Nº Reseñas", "Rango de precios", "Tipo de cocina", "Imagen URL")


class ErrorLista(Exception):
    """Fallo de una lista concreta: se marca con error y se sigue con las demás."""


def descargar_filas(enlace):
    html = asyncio.run(extraer_html._descargar_html_lista(enlace))
    return extraer_html.extraer_restaurantes(BeautifulSoup(html, "lxml"))


def datos_actualizados(existente, fila_lista):
    nuevos = dict(existente.get("datos") or {})
    for campo in CAMPOS_DE_LA_LISTA:
        if fila_lista.get(campo) not in ("", None):
            nuevos[campo] = datos.valor_para_json(fila_lista[campo])
    nuevos["Estado"] = fila_lista.get("Estado") or ""   # si ya no sale "Cerrado...", es que ha reabierto
    return nuevos


PESTANAS = 4   # restaurantes a la vez al sacar reseñas (--pestanas); si Google pone pegas, bajar a 1
MAPS = "https://www.google.com/maps?hl=es"
GALERIA = None   # fotos_galeria.Galeria con --vigilar, R2 y la 015: saca fotos extra a la vez que se analiza


async def _resenas_de(nombres, pestanas=None, cercas=None):
    """Reseñas (hasta 30) de cada restaurante, con TU sesión de Google (sin sesión, Google Maps
    solo enseña ~5 por sitio) y en varias pestañas a la vez. Devuelve las filas en el orden de
    `nombres`, igual que si se hicieran de uno en uno. `cercas`: (lat, lon) de cada uno, para
    buscarlo alrededor de ese punto (Explorar) en vez de en Madrid."""
    from playwright.async_api import async_playwright
    pendientes = list(enumerate(zip(nombres, cercas or [None] * len(nombres)), start=1))
    por_indice = {}
    async with async_playwright() as p:
        contexto = await extraer_html._abrir_chrome_con_sesion(p)
        primera = contexto.pages[0] if contexto.pages else await contexto.new_page()
        await primera.goto(MAPS, wait_until="load")
        await extraer_html._asegurar_sesion(primera, MAPS)
        paginas = [primera] + [await contexto.new_page() for _ in range(max(1, pestanas or PESTANAS) - 1)]

        async def trabajador(page):
            while pendientes:   # cada pestaña coge el siguiente restaurante libre
                i, (nombre, cerca) = pendientes.pop(0)
                por_indice[i] = await extraer_resenas.procesar_restaurante(page, nombre, i, len(nombres), cerca)

        acabado = asyncio.Event()

        async def analisis():
            try:
                await asyncio.gather(*(trabajador(pagina) for pagina in paginas))
            finally:
                acabado.set()

        tareas = [analisis()]
        if GALERIA:   # a la vez, en otra pestaña: fotos de los restaurantes que aún no las tienen
            from fotos_galeria import PESTANAS_MIENTRAS
            fotos = [await contexto.new_page() for _ in range(PESTANAS_MIENTRAS)]
            tareas.append(GALERIA.mientras(fotos, acabado))
        await asyncio.gather(*tareas)
        await contexto.close()
    return [fila for i in sorted(por_indice) for fila in por_indice[i]]


def analizar_nuevos(filas, resenas=None):
    """Restaurantes que no están en el catálogo -> filas del catálogo, con el proceso de siempre
    (foto, reseñas y Jev) sobre excels temporales: no se toca excels/. `resenas`: si ya se han
    sacado (Explorar, junto con su ficha), no se vuelven a sacar."""
    import clasificar_restaurantes_jev as clasif
    con_jev = clasif.MOTOR == "jev"
    if con_jev and not os.environ.get("TYPESAFE_API_KEY"):
        raise ErrorLista("falta la variable de entorno TYPESAFE_API_KEY para clasificar los restaurantes nuevos")

    import time
    t0 = time.time()
    extraer_html.descargar_imagenes(filas)   # rellena "Imagen archivo" y deja cada foto en imagenes/
    t_fotos = time.time()
    if resenas is None:
        resenas = asyncio.run(_resenas_de([f["Nombre"] for f in filas]))
    t_resenas = time.time()
    print(f"  Tiempos: fotos {t_fotos - t0:.0f} s | reseñas {t_resenas - t_fotos:.0f} s "
          f"({(t_resenas - t_fotos) / max(1, len(filas)):.0f} s por restaurante, {PESTANAS} pestañas)")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        extraer_html.guardar_excel(filas, tmp / "v1.xlsx")
        pd.DataFrame(resenas).to_excel(tmp / "v2.xlsx", index=False)
        clasif.RESTAURANTES_XLSX, clasif.RESENAS_XLSX, clasif.SALIDA_XLSX = tmp / "v1.xlsx", tmp / "v2.xlsx", tmp / "salida.xlsx"
        try:
            rest, preparadas = clasif.cargar_y_preparar(None)
        except SystemExit:   # ninguna reseña útil (p. ej. solo direcciones sueltas): sin clasificación
            return datos.filas_catalogo_desde_excel(clasif.cargar_restaurantes_base(),
                                                     pd.DataFrame(columns=datos.COLUMNAS_PLATOS))
        if con_jev:
            clasif._comprobar_conexion()
        clasif.ejecutar(SimpleNamespace(reiniciar=False, hilos=clasif.HILOS_DEFECTO, verbose=False), rest, preparadas)
        if con_jev:
            clasif._cerrar_clientes()
        df_rest = pd.read_excel(tmp / "salida.xlsx", sheet_name="Restaurantes")
        df_platos = pd.read_excel(tmp / "salida.xlsx", sheet_name="Platos mencionados")
    return datos.filas_catalogo_desde_excel(df_rest, df_platos)


def subir_fotos(bd, filas_catalogo):
    for fila in filas_catalogo:
        ruta = extraer_html.IMAGENES_DIR / (fila["imagen"] or "")
        if fila["imagen"] and ruta.is_file():
            contenido = ruta.read_bytes()   # reducida, para que quepan miles en el almacenamiento gratuito
            bd.subir_foto(fila["imagen"],
                          verificar_lugares.reducir_foto(contenido, verificar_lugares.LADO_FOTO_RESTAURANTE) or contenido)
        else:
            fila["imagen"] = None


def procesar_lista(bd, lista):
    """Descarga y guarda la lista de un usuario. Devuelve un resumen; lanza ErrorLista si falla."""
    enlace = (lista.get("enlace") or "").strip()
    if not datos.enlace_lista_valido(enlace):   # se abre con TU sesión de Google: solo Google Maps
        raise ErrorLista("el enlace no es de una lista de Google Maps")
    bd.marcar(lista["id"], "procesando")

    filas = descargar_filas(enlace)
    if not filas:
        raise ErrorLista("la lista no tiene ningún restaurante (¿es una lista compartida de Google Maps?)")
    claves = [datos.clave_restaurante(f["Nombre"]) for f in filas]
    existentes = bd.restaurantes_por_clave(claves)

    actualizados, nuevos, vistas = [], [], set()
    for clave, fila in zip(claves, filas):
        if not clave or clave in vistas:
            continue
        vistas.add(clave)
        if clave in existentes:
            e = existentes[clave]
            actualizados.append({"clave": clave, "datos": datos_actualizados(e, fila),
                                 "platos": e.get("platos") or [], "imagen": e.get("imagen")})
        else:
            nuevos.append(fila)

    print(f"  {len(vistas)} restaurantes: {len(actualizados)} ya en el catálogo, {len(nuevos)} nuevos.")
    catalogo_nuevo = analizar_nuevos(nuevos) if nuevos else []
    subir_fotos(bd, catalogo_nuevo)
    ids = bd.guardar_restaurantes(actualizados + catalogo_nuevo)
    de_google = list(dict.fromkeys(ids[c] for c in claves if c in ids))   # orden de Google, sin repetidos
    # + los que le gustaron deslizando en «Food match», al final: no están en su lista de Google Maps
    bd.reemplazar_lista(lista["id"], de_google + bd.gustados_fuera(lista["usuario"], de_google))
    resumen = f"{len(vistas)} restaurantes ({len(catalogo_nuevo)} nuevos)"
    bd.marcar(lista["id"], "lista", resumen)
    return resumen


# ----------------------------- Explorar: restaurantes sueltos -----------------------------

MISMO_SITIO_M = 300   # un restaurante del catálogo con el mismo nombre y a menos de esto es el mismo sitio


def _metros(lat1, lon1, lat2, lon2):
    dy = (lat1 - lat2) * 111_320
    dx = (lon1 - lon2) * 111_320 * math.cos(math.radians(lat1))
    return math.hypot(dx, dy)


def es_el_mismo_sitio(restaurante, lugar):
    d = restaurante.get("datos") or {}
    if d.get("Latitud") is None or d.get("Longitud") is None:
        return False
    return _metros(float(d["Latitud"]), float(d["Longitud"]), lugar["lat"], lugar["lon"]) <= MISMO_SITIO_M


def fila_desde_ficha(lugar, filas_resenas):
    """La fila "de lista" (como las de extraer_html.extraer_restaurantes) de un lugar de Explorar, con lo
    leído de su ficha de Google Maps; si Google no da la cocina, la categoría de Overture."""
    f = filas_resenas[0] if filas_resenas else {}
    return {"Nombre": lugar["nombre"], "Puntuación": f.get("Rating Google"),
            "Nº Reseñas": f.get("Ficha nº reseñas") or f.get("Nº reseñas Google"),
            "Rango de precios": f.get("Ficha precio") or "",
            "Tipo de cocina": f.get("Ficha cocina") or lugar.get("categoria") or "",
            "Estado": f.get("Ficha estado") or "", "Imagen URL": f.get("Ficha foto") or ""}


def procesar_lugares(bd, lugares):
    """Analiza los lugares pedidos desde Explorar y los enlaza con su restaurante del catálogo. Si ya estaba
    (mismo nombre y sitio, p. ej. de la lista de alguien), solo se enlaza: ni se analiza ni se paga."""
    claves = {l["id"]: datos.clave_restaurante(l["nombre"]) for l in lugares}
    existentes = bd.restaurantes_por_clave(list(claves.values()))
    a_analizar, nombres = [], set()
    for l in lugares:
        e = existentes.get(claves[l["id"]])
        if e and es_el_mismo_sitio(e, l):
            bd.marcar_lugar(l["id"], "analizado", e["id"])
        elif claves[l["id"]] not in nombres:   # el clasificador cruza por nombre: un repetido, en la próxima vuelta
            nombres.add(claves[l["id"]])
            a_analizar.append(l)
    for l in a_analizar:
        bd.marcar_lugar(l["id"], "procesando")
    print(f"  {len(lugares)} pedidos: {len(lugares) - len(a_analizar)} ya en el catálogo o repetidos, "
          f"{len(a_analizar)} a analizar.")
    if not a_analizar:
        return
    try:
        _analizar_lugares(bd, a_analizar, claves, existentes)
    except KeyboardInterrupt:
        for l in a_analizar:
            bd.marcar_lugar(l["id"], "pendiente", mensaje="interrumpido; se volverá a intentar")
        raise
    except extraer_html.SinSesionGoogle as e:   # culpa del Chrome, no del sitio: siguen en cola y se reintentan
        print(f"  {e}")
        for l in a_analizar:
            bd.marcar_lugar(l["id"], "pendiente", mensaje="sin sesión de Google; se volverá a intentar")
    except (Exception, SystemExit) as e:   # que no se queden en "procesando" para siempre
        print(f"  ERROR: {e}")
        for l in a_analizar:
            bd.marcar_lugar(l["id"], "error", mensaje=str(e)[:300])


def _analizar_lugares(bd, lugares, claves, existentes):
    resenas = asyncio.run(_resenas_de([l["nombre"] for l in lugares], cercas=[(l["lat"], l["lon"]) for l in lugares]))
    por_nombre = {}
    for r in resenas:
        por_nombre.setdefault(r["Restaurante"], []).append(r)
    encontrados, filas = [], []
    for l in lugares:
        suyas = por_nombre.get(l["nombre"], [])
        if not suyas or suyas[0].get("Estado") == "NO ENCONTRADO":
            bd.marcar_lugar(l["id"], "error", mensaje="No se ha encontrado en Google Maps")
            continue
        if suyas[0].get("Estado") == "CERRADO":   # deja de salir en Explorar
            bd.marcar_lugar(l["id"], "cerrado", mensaje="Cerrado permanentemente según Google Maps")
            continue
        encontrados.append(l)
        filas.append(fila_desde_ficha(l, suyas))
    if not filas:
        return
    catalogo = analizar_nuevos(filas, resenas=[r for r in resenas if r["Restaurante"] in {f["Nombre"] for f in filas}])
    # Mismo nombre que otro restaurante del catálogo pero en otro sitio (otra ciudad, otro local de una cadena):
    # clave propia, para no pisar el que ya hay.
    clave_final = {l["id"]: claves[l["id"]] + (f" @{l['id']}" if claves[l["id"]] in existentes else "")
                   for l in encontrados}
    renombrar = {claves[l["id"]]: clave_final[l["id"]] for l in encontrados}
    for fila in catalogo:
        fila["clave"] = renombrar.get(fila["clave"], fila["clave"])
    subir_fotos(bd, catalogo)
    ids = bd.guardar_restaurantes(catalogo)
    for l in encontrados:
        if clave_final[l["id"]] in ids:
            bd.marcar_lugar(l["id"], "analizado", ids[clave_final[l["id"]]])
        else:
            bd.marcar_lugar(l["id"], "error", mensaje="No se ha podido analizar")
    print(f"  Analizados {sum(clave_final[l['id']] in ids for l in encontrados)} de {len(lugares)}.")


def lugares_pendientes(bd):
    """Los de Explorar por analizar ([] si aún no se ha ejecutado supabase/009_lugares.sql)."""
    try:
        return bd.lugares_pendientes()
    except datos.ErrorSupabase as e:
        print(f"(Explorar: no se pueden leer los restaurantes pedidos: {str(e)[:120]})")
        return []


def procesar_explorar(bd):
    lugares = lugares_pendientes(bd)
    if lugares:
        print(f"\n=== Explorar: {len(lugares)} restaurantes pedidos ===")
        procesar_lugares(bd, lugares)


# ----------------------------- Análisis por adelantado (--lote) -----------------------------

GASTO_JEV = Path(__file__).resolve().parent.parent / "origen" / "gasto_jev.json"   # lo gastado en el lote (en .gitignore)
POR_LOTE = 20                  # sitios que se analizan juntos (un Chrome, reseñas en paralelo): mucho más rápido que de 1 en 1
POR_TANDA = 80                 # sitios seguidos antes de descansar
PAUSA_MIN = 8                  # descanso entre tandas, para no parecer un robot ante Google
ESPERA_ENTRE_S = (5, 20)       # espera al azar entre uno y otro
RESCATE_CADA_S = 600          # cada cuánto se rescata lo que se quedó en "procesando" (p. ej. se cortó la red al guardarlo)
MAX_ERRORES_SEGUIDOS = 5       # más seguidos: Google pone pegas o se ha perdido la sesión -> se para el lote


def gastado_en_lote():
    try:
        return float(json.loads(GASTO_JEV.read_text(encoding="utf-8"))["usd"])
    except (OSError, ValueError, KeyError):
        return 0.0


class Lote:
    """Analiza por adelantado, de POR_LOTE en POR_LOTE, los sitios de Descubrir mejor valorados en Google (su ficha
    rápida), para que su ficha completa esté ya cuando alguien los abra. Con tope de gasto en Jev (se acumula entre
    ejecuciones), tandas con descanso y freno si empiezan a fallar. Entre lote y lote, el bucle de --vigilar atiende
    antes lo que piden los usuarios."""

    def __init__(self, tope_usd, por_tanda=POR_TANDA, pausa_min=PAUSA_MIN, por_lote=None):
        self.tope_usd, self.por_tanda, self.pausa_min = tope_usd, por_tanda, pausa_min
        self.por_lote = por_lote or POR_LOTE
        self.en_tanda, self.pausa_hasta, self.errores_seguidos, self.parado = 0, 0.0, 0, False
        self.mirar_hasta = 0.0   # sin nada que analizar: no es descanso anti-robot, las fotos pueden seguir

    def toca(self):
        import clasificar_restaurantes_jev as clasif   # con el clasificador local no se gasta: sin tope
        sin_tope = clasif.MOTOR == "local" or gastado_en_lote() < self.tope_usd
        ahora = time.monotonic()
        return not self.parado and ahora >= self.pausa_hasta and ahora >= self.mirar_hasta and sin_tope

    def uno(self, bd):
        """Analiza el siguiente. Devuelve si ha hecho algo (si no, toca esperar: descanso, tope o nada que hacer)."""
        if not self.toca():
            return False
        siguientes = bd.lugares_para_analizar(self.por_lote)
        if not siguientes:
            print("Por adelantado: no queda ninguno con ficha rápida por analizar. Se vuelve a mirar en 1 h.")
            self.mirar_hasta = time.monotonic() + 3600   # el comprobador de GitHub va añadiendo fichas rápidas
            return False
        import clasificar_restaurantes_jev as clasif   # para contar los tokens de Jev
        antes = clasif._tokens_entrada
        procesar_lugares(bd, siguientes)   # todos juntos: un solo Chrome y las reseñas en varias pestañas a la vez
        gasto = gastado_en_lote() + (clasif._tokens_entrada - antes) / 1_000_000 * clasif.PRECIO_USD_POR_MILLON_TOKENS
        GASTO_JEV.parent.mkdir(parents=True, exist_ok=True)
        GASTO_JEV.write_text(json.dumps({"usd": round(gasto, 6)}), encoding="utf-8")
        for lugar in siguientes:
            estado = (bd.lugar_por_id(lugar["id"]) or {}).get("estado_analisis")
            self.errores_seguidos = self.errores_seguidos + 1 if estado == "error" else 0
            print(f"Por adelantado: {lugar['nombre']} -> {estado} · gastado {gasto:.2f} de {self.tope_usd:g} $")
        if self.errores_seguidos >= MAX_ERRORES_SEGUIDOS:
            print(f"Por adelantado: PARADO tras {MAX_ERRORES_SEGUIDOS} errores seguidos (¿Google pone pegas o se ha "
                  "perdido la sesión?). Revisa la sesión y reinicia la tarea.")
            self.parado = True
        elif clasif.MOTOR == "jev" and gasto >= self.tope_usd:
            print(f"Por adelantado: alcanzado el tope de {self.tope_usd:g} $ de Jev. Se para.")
        self.en_tanda += len(siguientes)
        if self.en_tanda >= self.por_tanda:
            self.en_tanda, self.pausa_hasta = 0, time.monotonic() + self.pausa_min * 60
            print(f"Por adelantado: descanso de {self.pausa_min:g} min.")
        else:
            time.sleep(random.uniform(*ESPERA_ENTRE_S))
        return True


def main(argv=None):
    global PESTANAS
    parser = argparse.ArgumentParser(description="Procesa las listas pedidas desde la app.")
    parser.add_argument("--todas", action="store_true", help="vuelve a procesar todas las listas, no solo las pendientes")
    parser.add_argument("--vigilar", type=float, metavar="MINUTOS", nargs="?", const=10,
                        help="no termina: cada MINUTOS (10 por defecto) procesa las listas pendientes que haya")
    parser.add_argument("--pestanas", type=int, default=PESTANAS,
                        help=f"restaurantes a la vez al sacar reseñas (por defecto {PESTANAS}; 1 si Google pone pegas)")
    parser.add_argument("--sin-ventana", action="store_true",
                        help="Chrome sin ventana (para la tarea de Windows); la sesión de Google tiene que estar ya iniciada")
    parser.add_argument("--lote", action="store_true",
                        help="con --vigilar: cuando no hay nada pedido, analiza por adelantado los mejor valorados")
    parser.add_argument("--tope-usd", type=float, default=10, help="tope de gasto en Jev del --lote (por defecto 10 $)")
    args = parser.parse_args(argv)
    PESTANAS = max(1, args.pestanas)
    extraer_html.SIN_VENTANA = args.sin_ventana

    bd = cliente()
    if args.vigilar:
        sys.stdout.reconfigure(line_buffering=True)   # que origen/procesador.log (la tarea de Windows) se vea al momento
        print(f"Vigilando lo pendiente cada {args.vigilar:g} min (Ctrl+C para parar)...")
        # ponytail: supone un solo procesador; si lanzas otro --vigilar a la vez, repetiría lo que el primero tiene a medias
        print(f"Rescatados {bd.rescatar_interrumpidos()} análisis que se quedaron a medias.")
        lote = Lote(args.tope_usd) if args.lote else None
        global GALERIA
        if bd.r2 and bd.con_fotos_extra():   # fotos extra: solo a R2 (en Supabase no cabrían)
            import fotos_galeria
            GALERIA = fotos_galeria.Galeria(bd)
            print("Fotos extra: activadas (a la vez que el análisis y cuando el procesador esté libre).")
        else:
            print("Fotos extra: desactivadas (faltan R2 o supabase/015_fotos_extra.sql).")
        if lote:
            import clasificar_restaurantes_jev as clasif
            if clasif.MOTOR == "local":
                print("Por adelantado: activado, con el clasificador local (gratis, sin tope).")
            else:
                print(f"Por adelantado: activado, con tope de {args.tope_usd:g} $ (gastado hasta ahora: "
                      f"{gastado_en_lote():.2f} $).")
        rescate = time.monotonic()
        while True:
            hecho = False
            try:   # lo que piden los usuarios va siempre antes que el análisis por adelantado
                if time.monotonic() - rescate > RESCATE_CADA_S:   # entre análisis, nada debería estar "procesando"
                    rescate = time.monotonic()
                    if rescatados := bd.rescatar_interrumpidos():
                        print(f"Rescatados {rescatados} análisis que se quedaron a medias.")
                pendientes = bd.listas_pendientes()
                if pendientes:
                    procesar_varias(bd, pendientes)
                procesar_explorar(bd)
                hecho = bool(lote) and lote.uno(bd)
                en_descanso = bool(lote) and time.monotonic() < lote.pausa_hasta   # el descanso anti-robot vale para todo
                if not hecho and GALERIA and not en_descanso:   # libre: fotos de los ya analizados
                    hecho = GALERIA.tanda()
            except Exception as e:   # p. ej. sin red un rato: se reintenta en la siguiente vuelta
                print(f"ERROR (se reintenta en {args.vigilar:g} min): {str(e)[:300]}")
            if not hecho:
                time.sleep(args.vigilar * 60)
    listas = bd.listas_con_enlace() if args.todas else bd.listas_pendientes()
    lugares = lugares_pendientes(bd)
    if listas:
        procesar_varias(bd, listas)
    else:
        print("No hay listas pendientes.")
    if lugares:
        print(f"\n=== Explorar: {len(lugares)} restaurantes pedidos ===")
        procesar_lugares(bd, lugares)


def procesar_varias(bd, listas):
    for lista in listas:
        print(f"\n=== {lista['usuario']} ===")
        try:
            print(f"  OK: {procesar_lista(bd, lista)}")
        except KeyboardInterrupt:
            bd.marcar(lista["id"], "pendiente", "interrumpido; se volverá a intentar")
            raise
        except (Exception, SystemExit) as e:   # SystemExit: p. ej. no se inició sesión en Google a tiempo
            print(f"  ERROR: {e}")
            try:
                bd.marcar(lista["id"], "error", str(e)[:300])
            except datos.ErrorSupabase:
                pass


if __name__ == "__main__":
    main()
