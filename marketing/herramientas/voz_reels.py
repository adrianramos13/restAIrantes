"""Voz con énfasis de Pimentón (edge-tts, gratis), tiempos por palabra, marcas para la imagen y apertura de la boca.

Lee edit/<id>/guion.json y escribe:
  reels/public/usmea/<id>/voz.wav            la locución
  reels/src/usmea/datos/<id>.json            palabras (con énfasis), marcas, boca por fotograma, duración
  edit/<id>/sfx.json                         efectos para master_audio.py --sfx (colocados en las marcas)

Uso: python voz_reels.py <id> [<id> ...]      (desde marketing/; caché en edit/<id>/voz_cache/)

Guion: {"duracion_min": 13, "cola": 2.4, "frases": [{"t": 0.1, "trozos": [{"texto": "¡Para!", "estilo": "grito",
"marca": "para"}, ...]}], "sfx": [{"marca": "para", "sonido": "golpe", "desfase": 0, "db": -6}]}
- Un trozo es un fragmento con su propia prosodia (edge-tts no acepta SSML con emociones: el énfasis sale de cambiar
  velocidad, tono y volumen entre trozos). "*palabra*" = palabra de énfasis en los subtítulos.
- "t" de una frase = no empieza antes de ese segundo; si no, va detrás de la anterior con PAUSA_FRASE.
"""
import asyncio
import hashlib
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import edge_tts
import imageio_ffmpeg
import numpy as np

RAIZ = Path(__file__).resolve().parent.parent
VOZ, TASA, FPS = "es-ES-AlvaroNeural", 24000, 30
# velocidad, tono, volumen por estilo: Pimentón tiene la base algo más aguda y rápida que la voz original
ESTILOS = {
    "normal":   ("+12%", "+16Hz", "+0%"),
    "rapido":   ("+30%", "+24Hz", "+0%"),
    "grito":    ("+20%", "+60Hz", "+20%"),   # más volumen deja picos que impiden llegar a -14 LUFS
    "pregunta": ("+14%", "+42Hz", "+0%"),
    "lento":    ("-10%", "+4Hz", "+0%"),
    "grave":    ("-4%", "-26Hz", "+0%"),
    "aburrido": ("-18%", "-38Hz", "-20%"),
}
PAUSA_TROZO, PAUSA_FRASE = 0.06, 0.25


async def _tts(texto: str, estilo: str, mp3: Path) -> list:
    rate, pitch, vol = ESTILOS[estilo]
    com = edge_tts.Communicate(texto, VOZ, rate=rate, pitch=pitch, volume=vol, boundary="WordBoundary")
    palabras = []
    with open(mp3, "wb") as f:
        async for c in com.stream():
            if c["type"] == "audio":
                f.write(c["data"])
            elif c["type"] == "WordBoundary":
                palabras.append((c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7, c["text"]))
    return palabras


def _limpio(s: str) -> str:
    return re.sub(r"[^\wáéíóúñü]", "", s.lower())


def trozo_audio(cache: Path, texto_marcado: str, estilo: str) -> tuple:
    """(muestras, palabras [(ini, fin, texto, énfasis)]) del trozo, sin silencio al principio ni al final."""
    texto = texto_marcado.replace("*", "")
    clave = f"{VOZ}|{ESTILOS[estilo]}|{texto}"
    nombre = hashlib.sha1(clave.encode()).hexdigest()[:12]
    mp3, wav, js = (cache / f"{nombre}.{e}" for e in ("mp3", "wav", "json"))
    if not js.exists():
        palabras = asyncio.run(_tts(texto, estilo, mp3))
        if not palabras:
            raise RuntimeError(f"edge-tts no devolvió palabras para «{texto}»")
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(mp3), "-ac", "1",
                        "-ar", str(TASA), str(wav)], check=True)
        js.write_text(json.dumps({"clave": clave, "palabras": palabras}, ensure_ascii=False), encoding="utf-8")
    palabras = json.loads(js.read_text(encoding="utf-8"))["palabras"]
    with wave.open(str(wav)) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    ini = max(0.0, palabras[0][0] - 0.04)
    audio = audio[int(ini * TASA):int((palabras[-1][1] + 0.12) * TASA)]
    # énfasis: las palabras que en el guion van entre asteriscos, en orden
    marcadas = [_limpio(t) for t in texto_marcado.split() if "*" in t]
    enfasis = set()
    for k, (_, _, p) in enumerate(palabras):
        if marcadas and _limpio(p) == marcadas[0]:
            enfasis.add(k)
            marcadas.pop(0)
    return audio, [(a - ini, b - ini, p, k in enfasis) for k, (a, b, p) in enumerate(palabras)]


def boca_por_fotograma(audio: np.ndarray, n: int) -> list:
    """Apertura 0..1 por fotograma según el volumen (RMS en dB): sube de golpe y baja en ~2 fotogramas."""
    paso = TASA // FPS
    out, prev = [], 0.0
    for i in range(n):
        v = audio[i * paso:(i + 1) * paso]
        db = 20 * np.log10(np.sqrt(np.mean(v ** 2)) + 1e-9) if len(v) else -90
        obj = float(np.clip((db + 40) / 22, 0, 1))
        prev = obj if obj > prev else prev * 0.45 + obj * 0.55
        out.append(round(prev, 3))
    return out


def construir(vid: str) -> None:
    carpeta = RAIZ / "edit" / vid
    guion = json.loads((carpeta / "guion.json").read_text(encoding="utf-8"))
    cache = carpeta / "voz_cache"
    cache.mkdir(exist_ok=True)
    piezas, palabras, marcas, t = [], [], {}, 0.0
    for frase in guion["frases"]:
        t = max(t + (PAUSA_FRASE if piezas else 0), frase.get("t", 0))
        for trozo in frase["trozos"]:
            audio, pals = trozo_audio(cache, trozo["texto"], trozo.get("estilo", "normal"))
            t += trozo.get("pausa_antes", 0)
            if "marca" in trozo:
                marcas[trozo["marca"]] = round(t, 3)
            piezas.append((t, audio))
            palabras += [{"text": p, "start": round(t + a, 3), "end": round(t + b, 3), "enfasis": e,
                          "seg": len(piezas)} for a, b, p, e in pals]
            t += len(audio) / TASA + PAUSA_TROZO
    fin_voz = t
    duracion = max(guion.get("duracion_min", 0), fin_voz + guion.get("cola", 2.0))
    voz = np.zeros(int(duracion * TASA) + 1, dtype=np.float32)
    for ini, a in piezas:
        voz[int(ini * TASA):int(ini * TASA) + len(a)] += a
    voz *= 0.89 / max(1e-6, float(np.abs(voz).max()))
    publico = RAIZ / "reels" / "public" / "usmea" / vid
    publico.mkdir(parents=True, exist_ok=True)
    with wave.open(str(publico / "voz.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TASA)
        w.writeframes((voz * 32767).astype(np.int16).tobytes())
    n = int(round(duracion * FPS))
    datos = {"id": vid, "fps": FPS, "duracion": round(duracion, 3), "fin_voz": round(fin_voz, 3),
             "palabras": palabras, "marcas": marcas, "boca": boca_por_fotograma(voz, n)}
    destino = RAIZ / "reels" / "src" / "usmea" / "datos"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / f"{vid}.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    sonidos = []
    for s in guion.get("sfx", []):
        if s["marca"] not in marcas:
            raise KeyError(f"{vid}: el efecto apunta a la marca «{s['marca']}», que no existe")
        sonidos.append({"file": str(RAIZ / "reels" / "public" / "usmea" / "sfx" / f"{s['sonido']}.wav"),
                        "at": round(max(0.0, marcas[s["marca"]] + s.get("desfase", 0)), 3), "start": 0.0,
                        "what": f"{s['sonido']} en {s['marca']}", **({"gain_db": s["db"]} if "db" in s else {})})
    (carpeta / "sfx.json").write_text(json.dumps({"below_voice_db": 12, "sounds": sonidos}, ensure_ascii=False,
                                                 indent=1), encoding="utf-8")
    assert all(a["start"] < a["end"] <= duracion for a in palabras) and len(datos["boca"]) == n
    print(f"{vid}: {duracion:.1f} s (voz hasta {fin_voz:.1f}), {len(palabras)} palabras, marcas: "
          + ", ".join(f"{k} {v:.2f}" for k, v in marcas.items()))


if __name__ == "__main__":
    for vid in sys.argv[1:]:
        construir(vid)
