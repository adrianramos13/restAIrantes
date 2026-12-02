"""Alerta por correo cuando fallan análisis: cuenta los sitios de Descubrir que han pasado a «error» en las últimas
24 h y, si son más de UMBRAL, termina con error. Lo ejecuta .github/workflows/alertas.yml una vez al día, y GitHub
manda un correo cuando un workflow falla: ese correo es la alerta.

Uso: python obtener_datos/alertas.py [--horas 24] [--umbral 3]
Solo lee. Imprime nombres de sitios (son públicos), nunca correos ni claves: el registro de GitHub Actions es público."""
import argparse
import os
from datetime import datetime, timedelta, timezone

from conexion_supabase import cliente

UMBRAL = 3     # más de 3 errores nuevos = alerta
HORAS = 24
MAX_EN_LISTA = 20


def errores_recientes(base, horas, ahora=None):
    """[{nombre, mensaje, actualizado_en}] de los sitios que han pasado a «error» en las últimas `horas`."""
    desde = (ahora or datetime.now(timezone.utc)) - timedelta(hours=horas)
    return base._paginado("lugares", {"select": "nombre,mensaje,actualizado_en", "estado_analisis": "eq.error",
                                      "actualizado_en": f"gte.{desde.isoformat()}", "order": "actualizado_en.desc"},
                          1000)


def informe(errores, horas, umbral):
    """(hay_alerta, texto) para el registro y el resumen del workflow."""
    hay = len(errores) > umbral
    cabecera = (f"⚠️ {len(errores)} análisis con error en las últimas {horas} h (el límite es {umbral})." if hay else
                f"✅ {len(errores)} análisis con error en las últimas {horas} h (el límite es {umbral}).")
    lineas = [f"- {e.get('nombre') or '?'}: {(e.get('mensaje') or 'sin mensaje')[:150]}" for e in errores[:MAX_EN_LISTA]]
    if len(errores) > MAX_EN_LISTA:
        lineas.append(f"- … y {len(errores) - MAX_EN_LISTA} más")
    if hay:
        lineas.append("\nMíralo en el panel (pestaña Análisis) y en origen/procesador.log de tu ordenador.")
    return hay, "\n".join([cabecera, *lineas])


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--horas", type=int, default=HORAS)
    p.add_argument("--umbral", type=int, default=UMBRAL)
    args = p.parse_args()
    hay, texto = informe(errores_recientes(cliente(), args.horas), args.horas, args.umbral)
    print(texto)
    resumen = os.environ.get("GITHUB_STEP_SUMMARY")   # sale en la página de la ejecución, en GitHub
    if resumen:
        with open(resumen, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    if hay:
        raise SystemExit(1)   # el workflow falla -> GitHub te manda el correo


if __name__ == "__main__":
    main()
