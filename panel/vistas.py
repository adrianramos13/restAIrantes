"""HTML del panel (sin Streamlit): tarjetas de cristal, gráficas en SVG y la barra lateral. panel/estilo.css les da
estilo y panel/panel.py las pinta con st.html. Todo texto que pueda venir de usuarios (nombres de sitios, reseñas,
alias) pasa por html.escape: st.html no escapa nada."""
import base64
from html import escape
from math import pi

GRANATE, ROSA, TINTA, VERDE, NARANJA, ROJO = "#9E2236", "#E8A1A8", "#2A1015", "#1F9D6B", "#F2994A", "#E5484D"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
PALETA = ["#2BB3A3", "#E5677A", "#F2994A", "#7C5CE0", "#B4243A", "#5B5BD6", "#D6A33B", "#3E8ED0"]

# Iconos de trazo (estilo Lucide, 24×24)
_ICONOS = {
    "grafica": '<polyline points="3 17 9 11 13 15 21 7"/><polyline points="15 7 21 7 21 13"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
    "reloj": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
    "cola": '<line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/>'
            '<circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
    "cerrado": '<circle cx="12" cy="12" r="9"/><line x1="5.6" y1="5.6" x2="18.4" y2="18.4"/>',
    "usuarios": '<circle cx="9" cy="8" r="4"/><path d="M2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1"/>'
                '<path d="M16 3.5a4 4 0 0 1 0 8"/><path d="M19 14.5a6 6 0 0 1 3 5.5v1"/>',
    "rayo": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "pin": '<path d="M12 22s7-6.2 7-12a7 7 0 0 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="10" r="2.5"/>',
    "estrella": '<polygon points="12 2 15.1 8.3 22 9.3 17 14.1 18.2 21 12 17.8 5.8 21 7 14.1 2 9.3 8.9 8.3 12 2"/>',
    "corazon": '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21.2l8.8-8.8a5.5 5.5 0 0 0 0-7.8z"/>',
    "foto": '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/>',
    "bd": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.7 4 3 9 3s9-1.3 9-3V5"/><path d="M3 12c0 1.7 4 3 9 3s9-1.3 9-3"/>',
    "alerta": '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>'
              '<line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
    "lupa": '<circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.6" y2="16.6"/>',
    "salud": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "envio": '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4 20-7z"/>',
    "amigos": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="19" y1="8" x2="19" y2="14"/>'
              '<line x1="22" y1="11" x2="16" y2="11"/>',
}


def svg(contenido, ancho, alto, clase="", extra=""):
    """SVG como <img> con data URI: st.html quita las etiquetas <svg> al limpiar el HTML, las imágenes no."""
    codigo = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" width="{ancho}" height="{alto}" '
              f'font-family="Inter, system-ui, sans-serif">{contenido}</svg>')
    datos = base64.b64encode(codigo.encode("utf-8")).decode("ascii")
    return f'<img class="{clase}" src="data:image/svg+xml;base64,{datos}" alt=""{extra}>'


def icono(nombre, color=TINTA):
    return svg(f'<g fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
               f'{_ICONOS[nombre]}</g>', 24, 24, "icono")


def num(n):
    return "—" if n is None else f"{n:,}".replace(",", ".")


def cambio(valores):
    """(«+12 %», tono) comparando el último valor con el anterior; (None, "neutra") si no hay con qué comparar."""
    v = list(valores)
    if len(v) < 2 or not v[-2]:
        return None, "neutra"
    pct = round(100 * (v[-1] - v[-2]) / v[-2])
    return f"{'+' if pct >= 0 else ''}{pct} %", ("verde" if pct >= 0 else "rojo")


# ------------------------------------------------------------------ piezas
def chispa(valores, color):
    """Minigráfica de línea (sparkline) de 96×34."""
    v = [float(x) for x in valores]
    if len(v) < 2 or max(v) == min(v) == 0:
        return ""
    lo, hi = min(v), max(v)
    pts = " ".join(f"{4 + 88 * i / (len(v) - 1):.1f},{30 - 26 * ((x - lo) / (hi - lo) if hi > lo else .5):.1f}"
                   for i, x in enumerate(v))
    return svg(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" '
               f'stroke-linejoin="round"/>', 96, 34, "chispa")


def kpi(icono_, valor, etiqueta, pie="", pastilla=None, tono="neutra", serie=None, destacada=False, enlace=None):
    """Tarjeta de una cifra: icono, pastilla opcional (% de cambio), valor, etiqueta, detalle y minigráfica. Con
    `enlace` (p. ej. "?s=uso&d=usuarios") la tarjeta entera lleva a su detalle."""
    color = "#fff" if destacada else GRANATE
    p = f'<span class="pastilla {tono}">{escape(pastilla)}</span>' if pastilla else ""
    ver = '<span class="ver">Ver detalle →</span>' if enlace else ""
    tarjeta_ = (f'<div class="kpi{" destacada" if destacada else ""}"><div class="arriba"><span class="ico">'
                f'{icono(icono_, color)}</span>{p}</div><div class="valor">{escape(str(valor))}</div>'
                f'<div class="etq">{escape(etiqueta)}</div><div class="pie">{escape(pie)}</div>'
                f'{chispa(serie, color) if serie is not None else ""}{ver}</div>')
    return f'<a class="enlace" href="{escape(enlace)}" target="_self">{tarjeta_}</a>' if enlace else tarjeta_


def tarjeta(titulo, sub, cuerpo, derecha=""):
    return (f'<div class="tarjeta"><div class="cab"><div><h3>{escape(titulo)}</h3><div class="sub">{escape(sub)}</div>'
            f'</div>{derecha}</div>{cuerpo}</div>')


def rejilla(clase, *piezas):
    return f'<div class="rejilla {clase}">{"".join(piezas)}</div>'


_RAYAS = (f'<defs><pattern id="rayas" patternUnits="userSpaceOnUse" width="7" height="7" patternTransform="rotate(45)">'
          f'<rect width="7" height="7" fill="{ROSA}"/><line x1="0" y1="0" x2="0" y2="7" stroke="#B4354A" stroke-width="3"/>'
          f'</pattern></defs>')


def columnas(etiquetas, series, cada=1, alto=250):
    """Barras verticales en cápsula, apiladas si hay varias series: [(nombre, valores, "rayas"|"oscura")]. La primera
    va abajo. `cada`: rotular una de cada N columnas."""
    ancho, izq, abajo = 640, 34, 26
    n = len(etiquetas)
    totales = [sum(s[1][i] for s in series) for i in range(n)]
    tope = _redondo(max(totales + [1]))
    zona = alto - abajo - 10
    hueco = (ancho - izq) / max(n, 1)
    w = min(34, hueco * .55)
    partes = [_RAYAS]
    for k in range(5):   # rejilla y escala
        y = 10 + zona * k / 4
        partes.append(f'<line x1="{izq}" y1="{y:.1f}" x2="{ancho}" y2="{y:.1f}" stroke="rgba(42,16,21,.07)"/>'
                      f'<text x="{izq - 8}" y="{y + 4:.1f}" font-size="10" text-anchor="end" fill="rgba(42,16,21,.45)">'
                      f'{_corto(tope * (4 - k) / 4)}</text>')
    for i, etq in enumerate(etiquetas):
        x = izq + hueco * i + (hueco - w) / 2
        base = 10 + zona
        if totales[i] == 0:
            partes.append(f'<rect x="{x:.1f}" y="{base - 4:.1f}" width="{w:.1f}" height="4" rx="2" fill="rgba(42,16,21,.12)"/>')
        for nombre, valores, estilo in series:
            h = zona * valores[i] / tope
            if h <= 0:
                continue
            h_vis = max(h - 4, 3)   # 4 px de aire entre los tramos, como en el diseño
            relleno = "url(#rayas)" if estilo == "rayas" else TINTA
            partes.append(f'<rect x="{x:.1f}" y="{base - h:.1f}" width="{w:.1f}" height="{h_vis:.1f}" '
                          f'rx="{min(w / 2, h_vis / 2):.1f}" fill="{relleno}"/>')
            base -= h
        if i % cada == 0 or i == n - 1:
            partes.append(f'<text x="{x + w / 2:.1f}" y="{alto - 6}" font-size="10" text-anchor="middle" '
                          f'fill="rgba(42,16,21,.5)">{escape(str(etq))}</text>')
    leyenda = "".join(f'<span><i style="background:{ROSA if e == "rayas" else TINTA}"></i>{escape(nombre)}</span>'
                      for nombre, _, e in series) if len(series) > 1 else ""
    return ((f'<div class="leyenda">{leyenda}</div>' if leyenda else "")
            + svg("".join(partes), ancho, alto, "grafica"))


def _redondo(x):
    """El tope del eje: un número «bonito» (1, 2, 5 × 10^k) igual o por encima de x."""
    paso = 1
    while paso * 10 <= x:
        paso *= 10
    return next(m * paso for m in (1, 2, 5, 10) if m * paso >= x)


def _corto(v):
    return f"{v / 1000:.1f}k".replace(".0k", "k") if v >= 1000 else f"{v:g}"


def barras_h(filas, unidad="", formato=None):
    """Lista de barras horizontales: [(nombre, valor)], cada una con sus iniciales de color. `formato`: cómo se
    escribe el valor (por defecto, número entero con puntos de miles)."""
    if not filas:
        return '<div class="aviso">Aún no hay datos.</div>'
    tope = max(v for _, v in filas) or 1
    out = []
    for i, (nombre, valor) in enumerate(filas):
        color = PALETA[i % len(PALETA)]
        iniciales = "".join(p[0] for p in str(nombre).lstrip("@").split()[:2]).upper() or "?"
        out.append(f'<div class="hfila"><span class="ini" style="background:{color}">{escape(iniciales)}</span>'
                   f'<span class="nom" title="{escape(str(nombre))}">{escape(str(nombre))}</span><span class="pista">'
                   f'<span style="width:{100 * valor / tope:.1f}%;background:{color}"></span></span>'
                   f'<span class="num">{escape(formato(valor)) if formato else num(valor)}{escape(unidad)}</span></div>')
    return "".join(out)


def donut(partes, centro, sub):
    """Anillo con huecos entre tramos: [(nombre, valor, color)]."""
    total = sum(v for _, v, _ in partes) or 1
    r = 62
    c = 2 * pi * r
    hueco = 6 if sum(1 for _, v, _ in partes if v) > 1 else 0
    arcos, hecho = [], 0.0
    for _, valor, color in partes:
        largo = c * valor / total
        if largo > hueco:
            arcos.append(f'<circle cx="80" cy="80" r="{r}" fill="none" stroke="{color}" stroke-width="18" '
                         f'stroke-linecap="round" stroke-dasharray="{largo - hueco:.1f} {c:.1f}" '
                         f'stroke-dashoffset="{-hecho:.1f}" transform="rotate(-90 80 80)"/>')
        hecho += largo
    leyenda = "".join(f'<li><i style="background:{color}"></i>{escape(nombre)}<b>{num(valor)}</b></li>'
                      for nombre, valor, color in partes)
    anillo = (f'<circle cx="80" cy="80" r="{r}" fill="none" stroke="rgba(42,16,21,.06)" stroke-width="18"/>{"".join(arcos)}'
              f'<text x="80" y="80" text-anchor="middle" font-size="24" font-weight="800" fill="{TINTA}">{escape(centro)}</text>'
              f'<text x="80" y="99" text-anchor="middle" font-size="10" fill="rgba(42,16,21,.5)">{escape(sub)}</text>')
    return f'<div class="donut">{svg(anillo, 160, 160, "anillo")}<ul>{leyenda}</ul></div>'


def progreso(fraccion, texto):
    return (f'<div class="aviso">{escape(texto)}</div><div class="barra">'
            f'<span style="width:{100 * max(0.0, min(1.0, fraccion)):.1f}%"></span></div>')


def tabla(filas, columnas_, estado=None):
    """Tabla de cristal. `estado`: la columna que se pinta como pastilla de color."""
    if not filas:
        return '<div class="aviso">Nada por aquí todavía.</div>'
    cab = "".join(f"<th>{escape(c)}</th>" for c in columnas_)

    def celda(c, v):
        v = "" if v is None else str(v)
        return f'<td><span class="estado {escape(v)}">{escape(v)}</span></td>' if c == estado else f"<td>{escape(v)}</td>"
    cuerpo = "".join("<tr>" + "".join(celda(c, f.get(c)) for c in columnas_) + "</tr>" for f in filas)
    return f'<div class="tabla-caja"><table class="tabla"><thead><tr>{cab}</tr></thead><tbody>{cuerpo}</tbody></table></div>'


# ------------------------------------------------------------------ estructura
SECCIONES = [("PANEL", [("analisis", "Análisis", "grafica"), ("uso", "Usuarios y uso", "usuarios")]),
             ("DATOS", [("salud", "Salud de los datos", "salud")]),
             ("MODERACIÓN", [("denuncias", "Denuncias", "alerta")])]


def nav(activa, chapas, nombre):
    """Barra lateral: enlaces ?s=<sección> (la página se recarga; los datos vienen de la caché).
    chapas = {sección: (número, "" | "suave")}."""
    partes = ['<nav class="nav"><div class="marca"><span class="logo">U</span><div><b>Usmea</b>'
              '<small>Panel del creador</small></div></div>']
    for titulo, items in SECCIONES:
        partes.append(f'<div class="seccion">{titulo}</div>')
        for clave, texto, ico in items:
            n, tono = chapas.get(clave, (0, ""))
            chapa = f'<span class="chapa {tono}">{n}</span>' if n else ""
            partes.append(f'<a class="item{" activa" if clave == activa else ""}" href="?s={clave}" target="_self">'
                          f'{icono(ico, TINTA if clave == activa else "#FFEEE8")}{escape(texto)}{chapa}</a>')
    inicial = escape((nombre or "?")[0].upper())
    partes.append(f'<div class="yo"><span class="avatar">{inicial}</span><div><b>{escape(nombre or "Administrador")}</b>'
                  f'<small>Solo lectura</small></div></div></nav>')
    return "".join(partes)


def cabecera(titulo, sub, volver=None):
    """Título de la sección; `volver` = (enlace, texto) para las vistas de detalle."""
    atras = f'<a class="volver" href="{escape(volver[0])}" target="_self">← {escape(volver[1])}</a>' if volver else ""
    return f'<div class="cabecera">{atras}<h1>{escape(titulo)}</h1><p>{escape(sub)}</p></div>'


def denuncia(d):
    campos = "".join(f"<div><small>{escape(k)}</small>{escape(str(d.get(k) or '—'))}</div>"
                     for k in ("Fecha", "Motivo", "Denunciado", "Por"))
    resena = f'<blockquote>{escape(d["Reseña denunciada"])}</blockquote>' if d.get("Reseña denunciada") else ""
    detalle = f'<div class="aviso">Detalle: {escape(d["Detalle"])}</div>' if d.get("Detalle") else ""
    return (f'<div class="tarjeta denuncia"><div class="cab"><h3>Reseña denunciada</h3><span class="pastilla rojo">'
            f'ID visita {escape(str(d.get("ID visita") or "—"))}</span></div><div class="campos">{campos}</div>'
            f'{resena}{detalle}</div>')


# ------------------------------------------------------------------ tabla de personas
def fecha_corta(f):
    return "—" if f is None or f != f else f"{f.day} {MESES[f.month - 1]} {f.year}"   # f != f: NaT


def hace(f, ahora):
    """«hace 5 min», «hace 3 h», «ayer», «hace 4 días» o la fecha; `f` y `ahora` sin zona (hora de Madrid)."""
    if f is None or f != f:
        return "—"
    seg = (ahora - f).total_seconds()
    if seg < 60:
        return "ahora mismo"
    if seg < 3600:
        return f"hace {int(seg // 60)} min"
    if seg < 86400:
        return f"hace {int(seg // 3600)} h"
    dias = int(seg // 86400)
    return "ayer" if dias == 1 else (f"hace {dias} días" if dias < 30 else fecha_corta(f))


_CUENTA = {"Email": "verde", "Email sin confirmar": "naranja", "Google": "neutra"}
_LISTA = {"Procesada": "verde", "En cola": "naranja", "Analizándose": "naranja", "Error": "rojo", "Sin lista": "neutra"}


_CIFRAS = ("Visitas", "Reseñas", "Amigos", "Swipes", "Zona")
_ZONA = {True: "✓", False: '<span class="cero">—</span>'}


def _movil(texto):
    return "" if texto == "—" else f'<span class="pastilla neutra">{escape(texto)}</span>'


def _cifra(n):
    return f'<td class="cifra{" cero" if not n else ""}">{num(int(n))}</td>'


def tabla_personas(df, ahora):
    """Una fila por persona (las columnas de metricas.fichas_usuarios), con avatar, pastillas de color y la última
    actividad en lenguaje natural. Sin correos: fichas_usuarios no los trae."""
    if df.empty:
        return '<div class="tarjeta"><div class="vacio"><b>Nadie por aquí</b>Prueba con otra búsqueda.</div></div>'
    filas = []
    for f in df.to_dict("records"):
        nombre = f["Nombre"] or f["Usuario"]
        alias = f["Usuario"] if f["Usuario"].startswith("@") else ""
        color = PALETA[sum(map(ord, nombre)) % len(PALETA)]
        visto = f["Última actividad"]
        punto = ("" if visto != visto else
                 "vivo" if (ahora - visto).total_seconds() < 86400 else "reciente" if (ahora - visto).days < 7 else "")
        cuenta = "Sin confirmar" if f["Cuenta"] == "Email sin confirmar" else f["Cuenta"]
        sitios = f' <small>{num(f["Restaurantes"])} sitios</small>' if f["Restaurantes"] else ""
        movil = f["Móvil"].replace("ios", "iOS").replace("android", "Android")
        filas.append(
            f'<tr><td><div class="persona"><span class="avatar-p" style="background:{color}">{escape(nombre[0].upper())}</span>'
            f'<div><b>{escape(nombre)}</b><small>{escape(alias)}</small></div></div></td>'
            f'<td><span class="pastilla {_CUENTA.get(f["Cuenta"], "neutra")}">{escape(cuenta)}</span></td>'
            f'<td class="suave">{escape(fecha_corta(f["Alta"]))}</td>'
            f'<td><span class="punto {punto}"></span>{escape(hace(visto, ahora))}</td>'
            f'<td><span class="pastilla {_LISTA.get(f["Lista"], "neutra")}">{escape(f["Lista"])}</span>{sitios}</td>'
            + "".join(_cifra(f[c]) for c in ("Visitas", "Reseñas", "Amigos", "Swipes"))
            + f'<td>{_movil(movil)}</td><td class="cifra">{_ZONA[f["Zona"] == "sí"]}</td></tr>')
    cab = "".join(f'<th class="{"cifra" if c in _CIFRAS else ""}">{c}</th>'
                  for c in ("Persona", "Cuenta", "Alta", "Última actividad", "Lista", "Visitas", "Reseñas", "Amigos",
                            "Swipes", "Móvil", "Zona"))
    return (f'<div class="tarjeta personas"><div class="tabla-caja alta"><table class="tabla"><thead><tr>{cab}</tr></thead>'
            f'<tbody>{"".join(filas)}</tbody></table></div></div>')
