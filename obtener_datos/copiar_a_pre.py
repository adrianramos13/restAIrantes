"""
Copia una zona del catálogo de PRODUCCIÓN a PREPRODUCCIÓN, para probar con datos reales.

Solo copia el catálogo compartido (tablas `restaurantes` y `lugares`): nunca nada de usuarios (perfiles, listas,
visitas, amigos...). Origen = el secrets.toml que le pases con --origen (por defecto, el de la carpeta de producción
`../restAIrantes`); destino = la base de datos de ESTA carpeta (su .streamlit/secrets.toml o SUPABASE_URL y
SUPABASE_CLAVE_SERVICIO), que tiene que ser la de preproducción. Se puede relanzar: actualiza lo que ya estaba.

    python obtener_datos/copiar_a_pre.py --probar                     # solo cuenta lo que copiaría
    python obtener_datos/copiar_a_pre.py                              # Madrid centro, 3 km
    python obtener_datos/copiar_a_pre.py --lat 40.45 --lon -3.69 --radio-km 2

Las fotos no se copian: cada fila guarda su ruta (restaurantes/<id>/1.jpg) y se leen de la URL pública de R2 que
tenga preproducción. Para verlas, apunta su R2_URL_PUBLICA / [r2] url_publica al bucket de producción (solo lectura).
"""

import argparse
import tomllib
from pathlib import Path

from conexion_supabase import RAIZ, cliente, datos

ORIGEN_POR_DEFECTO = RAIZ.parent / "restAIrantes" / ".streamlit" / "secrets.toml"
COLUMNAS_RESTAURANTE = ("clave", "datos", "platos", "imagen", "fotos", "fotos_en")   # sin id ni lat/lon/cocina (generadas)
EN_COLA = ("pendiente", "procesando")   # en preproducción no hay procesador: se quedarían esperando para siempre
POR_PETICION = 500
MADRID = (40.4168, -3.7038)


def fila_restaurante(fila):
    return {c: fila.get(c) for c in COLUMNAS_RESTAURANTE}


def fila_lugar(fila, ids_nuevos):
    """El lugar con su restaurante_id traducido al de preproducción; suelto y sin analizar si no se copió."""
    nuevo = ids_nuevos.get(fila.get("restaurante_id"))
    copia = {**fila, "restaurante_id": nuevo}
    estado = copia.get("estado_analisis")
    if estado in EN_COLA or (estado == "analizado" and nuevo is None):
        copia["estado_analisis"] = "sin_analizar"
    return copia


def bd_de(ruta):
    """Supabase del [supabase] de ese secrets.toml."""
    if not ruta.is_file():
        raise SystemExit(f"ERROR: no encuentro {ruta}. Pásale el secrets.toml de producción con --origen.")
    s = tomllib.loads(ruta.read_text(encoding="utf-8")).get("supabase", {})
    if not (s.get("url") and s.get("clave_servicio")):
        raise SystemExit(f"ERROR: {ruta} no tiene [supabase] url y clave_servicio.")
    return datos.Supabase(s["url"], s["clave_servicio"])


def copiar_restaurantes(destino, filas):
    """Crea o actualiza por clave. Devuelve {id en producción: id en preproducción}."""
    id_de_clave = {f["clave"]: f["id"] for f in filas}
    nuevos = {}
    for lote in datos._lotes(filas, POR_PETICION):
        guardadas = destino._rest("POST", "restaurantes", params={"on_conflict": "clave", "select": "id,clave"},
                                  json=[fila_restaurante(f) for f in lote],
                                  prefer="resolution=merge-duplicates,return=representation")
        nuevos.update({id_de_clave[g["clave"]]: g["id"] for g in guardadas})
    return nuevos


def main(argv=None):
    p = argparse.ArgumentParser(description="Copia una zona del catálogo de producción a preproducción.")
    p.add_argument("--origen", type=Path, default=ORIGEN_POR_DEFECTO, help="secrets.toml de producción")
    p.add_argument("--lat", type=float, default=MADRID[0])
    p.add_argument("--lon", type=float, default=MADRID[1])
    p.add_argument("--radio-km", type=float, default=3.0)
    p.add_argument("--probar", action="store_true", help="solo cuenta lo que copiaría")
    a = p.parse_args(argv)

    origen, destino = bd_de(a.origen), cliente()
    if origen.url == destino.url:
        raise SystemExit("ERROR: origen y destino son la misma base de datos. Lánzalo desde la carpeta de "
                         "preproducción (restAIrantes-dev), cuyo secrets.toml apunta a usmea-pre.")
    la, lb, lo, lp = datos.caja_alrededor(a.lat, a.lon, a.radio_km)
    caja = f"(lat.gte.{la:.6f},lat.lte.{lb:.6f},lon.gte.{lo:.6f},lon.lte.{lp:.6f})"
    restaurantes = origen._paginado("restaurantes", {"select": "id," + ",".join(COLUMNAS_RESTAURANTE),
                                                     "order": "id", "and": caja}, 100_000)
    lugares = origen._paginado("lugares", {"select": "*", "order": "id", "and": caja}, 100_000)
    print(f"{origen.url} -> {destino.url}\nZona: {a.lat}, {a.lon} ± {a.radio_km} km: "
          f"{len(restaurantes)} restaurantes y {len(lugares)} lugares.")
    if a.probar:
        return
    ids_nuevos = copiar_restaurantes(destino, restaurantes)
    destino.guardar_lugares([fila_lugar(f, ids_nuevos) for f in lugares])
    print(f"Copiados: {len(ids_nuevos)} restaurantes y {len(lugares)} lugares.")


if __name__ == "__main__":
    main()
