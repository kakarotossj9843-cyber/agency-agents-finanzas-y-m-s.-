"""Control de calidad: mide el archivo final de verdad (lo decodifica entero)."""
import re
import wave
from array import array

from . import config, ff, subs


def _rms(w, a, b):
    """Nivel RMS (0-1) entre dos instantes de un WAV mono de 16 bits."""
    hz = w.getframerate()
    ini = max(0, min(w.getnframes(), int(a * hz)))
    w.setpos(ini)
    m = array("h", w.readframes(max(0, int(b * hz) - ini)))[::4]
    return (sum(x * x for x in m) / len(m)) ** 0.5 / 32768 if m else 0.0


def sincronia(plan, voz_wav):
    """Comprueba que cada frase suena en su ventana y que entre escenas hay silencio."""
    fallos, n = [], 0
    with wave.open(str(voz_wav)) as w:
        for e in plan["escenas"]:
            if not e["wav"]:
                continue
            for f in e["frases"]:
                n += 1
                if _rms(w, e["voz_en"] + f["a"], e["voz_en"] + f["b"]) < 0.004:
                    fallos.append(f"{e['id']}: no se oye «{f['texto'][:40]}»")
            if _rms(w, e["inicio"], e["voz_en"] - 0.02) > 0.01:
                fallos.append(f"{e['id']}: la voz invade la transición")
    return n, fallos


def revisar(archivo, plan, formato, calidad, voz_wav, silencio, ej, borrador=False):
    """Devuelve {"ok", "pruebas": [{prueba, ok, detalle, tipo}]}; tipo = video | audio | texto."""
    W, H = config.medidas(formato, calidad)
    pr = []

    def anotar(prueba, ok, detalle, tipo):
        pr.append({"prueba": prueba, "ok": bool(ok), "detalle": detalle, "tipo": tipo})

    try:
        s = ff.sondear(archivo, contar=True, ej=ej)
    except ff.ErrorFF as e:
        anotar("Se puede abrir", False, str(e)[-200:], "video")
        return {"ok": False, "pruebas": pr}
    v, a = s["video"], s["audio"]
    anotar("Tiene imagen", v, v["codec"] if v else "sin pista de vídeo", "video")
    anotar("Tiene audio", a, a["codec"] if a else "sin pista de audio", "audio")
    if not v or not a:
        return {"ok": False, "pruebas": pr}
    anotar("Dimensiones", (v["w"], v["h"]) == (W, H), f"{v['w']}x{v['h']}", "video")
    anotar("Fotogramas", v["cuadros"] == plan["cuadros"], f"{v['cuadros']} de {plan['cuadros']}", "video")
    anotar("Duración", abs(s["duracion"] - plan["dur"]) < 0.15, f"{s['duracion']:.2f} s de {plan['dur']:.2f} s", "video")
    anotar("Imagen y sonido duran lo mismo", abs(v["dur"] - a["dur"]) < 0.15, f"{abs(v['dur'] - a['dur']):.3f} s de diferencia",
           "audio")
    try:
        _, t = ej.ffmpeg(["-xerror", "-i", archivo, "-vf", "scale=320:-2,blackdetect=d=0.7:pix_th=0.08", "-af",
                          "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], nivel="info")
        anotar("Se reproduce entero sin errores", True, "decodificado completo", "video")
        negros = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", t)
        anotar("Sin pantallas negras", not negros, ", ".join(f"{float(x):.1f}-{float(y):.1f} s" for x, y in negros) or
               "ninguna", "imagen")
        lufs = float((re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", t) or ["-99"])[-1])
        pico = float((re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", t) or ["-99"])[-1])
        anotar("Audio sin saturación", pico <= -0.3, f"pico {pico:.1f} dBTP", "audio")
        anotar("Volumen correcto", silencio or -17.5 <= lufs <= -11.5, "vídeo sin sonido, a petición" if silencio else
               f"{lufs:.1f} LUFS", "audio")
    except ff.ErrorFF as e:
        anotar("Se reproduce entero sin errores", False, str(e)[-200:], "video")
    n, fallos = sincronia(plan, voz_wav)
    anotar("Narración sincronizada", not fallos, "; ".join(fallos[:3]) or f"{n} frases en su sitio", "audio")
    cs = subs.cues(plan)
    rapidos = [t for x, y, t in cs if len(t) / max(0.1, y - x) > 26]
    anotar("Subtítulos legibles", len(rapidos) <= len(cs) * 0.1, f"{len(cs)} subtítulos, {len(rapidos)} demasiado rápidos",
           "texto")
    if borrador:
        anotar("Todas las imágenes son definitivas", True, "BORRADOR: puede contener fondos de relleno", "aviso")
    return {"ok": all(p["ok"] for p in pr), "pruebas": pr}
