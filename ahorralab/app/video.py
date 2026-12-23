"""Vídeo vertical 1080x1920 con subtítulos sincronizados, y miniaturas."""
import json
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import afiliados, config, db, voz
from .registro import log

W, H = 1080, 1920
MARGEN = 90
TINTA, CREMA, ORO, ORO_OSCURO = "#0B2E24", "#FFF6E0", "#FFC83D", "#D99A12"
FONDOS = ["#0F5C45", "#14507A", "#7A2E4D", "#5B3A8C", "#8A4A12"]
ANCHO_TEXTO = W - 2 * MARGEN


def _fuente(tam, gruesa=True):
    return ImageFont.truetype(str(config.RECURSOS / ("Poppins-Bold.ttf" if gruesa else "Poppins-Medium.ttf")), tam)


def _partir(texto, fuente, ancho):
    lineas, actual = [], ""
    for palabra in texto.split():
        prueba = f"{actual} {palabra}".strip()
        if actual and fuente.getlength(prueba) > ancho:
            lineas.append(actual)
            actual = palabra
        else:
            actual = prueba
    return lineas + [actual]


def _ajustar(texto, ancho, alto, maximo, minimo=34):
    """Mayor tamaño de letra con el que el texto cabe en la caja."""
    for tam in range(maximo, minimo - 1, -4):
        f = _fuente(tam)
        lineas = _partir(texto, f, ancho)
        if len(lineas) * tam * 1.2 <= alto and all(f.getlength(l) <= ancho for l in lineas):
            break
    return f, lineas, tam


def _bloque(d, texto, caja, maximo, color, centro=False):
    x, y, ancho, alto = caja
    f, lineas, tam = _ajustar(texto, ancho, alto, maximo)
    for i, linea in enumerate(lineas):
        d.text((x + (ancho / 2 if centro else 0), y + i * tam * 1.2), linea, font=f, fill=color,
               anchor="ma" if centro else "la")
    return y + len(lineas) * tam * 1.2


def _monedas(d, cantidad, x, base, radio=120):
    """Pila que crece en cada escena: el ahorro avanza con el vídeo."""
    alto = radio * 0.36
    for i in range(cantidad):
        y = base - i * alto
        desvio = (-1) ** i * radio * 0.05
        caja = lambda dy: (x - radio + desvio, y - radio * .32 + dy, x + radio + desvio, y + radio * .32 + dy)
        d.ellipse(caja(alto * .8), fill=ORO_OSCURO)
        d.rectangle((x - radio + desvio, y, x + radio + desvio, y + alto * .8), fill=ORO_OSCURO)
        d.ellipse(caja(0), fill=ORO, outline="#FFE49A", width=max(2, radio // 24))


def _escena(tipo, indice, titulo, numero, producto):
    img = Image.new("RGB", (W, H), FONDOS[indice % len(FONDOS)])
    d = ImageDraw.Draw(img)
    d.text((MARGEN, 170), "AHORRALAB", font=_fuente(46), fill=ORO)
    if producto:
        f = _fuente(34)
        ancho = f.getlength("Publicidad") + 48
        d.rounded_rectangle((W - MARGEN - ancho, 166, W - MARGEN, 226), 30, fill=CREMA)
        d.text((W - MARGEN - ancho / 2, 196), "Publicidad", font=f, fill=TINTA, anchor="mm")
    foto = producto["imagen"] if producto and tipo == "gancho" else ""
    if foto and Path(foto).is_file():
        with Image.open(foto) as original:
            recorte = ImageOps.contain(ImageOps.exif_transpose(original).convert("RGB"), (ANCHO_TEXTO - 60, 460))
        d.rounded_rectangle((MARGEN, 290, W - MARGEN, 810), 48, fill="white")
        img.paste(recorte, ((W - recorte.width) // 2, 550 - recorte.height // 2))
        _bloque(d, titulo, (MARGEN, 850, ANCHO_TEXTO, 260), 92, CREMA)
    elif tipo == "punto":
        d.text((MARGEN, 260), str(numero), font=_fuente(330), fill=ORO)
        _bloque(d, titulo, (MARGEN, 720, ANCHO_TEXTO, 380), 122, CREMA)
    else:
        _bloque(d, titulo, (MARGEN, 420, ANCHO_TEXTO, 640), 142, CREMA)
    _monedas(d, indice + 2, W - 260, 1800)
    return img


def _grupos(palabras, maximo=22, tope=5):
    """Agrupa palabras en subtítulos cortos sin cortar frases."""
    grupos, actual = [], []
    for p in palabras:
        if actual and (len(" ".join(actual + [p])) > maximo or len(actual) == tope):
            grupos.append(actual)
            actual = []
        actual.append(p)
    return grupos + [actual]


def _subtitulo(base, grupo, activa):
    img = base.copy()
    d = ImageDraw.Draw(img)
    f, lineas, tam = _ajustar(" ".join(grupo), ANCHO_TEXTO - 80, 220, 68)
    alto = len(lineas) * tam * 1.25
    d.rounded_rectangle((MARGEN, 1170, W - MARGEN, 1170 + alto + 60), 36, fill=CREMA)
    n, y = 0, 1200
    for linea in lineas:
        x = (W - f.getlength(linea)) / 2
        for palabra in linea.split():
            if n == activa:
                d.rounded_rectangle((x - 10, y - 2, x + f.getlength(palabra) + 10, y + tam * 1.25), 14, fill=ORO)
            d.text((x, y), palabra, font=f, fill=TINTA)
            x += f.getlength(palabra + " ")
            n += 1
        y += tam * 1.25
    return img


def _frases(texto):
    return [f for f in re.split(r"(?<=[.!?])\s+(?=[¿¡A-ZÁÉÍÓÚÑ])", texto) if f]


def _tiempo(s):
    ms = round(s * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def miniaturas(titulo, carpeta):
    for nombre, (w, h) in {"miniatura.jpg": (1080, 1920), "miniatura_youtube.jpg": (1280, 720)}.items():
        img = Image.new("RGB", (w, h), FONDOS[0])
        d = ImageDraw.Draw(img)
        vertical = h > w
        d.text((80, 170 if vertical else 60), "AHORRALAB", font=_fuente(52 if vertical else 40), fill=ORO)
        caja = (80, 460, w - 160, 800) if vertical else (80, 150, 800, 500)
        _bloque(d, titulo, caja, 170 if vertical else 120, CREMA)
        _monedas(d, 6, w - 280 if vertical else w - 210, h - (180 if vertical else 90), 190 if vertical else 160)
        img.save(carpeta / nombre, quality=90)


def producir(pieza_id):
    """Genera voz, subtítulos, miniaturas y MP4. Devuelve la carpeta."""
    pieza = db.fila("SELECT * FROM piezas WHERE id=?", pieza_id)
    if not pieza:
        raise ValueError(f"No existe la pieza {pieza_id}")
    if pieza["estado"] not in ("guion", "por_aprobar"):
        raise ValueError(f"La pieza {pieza_id} ya está {pieza['estado']}: no se rehace su vídeo")
    if shutil.disk_usage(config.salida()).free < 300e6:
        raise RuntimeError("Queda menos de 300 MB libres: borra vídeos antiguos y reintenta")
    guion = json.loads(pieza["guion"])
    producto = afiliados.obtener(pieza["producto_id"]) if pieza["producto_id"] else None
    escenas = [("gancho", guion["titulo"], None, guion["gancho"])]
    escenas += [("punto", p["titulo"], i, p["texto"]) for i, p in enumerate(guion["puntos"], 1)]
    escenas.append(("cta", "Ahorra hoy, respira mañana", None, guion["cta"]))

    carpeta = config.salida() / f"pieza{pieza_id}"
    carpeta.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=config.datos()) as tmp:
        tmp = Path(tmp)
        frases = [(i, f) for i, e in enumerate(escenas) for f in _frases(e[3])]
        duraciones = voz.sintetizar([f for _, f in frases], tmp / "voz.wav")
        lista, srt, reloj, base, previa, cuadro = [], [], 0.0, None, None, 0
        for (i, frase), duracion in zip(frases, duraciones):
            if i != previa:
                tipo, titulo, numero, _ = escenas[i]
                base, previa = _escena(tipo, i, titulo, numero, producto), i
            palabras = frase.split()
            por_letra = duracion / sum(len(p) + 1 for p in palabras)
            for grupo in _grupos(palabras):
                inicio = reloj
                for n, palabra in enumerate(grupo):
                    archivo = f"{cuadro:05}.jpg"
                    _subtitulo(base, grupo, n).save(tmp / archivo, quality=92)
                    dura = (len(palabra) + 1) * por_letra
                    lista.append(f"file '{archivo}'\nduration {dura:.4f}")
                    reloj += dura
                    cuadro += 1
                srt.append(f"{len(srt) + 1}\n{_tiempo(inicio)} --> {_tiempo(reloj)}\n{' '.join(grupo)}\n")
        # El demuxer concat ignora la duración del último archivo si no se repite.
        lista.append(f"file '{archivo}'")
        (tmp / "lista.txt").write_text("ffconcat version 1.0\n" + "\n".join(lista) + "\n")
        fps = int(config.numero("FPS"))
        voz._ejecutar([
            "ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", str(tmp / "lista.txt"), "-i", str(tmp / "voz.wav"),
            "-f", "lavfi", "-i", f"color=c=0x{ORO[1:]}:s={W}x14:r={fps}",
            "-filter_complex", f"[0:v]fps={fps}[v];[v][2:v]overlay=x='-W+W*t/{reloj:.3f}':y=0,format=yuv420p[o]",
            "-map", "[o]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-af", "loudnorm=I=-16:TP=-1.5",
            "-t", f"{reloj:.3f}", "-movflags", "+faststart", str(tmp / "video.mp4")], limite=1800)
        miniaturas(guion["titulo"], tmp)
        for nombre in ("video.mp4", "miniatura.jpg", "miniatura_youtube.jpg"):
            shutil.move(tmp / nombre, carpeta / nombre)
        (carpeta / "subtitulos.srt").write_text("\n".join(srt), encoding="utf-8")
    db.ejecutar("UPDATE piezas SET carpeta=?, duracion=?, estado='por_aprobar' WHERE id=? AND estado IN ('guion','por_aprobar')",
                carpeta.name, reloj, pieza_id)
    log.info("Vídeo de la pieza %s listo (%.1f s)", pieza_id, reloj)
    return carpeta
