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


def test_una_denuncia_basta_para_avisar_y_va_en_el_asunto():
    hay, texto = alertas.informe(_errores(1), 24, 3, denuncias=2)
    assert hay and texto.startswith("⚠️ 2 denuncias") and "✅ 1 análisis" in texto


def test_pide_solo_los_errores_recientes():
    pedido = {}

    class BD:
        def _paginado(self, tabla, params, limite):
            pedido.update(tabla=tabla, **params)
            return []
    alertas.errores_recientes(BD(), 24, ahora=datetime(2026, 12, 2, 7, tzinfo=timezone.utc))
    assert pedido["tabla"] == "lugares" and pedido["estado_analisis"] == "eq.error"
    assert pedido["actualizado_en"] == "gte.2026-12-01T07:00:00+00:00"


ENTORNO = {"ALERTA_PARA": "yo@ejemplo.es", "GMAIL_USUARIO": "envia@ejemplo.es", "GMAIL_CLAVE_APP": "clave"}


class SMTPFalso:
    enviados = []

    def __init__(self, servidor, puerto, timeout):
        self.servidor = servidor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def login(self, usuario, clave):
        self.usuario = usuario

    def send_message(self, mensaje, from_addr, to_addrs):
        SMTPFalso.enviados.append((mensaje, to_addrs))


@pytest.mark.parametrize("para", ["", "a@x.es, b@x.es", "a@x.es;b@x.es", "no-es-un-correo"])
def test_solo_acepta_una_direccion(para):
    with pytest.raises(SystemExit):
        alertas.config_correo({**ENTORNO, "ALERTA_PARA": para})


def test_el_correo_va_solo_a_esa_direccion():
    SMTPFalso.enviados.clear()
    alertas.enviar_correo("⚠️ 5 análisis con error\n- Bar 0", *alertas.config_correo(ENTORNO), smtp=SMTPFalso)
    mensaje, destinatarios = SMTPFalso.enviados[0]
    assert destinatarios == ["yo@ejemplo.es"] and mensaje["To"] == "yo@ejemplo.es"
    assert mensaje["Cc"] is None and mensaje["Bcc"] is None
    assert "5 análisis con error" in mensaje["Subject"]


def _main(monkeypatch, tmp_path, n_errores):
    for clave, valor in ENTORNO.items():
        monkeypatch.setenv(clave, valor)
    resumen = tmp_path / "resumen.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(resumen))
    monkeypatch.setattr(alertas, "cliente", lambda: None)
    monkeypatch.setattr(alertas, "errores_recientes", lambda base, horas: _errores(n_errores))
    monkeypatch.setattr(alertas, "denuncias_sin_revisar", lambda base: 0)
    enviados = []
    monkeypatch.setattr(alertas, "enviar_correo", lambda texto, *correo: enviados.append(correo))
    monkeypatch.setattr(sys, "argv", ["alertas.py"])
    alertas.main()   # no termina con error: así GitHub no manda avisos a nadie más
    return enviados, resumen.read_text(encoding="utf-8")


def test_main_avisa_por_encima_del_umbral(monkeypatch, tmp_path):
    enviados, resumen = _main(monkeypatch, tmp_path, 5)
    assert enviados == [("yo@ejemplo.es", "envia@ejemplo.es", "clave")] and "⚠️ 5" in resumen


def test_main_no_avisa_si_no_pasa_del_umbral(monkeypatch, tmp_path):
    enviados, resumen = _main(monkeypatch, tmp_path, 3)
    assert enviados == [] and "✅ 3" in resumen
