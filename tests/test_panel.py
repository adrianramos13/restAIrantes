"""Panel del creador (panel/): cálculos puros con datos inventados y la página entera con AppTest."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "panel"))
import metricas as m  # noqa: E402
import vistas as v  # noqa: E402

AHORA = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)   # miércoles


def test_por_semana_agrupa_por_lunes_y_rellena_las_vacias():
    serie = m.por_semana(["2026-12-01T10:00:00+00:00", "2026-11-30T00:30:00+00:00", "2026-11-20T08:00:00Z", None],
                         semanas=3, ahora=AHORA)
    assert [str(d) for d in serie.index] == ["2026-11-16", "2026-11-23", "2026-11-30"]
    assert serie.tolist() == [1, 0, 2]


def test_por_dia_cuenta_los_ultimos_dias():
    serie = m.por_dia(["2026-12-02T09:00:00+00:00", "2026-12-02T10:00:00+00:00", "2026-11-01T10:00:00+00:00"],
                      dias=2, ahora=AHORA)
    assert serie.tolist() == [0, 2]


def test_resumen_restaurantes_cuenta_resenas_y_fotos():
    df = pd.DataFrame({"leidas": ["30", "5", None, "12"], "imagen": ["a.jpg", None, "c.jpg", "d.jpg"],
                       "fotos_en": ["2026-11-01", None, "2026-11-01", "2026-11-01"],
                       "fotos": [["1", "2", "3", "4", "5"], None, ["1"], None]})
    r = m.resumen_restaurantes(df)
    assert (r["total"], r["completos"], r["pocas_resenas"], r["sin_foto"]) == (4, 1, 2, 1)
    assert (r["galeria_pendiente"], r["galeria_incompleta"]) == (1, 2)
    assert m.tramos_resenas(df).to_dict() == {"0": 1, "1-5": 1, "6-9": 0, "10-19": 1, "20-29": 0, "30 o más": 1}


def _lugar(nombre, estado, hecho=None):
    return {"nombre": nombre, "estado_analisis": estado, "actualizado_en": hecho}


def test_resumen_solicitudes_espera_y_cola():
    df = pd.DataFrame([
        {"usuario": "a@x", "creado_en": "2026-12-01T10:00:00+00:00",
         "lugar": _lugar("Bar A", "analizado", "2026-12-01T12:00:00+00:00")},
        {"usuario": "b@x", "creado_en": "2026-12-01T11:00:00+00:00",
         "lugar": _lugar("Bar A", "analizado", "2026-12-01T12:00:00+00:00")},
        {"usuario": "a@x", "creado_en": "2026-12-02T09:00:00+00:00", "lugar": _lugar("Bar B", "pendiente")},
        {"usuario": "a@x", "creado_en": "2026-12-02T08:00:00+00:00", "lugar": _lugar("Bar C", "error")},
    ])
    res, tabla = m.resumen_solicitudes(df, ahora=AHORA)
    assert (res["solicitudes"], res["sitios"], res["personas"]) == (4, 3, 2)
    assert (res["esperando"], res["hechos"], res["fallidos"]) == (1, 1, 1)
    assert res["espera_mediana_h"] == 2.0          # desde la primera solicitud
    assert res["espera_max_actual_h"] == 3.0
    assert tabla["Sitio"].tolist() == ["Bar B", "Bar C", "Bar A"]
    assert "usuario" not in tabla.columns          # los correos no salen


def test_usuarios_cuenta_personas_distintas_y_activas():
    r = {"perfiles": pd.DataFrame({"usuario": ["A@x", "b@x"]}),
         "listas": pd.DataFrame({"usuario": ["a@x"], "estado": ["lista"], "actualizado_en": ["2026-10-01T00:00:00Z"]}),
         "deslizados": pd.DataFrame({"usuario": ["b@x"], "gusta": [True], "creado_en": ["2026-11-30T00:00:00Z"]}),
         "auth": pd.DataFrame({"correo": ["c@x"], "creado": ["2026-11-10T00:00:00Z"],
                               "ultima_entrada": ["2026-11-10T00:00:00Z"], "confirmado": [False]})}
    assert m.usuarios(r, ahora=AHORA) == {"total": 3, "activos_7d": 1, "activos_30d": 2, "con_lista": 1,
                                          "cuentas_email": 1, "sin_confirmar": 1}


def test_sin_datos_no_falla():
    assert m.resumen_restaurantes(None)["total"] == 0
    assert m.resumen_solicitudes(pd.DataFrame())[0]["sitios"] == 0
    assert m.usuarios({})["total"] == 0
    assert m.resumen_match(None)["me_gusta_pct"] is None
    assert m.guardados(None) == {}


def test_resumen_match_y_guardados():
    swipes = pd.DataFrame({"usuario": ["a", "a", "b", "b"], "gusta": [True, False, False, False]})
    assert m.resumen_match(swipes) == {"swipes": 4, "personas": 2, "me_gusta_pct": 25.0}
    assert m.guardados(pd.DataFrame({"restaurante_id": [7, 7, 3]})) == {7: 2, 3: 1}


# ---------------- la página ----------------

class _Usuario(dict):
    def __init__(self, correo):
        super().__init__({"email": correo} if correo else {})
        self.is_logged_in = bool(correo)


def _datos_falsos():
    secreto, fecha = "secreto@correo.es", "2026-12-01T10:00:00Z"
    return {
        "_errores": [], **{f"lugares_{e}": 10 for e in m.ESTADOS_LUGAR}, "sin_ficha": 0, "sin_verificar": 2,
        "restaurantes": pd.DataFrame({"id": [1, 2], "leidas": ["30", "4"], "imagen": ["a", None],
                                      "fotos_en": [None, None], "fotos": [None, None]}),
        "analizados_30d": pd.DataFrame({"actualizado_en": [fecha]}),
        "solicitudes": pd.DataFrame([{"usuario": secreto, "creado_en": fecha,
                                      "lugar": _lugar("Bar Pepe", "pendiente")}]),
        "listas": pd.DataFrame({"usuario": [secreto], "estado": ["lista"], "actualizado_en": [fecha]}),
        "en_listas": pd.DataFrame({"restaurante_id": [1, 1, 2]}),
        "perfiles": pd.DataFrame({"usuario": [secreto], "alias": [None], "zona": [None]}),
        "visitas": pd.DataFrame({"usuario": [secreto], "restaurante_id": [1], "nota": [4.5], "comentario": ["Riquísimo"],
                                 "anadido_por": [None], "creado_en": [fecha]}),
        "deslizados": pd.DataFrame({"usuario": [secreto], "restaurante_id": [2], "gusta": [True], "creado_en": [fecha]}),
        "amistades": pd.DataFrame({"solicitante": [secreto], "destinatario": ["otro@correo.es"], "estado": ["aceptada"],
                                   "creado_en": [fecha]}),
        "eatlist": pd.DataFrame(), "auth": pd.DataFrame(),
        "denuncias": pd.DataFrame([{"denunciante": "otro@correo.es", "denunciado": secreto, "motivo": "ofensivo",
                                    "detalle": None, "contenido": "Comentario feo", "visita_id": 9, "revisada": False,
                                    "creado_en": fecha}]),
        "tamano": {"base de datos": 100 * 1024 ** 2, "fotos": 300 * 1024 ** 2},
    }


@pytest.fixture
def panel(monkeypatch):
    monkeypatch.setattr(m, "recoger", lambda base: _datos_falsos())
    monkeypatch.setattr(m, "nombres_top", lambda base, conteo, n=10: [("Casa Lucio", 2)])
    monkeypatch.setattr(m, "nombres", lambda base, ids: {i: f"Sitio {i}" for i in ids})

    def abrir(correo, seccion=None):
        monkeypatch.setattr(st, "user", _Usuario(correo))
        at = AppTest.from_file(str(RAIZ / "panel" / "panel.py"), default_timeout=60)
        at.secrets["supabase"] = {"url": "https://falso.supabase.co", "clave_servicio": "falsa"}
        at.secrets["auth"] = {"redirect_uri": "http://localhost:8501/oauth2callback"}
        at.secrets["panel"] = {"administradores": ["jefe@x.es"]}
        if seccion:
            at.query_params["s"] = seccion
        return at.run()
    return abrir


def _texto(at):
    """Todo lo que pinta la página: el HTML de st.html (tarjetas, gráficas, barra lateral) y el texto de Streamlit."""
    partes = [e.proto.body for e in at.get("html")] + [e.value for e in at.markdown] + [e.value for e in at.caption]
    return "\n".join(str(p) for p in partes)


def test_sin_sesion_pide_entrar(panel):
    at = panel(None)
    assert not at.exception
    assert [b.label for b in at.button] == ["Entrar con Google"]
    assert not at.metric


def test_otra_cuenta_no_entra(panel):
    at = panel("curioso@x.es")
    assert not at.exception
    assert "no tiene acceso" in at.error[0].value
    assert not at.metric


def test_el_administrador_ve_las_cuatro_secciones_sin_correos(panel):
    esperado = {None: ["Bar Pepe", ">Analizados<", 'href="?s=denuncias"'], "uso": ["Casa Lucio", ">Usuarios<"],
                "salud": [">Restaurantes<", "Supabase Storage"], "denuncias": ["Comentario feo", "1 sin revisar"]}
    for seccion, textos in esperado.items():
        at = panel("Jefe@x.es", seccion)
        assert not at.exception, seccion
        texto = _texto(at)
        assert all(t in texto for t in textos), (seccion, [t for t in textos if t not in texto])
        assert "secreto@correo.es" not in texto and "otro@correo.es" not in texto


def test_cada_detalle_trae_informacion_distinta_y_sin_correos(panel):
    esperado = {"usuarios": ["Con @usuario", "Sin confirmar el correo", "Persona", "Sin perfil"],
                "actividad": ["Activos hoy", "Qué hacen", "Los más activos"],
                "listas": ["Restaurantes por lista", "Tamaño de las listas", "Las listas más grandes"],
                "visitas": ["Qué días se sale a comer", "Últimas visitas", "Sitio 1"],
                "resenas": ["Nota media", "Últimos comentarios", "Riquísimo"],
                "amistades": ["Amigos de media", "Quién tiene más amigos"],
                "match": ["Los que más gustan", "Sitio 2", "Quién desliza más"]}
    for clave, textos in esperado.items():
        at = panel("jefe@x.es", "uso")
        at.query_params["d"] = clave
        at.run()
        assert not at.exception, clave
        texto = _texto(at)
        assert all(t in texto for t in textos), (clave, [t for t in textos if t not in texto])
        assert "secreto@correo.es" not in texto and 'href="?s=uso"' in texto   # «← Usuarios y uso»
    at = panel("jefe@x.es", "uso")
    texto = _texto(at)
    assert all(f'href="?s=uso&amp;d={d}' in texto for d in ("usuarios", "actividad&amp;p=7", "actividad&amp;p=30", "listas",
                                                          "visitas", "resenas", "amistades", "match"))


def test_actividad_y_listas():
    ahora = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    r = {"perfiles": pd.DataFrame({"usuario": ["a@x.es", "b@x.es"], "nombre": ["Ana", "Bea"], "alias": ["ana", None]}),
         "visitas": pd.DataFrame({"usuario": ["a@x.es"] * 3 + ["b@x.es"], "creado_en": ["2026-12-10T09:00:00Z"] * 2
                                  + ["2026-11-01T09:00:00Z", "2026-12-09T09:00:00Z"]}),
         "listas": pd.DataFrame({"id": [1, 2], "usuario": ["a@x.es", "b@x.es"], "estado": ["lista", "pendiente"],
                                 "actualizado_en": ["2026-10-01T09:00:00Z"] * 2}),
         "en_listas": pd.DataFrame({"lista_id": [1] * 12, "restaurante_id": range(12)})}
    a = m.actividad(r, 7, ahora)
    assert list(a["por_dia"].values[-2:]) == [1, 1] and a["personas"] == 2 and a["top"][0] == ("@ana", 2)
    assert dict(a["acciones"])["Visitas («He ido»)"] == 3
    li = m.listas_resumen(r)
    assert dict(li["estados"]) == {"Procesada": 1, "En cola": 1, "Analizándose": 0, "Error": 0, "Sin lista": 0}
    assert li["tramos"]["11-50"] == 1 and li["mayor"] == 12 and li["top"] == [("@ana", 12)]


def test_fichas_usuarios_cuentan_por_persona_sin_correos():
    r = {"perfiles": pd.DataFrame({"usuario": ["A@x.es", "b@x.es"], "nombre": ["Ana", "Bea"], "alias": ["ana", None],
                                   "zona": ["Sol", None]}),
         "listas": pd.DataFrame({"id": [7], "usuario": ["a@x.es"], "estado": ["lista"], "actualizado_en": ["2026-12-01T10:00:00Z"]}),
         "en_listas": pd.DataFrame({"lista_id": [7, 7, 7], "restaurante_id": [1, 2, 3]}),
         "visitas": pd.DataFrame({"usuario": ["a@x.es", "a@x.es"], "nota": [5, None], "comentario": [None, None],
                                  "creado_en": ["2026-12-02T10:00:00Z", "2026-12-01T10:00:00Z"]}),
         "amistades": pd.DataFrame({"solicitante": ["a@x.es"], "destinatario": ["b@x.es"], "estado": ["aceptada"],
                                    "creado_en": ["2026-12-01T10:00:00Z"]}),
         "dispositivos": pd.DataFrame({"usuario": ["b@x.es", "b@x.es"], "plataforma": ["ios", "android"],
                                       "visto_en": ["2026-12-03T10:00:00Z", "2026-11-01T10:00:00Z"]}),
         "auth": pd.DataFrame({"correo": ["b@x.es"], "creado": ["2026-11-01T10:00:00Z"], "ultima_entrada": [None],
                               "confirmado": [True]})}
    df = m.fichas_usuarios(r)
    assert list(df["Usuario"]) == ["Bea", "@ana"]   # Bea abrió la app el 3: la más reciente primero
    bea, ana = df.iloc[0], df.iloc[1]
    assert (ana["Restaurantes"], ana["Visitas"], ana["Reseñas"], ana["Amigos"], ana["Cuenta"], ana["Zona"]) == (3, 2, 1, 1, "Google", "sí")
    assert (bea["Móvil"], bea["Cuenta"], bea["Amigos"], bea["Lista"]) == ("android + ios", "Email", 1, "Sin lista")
    assert "x.es" not in df.to_csv()
    assert m.fichas_usuarios({}).empty


def test_seccion_desconocida_va_a_analisis(panel):
    at = panel("jefe@x.es", "<script>")
    assert not at.exception and "Bar Pepe" in _texto(at) and "<script>" not in _texto(at)


def test_vistas_escapan_el_texto_de_los_usuarios():
    malo = '<img src=x onerror="alert(1)">'
    html = v.tabla([{"Sitio": malo, "Estado": "pendiente"}], ["Sitio", "Estado"], estado="Estado")
    html += v.barras_h([(malo, 3)]) + v.denuncia({"Reseña denunciada": malo, "Motivo": malo})
    assert 'onerror="alert' not in html and "&lt;img src=x onerror=" in html   # las <img> propias son los SVG


def test_vistas_cambio_y_tope_del_eje():
    assert v.cambio([4, 5]) == ("+25 %", "verde") and v.cambio([4, 2]) == ("-50 %", "rojo")
    assert v.cambio([0, 3]) == (None, "neutra") and v.cambio([7]) == (None, "neutra")
    assert [v._redondo(x) for x in (1, 3, 7, 10, 34, 120)] == [1, 5, 10, 10, 50, 200]
    assert "data:image/svg+xml" in v.columnas(["a", "b"], [("x", [0, 0], "rayas")])   # todo a cero no rompe


def test_denuncias_pendientes_con_alias_y_sin_las_revisadas():
    perfiles = pd.DataFrame({"usuario": ["a@x.es", "b@x.es"], "alias": ["ana", None]})
    df = pd.DataFrame([{"denunciante": "a@x.es", "denunciado": "b@x.es", "motivo": "spam", "revisada": False,
                        "creado_en": "2026-12-02T10:00:00Z", "contenido": "Compra aquí"},
                       {"denunciante": "b@x.es", "denunciado": "a@x.es", "motivo": "acoso", "revisada": True,
                        "creado_en": "2026-12-01T10:00:00Z"}])
    [fila] = m.denuncias_pendientes(df, perfiles)
    assert fila["Por"] == "@ana" and fila["Denunciado"] == "(sin @alias)" and fila["Motivo"] == "Spam o publicidad"
    assert m.denuncias_pendientes(None, None) == []


def test_detalles_de_visitas_resenas_amistades_y_match():
    ahora = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    r = {"perfiles": pd.DataFrame({"usuario": ["a@x.es", "b@x.es"], "nombre": ["Ana", "Bea"], "alias": ["ana", None]}),
         "visitas": pd.DataFrame({"usuario": ["a@x.es", "b@x.es", "b@x.es"], "restaurante_id": [1, 1, 2],
                                  "nota": [5, 4, None], "comentario": ["Top", None, " "], "anadido_por": [None, "a@x.es", None],
                                  "creado_en": ["2026-12-07T13:00:00Z", "2026-12-08T13:00:00Z", "2026-12-09T13:00:00Z"]}),
         "amistades": pd.DataFrame({"solicitante": ["a@x.es", "a@x.es"], "destinatario": ["b@x.es", "c@x.es"],
                                    "estado": ["aceptada", "pendiente"], "creado_en": ["2026-12-01T10:00:00Z"] * 2}),
         "deslizados": pd.DataFrame({"usuario": ["a@x.es"] * 3, "restaurante_id": [5, 6, 5], "gusta": [True, False, True],
                                     "creado_en": ["2026-12-09T10:00:00Z"] * 3})}
    vd = m.visitas_detalle(r)
    assert (vd["total"], vd["personas"], vd["restaurantes"], vd["en_grupo"]) == (3, 2, 2, 1)
    assert vd["dias"][0] == 1 and vd["top"][0] == (1, 2) and vd["ultimas"][0]["persona"] == "Bea"
    rd = m.resenas_detalle(r)
    assert (rd["con_nota"], rd["media"], rd["con_comentario"]) == (2, 4.5, 1) and rd["mejores"] == [(1, 4.5, 2)]
    assert rd["comentarios"][0]["comentario"] == "Top" and rd["notas"][-1] == 1
    ad = m.amistades_detalle(r, ahora)
    assert (ad["aceptadas"], ad["pendientes"], ad["pendientes_viejas"], ad["con_amigos"]) == (1, 1, 1, 2)
    md = m.match_detalle(r, ahora)
    assert md["gustan"] == [(5, 2)] and md["rechazados"] == [(6, 1)] and md["top"] == [("@ana", 3)]
