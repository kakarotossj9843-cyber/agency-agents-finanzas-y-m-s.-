"""Profundidad de una foto con Depth Anything V2 Small (Apache 2.0), sin conexión. Con ella el navegador mueve la cámara
dentro de la propia imagen: lo cercano se desplaza más que lo lejano."""
import hashlib
import os
import threading

from . import config, ff, voz

LADO = 518  # tamaño con el que se entrenó el modelo; los lados deben ser múltiplos de 14
MAXIMO = 2400
_uno = threading.Lock()


class ErrorFoto(Exception):
    pass


def modelo():
    return config.VOCES / "profundidad" / "model_quantized.onnx"


def motivo():
    """Por qué no se puede usar, o None."""
    if not modelo().is_file():
        return "falta el modelo de profundidad: cierra el programa y ejecuta «bash instalar.sh» en Termux"
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except Exception as e:  # noqa: BLE001 - una biblioteca nativa rota puede lanzar cualquier cosa
        return f"onnxruntime no funciona ({str(e)[:120]}): ejecuta «bash instalar.sh» en Termux"
    return None


def _guardar(ruta, escribir):
    tmp = ruta.with_name("tmp_" + ruta.name)
    escribir(tmp)
    os.replace(tmp, ruta)


def preparar(foto, carpeta, ej, prof=False):
    """Foto lista para el navegador o, con `prof`, su mapa de profundidad (blanco = cerca). Se guardan para no repetirlos."""
    with _uno:
        return (_mapa if prof else _imagen)(foto, carpeta, ej)


def _imagen(foto, carpeta, ej):
    carpeta.mkdir(parents=True, exist_ok=True)
    s = foto.stat()
    h = hashlib.sha256(f"1|{foto}|{s.st_size}|{s.st_mtime_ns}".encode()).hexdigest()[:16]
    img = carpeta / f"{h}.jpg"
    if not img.is_file():
        _guardar(img, lambda t: ej.ffmpeg(["-i", foto, "-vf", f"scale='min(iw,{MAXIMO})':'min(ih,{MAXIMO})':"
                                           "force_original_aspect_ratio=decrease:flags=lanczos", "-frames:v", 1,
                                           "-q:v", 2, t], [t]))
    return img


def _mapa(foto, carpeta, ej):
    img = _imagen(foto, carpeta, ej)
    prof = img.with_suffix(".png")
    if not prof.is_file():
        if m := motivo():
            raise ErrorFoto(f"No se puede animar la foto: {m}")
        _guardar(prof, lambda t: _calcular(img, t, ej))
    return prof


def _calcular(img, sal, ej):
    import numpy as np
    v = ff.sondear(img, ej=ej)["video"]
    k = min(LADO / min(v["w"], v["h"]), 770 / max(v["w"], v["h"]))
    w, h = (max(14, round(x * k / 14) * 14) for x in (v["w"], v["h"]))
    crudo = sal.with_suffix(".rgb")
    try:
        ej.ffmpeg(["-i", img, "-vf", f"scale={w}:{h}:flags=area,format=rgb24", "-frames:v", 1, "-f", "rawvideo", crudo], [crudo])
        x = np.fromfile(crudo, np.uint8).reshape(h, w, 3).astype(np.float32) / 255
        x = ((x - np.float32([0.485, 0.456, 0.406])) / np.float32([0.229, 0.224, 0.225])).transpose(2, 0, 1)[None]
        d = voz._sesion(modelo()).run(None, {"pixel_values": x})[0].squeeze()
        a, b = np.percentile(d, [0.5, 99.5])
        d = np.clip((d - a) / max(1e-6, b - a), 0, 1)
        # lo cercano se ensancha un poco para que su borde se mueva con él y no se quede pegado al fondo
        q = np.pad(d, 2, mode="edge")
        d = np.max([q[i:i + d.shape[0], j:j + d.shape[1]] for i in range(5) for j in range(5)], axis=0)
        (d * 255).round().astype(np.uint8).tofile(crudo)
        ej.ffmpeg(["-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{d.shape[1]}x{d.shape[0]}", "-i", crudo,
                   "-vf", "gblur=sigma=0.8", "-frames:v", 1, sal], [sal])
    finally:
        crudo.unlink(missing_ok=True)
