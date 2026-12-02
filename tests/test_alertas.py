"""Alerta de análisis con error (obtener_datos/alertas.py)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "obtener_datos"))
import alertas  # noqa: E402


def _errores(n):
    return [{"nombre": f"Bar {i}", "mensaje": "No se ha encontrado en Google Maps"} for i in range(n)]


def test_hasta_el_umbral_no_hay_alerta():
    hay, texto = alertas.informe(_errores(3), 24, 3)
    assert not hay and texto.startswith("✅ 3")


def test_por_encima_del_umbral_hay_alerta_con_los_nombres():
    hay, texto = alertas.informe(_errores(4), 24, 3)
    assert hay and texto.startswith("⚠️ 4") and "- Bar 3: No se ha encontrado" in texto


def test_la_lista_se_corta():
    _, texto = alertas.informe(_errores(25), 24, 3)
    assert "Bar 19" in texto and "Bar 20" not in texto and "y 5 más" in texto


def test_pide_solo_los_errores_recientes():
    pedido = {}

    class BD:
        def _paginado(self, tabla, params, limite):
            pedido.update(tabla=tabla, **params)
            return []
    alertas.errores_recientes(BD(), 24, ahora=datetime(2026, 12, 2, 7, tzinfo=timezone.utc))
    assert pedido["tabla"] == "lugares" and pedido["estado_analisis"] == "eq.error"
    assert pedido["actualizado_en"] == "gte.2026-12-01T07:00:00+00:00"


def test_main_falla_si_hay_alerta(monkeypatch, tmp_path):
    resumen = tmp_path / "resumen.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumen))
    monkeypatch.setattr(alertas, "cliente", lambda: None)
    monkeypatch.setattr(alertas, "errores_recientes", lambda base, horas: _errores(5))
    monkeypatch.setattr(sys, "argv", ["alertas.py"])
    with pytest.raises(SystemExit) as salida:
        alertas.main()
    assert salida.value.code == 1
    assert "⚠️ 5" in resumen.read_text(encoding="utf-8")
