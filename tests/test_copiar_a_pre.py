"""Copia del catálogo a preproducción (obtener_datos/copiar_a_pre.py), con bases de datos falsas en memoria."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "obtener_datos"))
import copiar_a_pre as cp  # noqa: E402


class BdFalsa:
    def __init__(self, url, restaurantes=(), lugares=()):
        self.url, self.tablas = url, {"restaurantes": list(restaurantes), "lugares": list(lugares)}
        self.escritas, self.siguiente_id = [], 1000

    def _paginado(self, tabla, params, limite):
        return list(self.tablas[tabla])

    def _rest(self, metodo, tabla, *, params=None, json=None, prefer=None):
        self.escritas.append(tabla)
        guardadas = []
        for fila in json:
            self.siguiente_id += 1
            guardadas.append({"id": self.siguiente_id, "clave": fila["clave"]})
        return guardadas

    def guardar_lugares(self, filas):
        self.escritas.append("lugares")
        self.tablas["lugares"] = filas


PROD = [{"id": 1, "clave": "bar-x", "datos": {"Nombre": "Bar X"}, "platos": [], "imagen": None,
         "fotos": ["restaurantes/1/1.jpg"], "fotos_en": "2026-12-01T10:00:00+00:00", "lat": 40.4, "cocina": "Tapas"}]
LUGARES = [{"id": "L1", "restaurante_id": 1, "estado_analisis": "analizado"},
           {"id": "L2", "restaurante_id": None, "estado_analisis": "pendiente"},
           {"id": "L3", "restaurante_id": 99, "estado_analisis": "analizado"},
           {"id": "L4", "restaurante_id": None, "estado_analisis": "sin_analizar"}]


def test_fila_restaurante_sin_columnas_generadas_ni_id():
    fila = cp.fila_restaurante(PROD[0])
    assert set(fila) == set(cp.COLUMNAS_RESTAURANTE)
    assert fila["fotos"] == ["restaurantes/1/1.jpg"]


def test_fila_lugar_traduce_ids_y_saca_de_la_cola():
    l1, l2, l3, l4 = (cp.fila_lugar(f, {1: 1001}) for f in LUGARES)
    assert (l1["restaurante_id"], l1["estado_analisis"]) == (1001, "analizado")
    assert l2["estado_analisis"] == "sin_analizar"            # en pre no hay procesador
    assert (l3["restaurante_id"], l3["estado_analisis"]) == (None, "sin_analizar")   # su restaurante no se copió
    assert l4["estado_analisis"] == "sin_analizar"


@pytest.fixture
def bases(monkeypatch, tmp_path):
    origen, destino = BdFalsa("https://prod", PROD, LUGARES), BdFalsa("https://pre")
    monkeypatch.setattr(cp, "bd_de", lambda ruta: origen)
    monkeypatch.setattr(cp, "cliente", lambda: destino)
    return origen, destino


def test_copia_solo_el_catalogo(bases):
    origen, destino = bases
    cp.main([])
    assert set(destino.escritas) == {"restaurantes", "lugares"}
    assert origen.escritas == []                               # producción solo se lee
    assert destino.tablas["lugares"][0]["restaurante_id"] == 1001


def test_probar_no_escribe(bases):
    _, destino = bases
    cp.main(["--probar"])
    assert destino.escritas == []


def test_se_niega_si_origen_y_destino_son_la_misma(bases, monkeypatch):
    origen, _ = bases
    monkeypatch.setattr(cp, "cliente", lambda: BdFalsa(origen.url))
    with pytest.raises(SystemExit):
        cp.main([])
