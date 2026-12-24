"""Notificaciones push: reglas de algoritmo/avisos.py y el script programado obtener_datos/notificaciones.py, con
una base de datos y un Expo falsos (sin red)."""

import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "algoritmo"))
sys.path.insert(0, str(RAIZ / "obtener_datos"))

import avisos  # noqa: E402
import notificaciones  # noqa: E402

LUNES_13 = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)      # lunes 13:00 en Madrid
MARTES_11 = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)     # martes 11:00 en Madrid
MARTES_3 = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)       # martes 03:00 en Madrid
TOKEN = "ExponentPushToken[{}xxxxxxxxxx]"


class ExpoFalso:
    """Responde como Expo: ok a todos menos a los tokens con «muerto», que ya no existen."""

    def __init__(self):
        self.lotes = []

    def post(self, url, json, timeout, headers):
        self.lotes.append(json)
        datos = [{"status": "error", "details": {"error": "DeviceNotRegistered"}} if "muerto" in m["to"]
                 else {"status": "ok", "id": "x"} for m in json]
        return type("R", (), {"raise_for_status": lambda s: None, "json": lambda s: {"data": datos}})()


class BDFalsa:
    def __init__(self, moviles, perfiles=None, con_lista=()):
        self.moviles, self.perfiles, self.con_lista = moviles, perfiles or {}, set(con_lista)
        self.enviados, self.borrados = set(), []

    def dispositivos(self, usuarios=None):
        return [m for m in self.moviles if usuarios is None or m["usuario"] in usuarios]

    def borrar_dispositivo(self, token, usuario=None):
        self.borrados.append(token)

    def perfiles_de(self, usuarios):
        return {u: p for u, p in self.perfiles.items() if u in usuarios}

    def tiene_restaurantes(self, usuario):
        return usuario in self.con_lista

    def avisos_enviados(self, tipo):
        return {(u, c) for t, u, c in self.enviados if t == tipo}

    def marcar_avisos(self, tipo, pares):
        self.enviados |= {(tipo, u, c) for u, c in pares}


def movil(usuario, visto="2026-12-08T09:00:00+00:00", token=None):
    return {"token": token or TOKEN.format(usuario.split("@")[0]), "usuario": usuario, "visto_en": visto}


def test_falta_config_alias_zona_y_lista():
    assert avisos.faltan_config(None, False) == ["alias", "zona", "lista"]
    assert avisos.faltan_config({"alias": "a", "zona": "Chueca"}, True) == []
    titulo, cuerpo, ruta = avisos.aviso_config(["alias", "lista"])
    assert "@usuario" in cuerpo and " y añadas restaurantes" in cuerpo and ruta == "/ajustes"


def test_aviso_de_comensales_con_y_sin_datos():
    assert avisos.aviso_invitacion("Ana", "ana", "Casa Pepe")[1] == \
        "Ana (@ana) dice que fuisteis juntos a Casa Pepe. ¿Lo confirmas?"
    titulo, cuerpo, ruta = avisos.aviso_invitacion(None, None, None)
    assert cuerpo.startswith("Alguien dice") and "un restaurante" in cuerpo and ruta == "/notificaciones"


def test_semanal_solo_lunes_desde_las_12_de_madrid():
    assert avisos.toca_semanal(LUNES_13)
    assert not avisos.toca_semanal(datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc))   # lunes 11:00
    assert not avisos.toca_semanal(MARTES_11)
    assert avisos.clave_semana(LUNES_13) == "2026-W50"


def test_inactivo_mira_el_movil_mas_reciente():
    moviles = [movil("a@x.es", "2026-11-20T10:00:00+00:00"), movil("a@x.es", "2026-12-01T10:00:00+00:00", "t2"),
               movil("b@x.es", "2026-11-20T10:00:00+00:00")]
    assert avisos.inactivos(moviles, MARTES_11) == {"b@x.es": "2026-11-20"}


def test_enviar_borra_tokens_muertos_y_cuenta_entregados():
    bd = BDFalsa([movil("a@x.es"), movil("b@x.es", token="ExponentPushToken[muertoxxxxxxx]")])
    expo = ExpoFalso()
    assert avisos.enviar(bd, {"a@x.es": avisos.AVISO_SEMANAL, "b@x.es": avisos.AVISO_SEMANAL}, sesion=expo) == {"a@x.es"}
    assert bd.borrados == ["ExponentPushToken[muertoxxxxxxx]"]
    assert expo.lotes[0][0]["data"] == {"ruta": "/comer"} and expo.lotes[0][0]["sound"] == "default"


def test_script_config_una_vez_y_no_de_madrugada():
    auth = [{"correo": "nuevo@x.es", "creado": "2026-12-06T09:00:00Z"},
            {"correo": "completo@x.es", "creado": "2026-12-06T09:00:00Z"},
            {"correo": "reciente@x.es", "creado": "2026-12-08T08:00:00Z"}]
    bd = BDFalsa([movil(u["correo"]) for u in auth],
                 perfiles={"completo@x.es": {"alias": "c", "zona": "Sol"}}, con_lista={"completo@x.es"})
    expo = ExpoFalso()
    assert notificaciones.ejecutar(bd, auth, MARTES_3, sesion=expo) == {}
    assert notificaciones.ejecutar(bd, auth, MARTES_11, sesion=expo)["config"] == (1, 1)
    assert [m["to"] for m in expo.lotes[0]] == [TOKEN.format("nuevo")]
    assert ("config", "completo@x.es", "unica") in bd.enviados   # ya lo tenía todo: no se le vuelve a mirar
    assert notificaciones.ejecutar(bd, auth, MARTES_11, sesion=expo)["config"] == (0, 0)


def test_script_semanal_una_por_semana_y_simulacion_no_manda():
    bd = BDFalsa([movil("a@x.es"), movil("b@x.es")])
    expo = ExpoFalso()
    assert notificaciones.ejecutar(bd, [], LUNES_13, simular=True, sesion=expo)["semanal"] == (2, 0)
    assert expo.lotes == [] and bd.enviados == set()
    assert notificaciones.ejecutar(bd, [], LUNES_13, sesion=expo)["semanal"] == (2, 2)
    assert notificaciones.ejecutar(bd, [], LUNES_13, sesion=expo)["semanal"] == (0, 0)
