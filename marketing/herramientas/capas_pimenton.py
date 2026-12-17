"""Parte el dibujo de Pimentón en dos capas para que hable: cuerpo (sin mandíbula) y mandíbula inferior, que gira
sobre la bisagra BISAGRA. Escribe reels/public/usmea/pimenton_{cuerpo,mandibula}.png y pimenton.json (geometría).
Uso: python capas_pimenton.py <mascota.png> [--prueba carpeta]  (la prueba pinta la boca a 0°, 7° y 14°)."""
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

AQUI = Path(__file__).parent
SALIDA = AQUI.parent / "reels" / "public" / "usmea"
# coordenadas del dibujo original (921×1443), medidas sobre la cuadrícula del hocico
BISAGRA = (395, 548)                 # donde se une la mandíbula a la cara
PUNTA = (762, 534)                   # punta del hocico
MANDIBULA = [BISAGRA, PUNTA, (762, 540), (560, 566), (392, 583), (380, 560)]   # incluye el trazo negro de abajo
INTERIOR, LABIO = (70, 6, 8, 255), (20, 14, 10, 255)


def capas(mascota):
    img = Image.open(mascota).convert("RGBA")
    mascara = Image.new("L", img.size, 0)
    ImageDraw.Draw(mascara).polygon(MANDIBULA, fill=255)
    mandibula = Image.new("RGBA", img.size, (0, 0, 0, 0))
    mandibula.paste(img, (0, 0), mascara)
    cuerpo = img.copy()
    cuerpo.paste((0, 0, 0, 0), (0, 0), mascara)
    return img, cuerpo, mandibula


def boca(cuerpo, mandibula, grados):
    """Lo mismo que hace el componente de Remotion: hueco oscuro + mandíbula girada (para la prueba)."""
    lienzo = cuerpo.copy()
    a = math.radians(grados)
    dx, dy = PUNTA[0] - BISAGRA[0], PUNTA[1] - BISAGRA[1]
    punta2 = (BISAGRA[0] + dx * math.cos(a) - dy * math.sin(a), BISAGRA[1] + dx * math.sin(a) + dy * math.cos(a))
    ImageDraw.Draw(lienzo).polygon([BISAGRA, PUNTA, punta2], fill=INTERIOR)
    lienzo.alpha_composite(mandibula.rotate(-grados, center=BISAGRA, resample=Image.BICUBIC))
    if grados > 0.5:
        d = ImageDraw.Draw(lienzo)
        d.line([BISAGRA, PUNTA], fill=LABIO, width=6)
        d.line([BISAGRA, punta2], fill=LABIO, width=6)
    return lienzo


if __name__ == "__main__":
    original, cuerpo, mandibula = capas(sys.argv[1])
    SALIDA.mkdir(parents=True, exist_ok=True)
    cuerpo.save(SALIDA / "pimenton_cuerpo.png")
    mandibula.save(SALIDA / "pimenton_mandibula.png")
    (SALIDA / "pimenton.json").write_text(json.dumps(
        {"ancho": original.width, "alto": original.height, "bisagra": BISAGRA, "punta": PUNTA}), encoding="utf-8")
    # cerrada debe quedar igual que el original
    cerrada = boca(cuerpo, mandibula, 0)
    distintos = sum(1 for p, q in zip(cerrada.getdata(), original.getdata()) if abs(p[3] - q[3]) > 8)
    assert distintos < 50, f"la boca cerrada no coincide con el dibujo ({distintos} píxeles)"
    if "--prueba" in sys.argv:
        carpeta = Path(sys.argv[sys.argv.index("--prueba") + 1])
        tira = Image.new("RGBA", (500 * 3, 320), (251, 247, 242, 255))
        for i, g in enumerate((0, 7, 14)):
            tira.alpha_composite(boca(cuerpo, mandibula, g).crop((300, 380, 800, 700)), (500 * i, 0))
        tira.save(carpeta / "boca_prueba.png")
    print("capas en", SALIDA)
