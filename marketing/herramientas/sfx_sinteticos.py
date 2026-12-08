"""Efectos de sonido generados por código (sin licencias): reels/public/usmea/sfx/<nombre>.wav, 44,1 kHz mono.
Uso: python sfx_sinteticos.py"""
import wave
from pathlib import Path

import numpy as np

TASA = 44100
SALIDA = Path(__file__).resolve().parent.parent / "reels" / "public" / "usmea" / "sfx"
rng = np.random.default_rng(7)


def t(seg: float) -> np.ndarray:
    return np.arange(int(seg * TASA)) / TASA


def paso_banda(x: np.ndarray, centro: np.ndarray, q: float = 4.0) -> np.ndarray:
    """Filtro resonante de 2 polos con frecuencia variable muestra a muestra (barridos de ruido)."""
    y, y1, y2 = np.zeros_like(x), 0.0, 0.0
    for i, (v, f) in enumerate(zip(x, centro)):
        w = 2 * np.pi * f / TASA
        r = 1 - w / (2 * q)
        y0 = v * (1 - r) + 2 * r * np.cos(w) * y1 - r * r * y2
        y[i], y2, y1 = y0, y1, y0
    return y


def envolvente(n: int, ataque: float, caida: float) -> np.ndarray:
    e = np.exp(-np.arange(n) / (caida * TASA))
    a = int(ataque * TASA)
    if a:
        e[:a] = np.linspace(0, 1, a)
    return e


def whoosh(seg: float = 0.42, f0: float = 300, f1: float = 3200) -> np.ndarray:
    x = rng.standard_normal(int(seg * TASA))
    p = np.linspace(0, 1, len(x))
    return paso_banda(x, f0 + (f1 - f0) * p ** 1.5, 3) * np.sin(np.pi * p) ** 1.5


def pop() -> np.ndarray:
    s = t(0.09)
    return np.sin(2 * np.pi * (700 * s - 2200 * s ** 2)) * envolvente(len(s), 0.002, 0.025)


def golpe() -> np.ndarray:
    s = t(0.35)
    cuerpo = np.sin(2 * np.pi * (95 * s - 60 * s ** 2)) * envolvente(len(s), 0.002, 0.09)
    clic = rng.standard_normal(len(s)) * envolvente(len(s), 0.0005, 0.008) * 0.5
    return np.tanh(2.2 * (cuerpo + clic))


def ding() -> np.ndarray:
    s = t(1.1)
    return (np.sin(2 * np.pi * 1318.5 * s) + 0.45 * np.sin(2 * np.pi * 2637 * s) * np.exp(-s * 6)
            + 0.25 * np.sin(2 * np.pi * 1975.5 * s)) * envolvente(len(s), 0.003, 0.35)


def notificacion() -> np.ndarray:
    a, b = t(0.07), t(0.12)
    return np.concatenate([np.sin(2 * np.pi * 988 * a) * envolvente(len(a), 0.002, 0.03), np.zeros(int(0.03 * TASA)),
                           np.sin(2 * np.pi * 1480 * b) * envolvente(len(b), 0.002, 0.05)])


def swipe() -> np.ndarray:
    return whoosh(0.22, 900, 5000)


def rayado() -> np.ndarray:
    s = t(0.45)
    x = paso_banda(rng.standard_normal(len(s)), 400 + 900 * np.abs(np.sin(2 * np.pi * 5.5 * s)), 6)
    return np.tanh(3 * x) * envolvente(len(s), 0.005, 0.25)


def olfateo() -> np.ndarray:
    piezas = []
    for _ in range(3):
        x = rng.standard_normal(int(0.09 * TASA))
        piezas += [paso_banda(x, np.full(len(x), 2500.0), 2) * np.sin(np.linspace(0, np.pi, len(x))),
                   np.zeros(int(0.05 * TASA))]
    return np.concatenate(piezas)


def guardar(nombre: str, x: np.ndarray) -> None:
    x = x / max(1e-9, np.abs(x).max()) * 0.89
    with wave.open(str(SALIDA / f"{nombre}.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TASA)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    SALIDA.mkdir(parents=True, exist_ok=True)
    for nombre, f in {"whoosh": whoosh, "pop": pop, "golpe": golpe, "ding": ding, "notificacion": notificacion,
                      "swipe": swipe, "rayado": rayado, "olfateo": olfateo}.items():
        x = f()
        assert np.isfinite(x).all() and np.abs(x).max() > 0, nombre
        guardar(nombre, x)
    print("efectos en", SALIDA)
