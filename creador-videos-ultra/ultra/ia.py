"""Imágenes creadas con IA en Cloudflare Workers AI (FLUX.2 klein), dentro de su cuota gratuita diaria.

Solo se usa si el usuario conecta su cuenta (conectar_cloudflare.sh) y lo elige al producir. Sale del dispositivo el
prompt visual de cada escena. En el plan gratuito de Cloudflare, agotar la cuota da error; nunca genera cobros.
"""
import base64
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import config, ff, imagenes, pack

API = "https://api.cloudflare.com/client/v4/accounts/"
MODELO = "@cf/black-forest-labs/flux-2-klein-4b"
NEURONAS_DIA = 10_000
NEURONAS_MP = 104.2  # por megapíxel (1024x1024)
MEDIDAS = {"hd": {"9:16": (1088, 1920), "16:9": (1920, 1088)}, "normal": {"9:16": (768, 1344), "16:9": (1344, 768)}}
ESTILO = {
    "neutro": "natural light, realistic photograph", "calido": "warm golden light, cinematic photograph",
    "cinematografico": "cinematic film still, dramatic lighting, shallow depth of field",
    "frio": "cold blue tones, cinematic photograph", "documental": "documentary photograph, natural light",
    "vibrante": "vivid colors, high contrast photograph"}


class ErrorIA(Exception):
    """`parar` indica que no tiene sentido probar con más escenas."""

    def __init__(self, texto, parar=False):
        super().__init__(texto)
        self.parar = parar


def conectada():
    return bool(re.fullmatch(r"[0-9a-f]{32}", config.CF_CUENTA) and config.CF_TOKEN)


def _renovacion():
    hoy = time.gmtime()
    t = time.time() - (hoy.tm_hour * 3600 + hoy.tm_min * 60 + hoy.tm_sec) + 86400
    return time.strftime("%H:%M", time.localtime(t))


def _pedir(ruta, ej, cuerpo=None, tipo=None, intentos=4):
    cab = {"Authorization": f"Bearer {config.CF_TOKEN}", "User-Agent": "CreadorVideosUltra/0.3"}
    if tipo:
        cab["Content-Type"] = tipo
    req = urllib.request.Request(API + config.CF_CUENTA + ruta, data=cuerpo, headers=cab)
    for n in range(1, intentos + 1):
        ej.comprobar()
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read(40_000_000)
        except urllib.error.HTTPError as e:
            try:
                err = (json.loads(e.read(100_000)).get("errors") or [{}])[0]
            except (ValueError, AttributeError, IndexError):
                err = {}
            codigo, texto = err.get("code"), str(err.get("message", ""))[:200]
            if codigo == 3036 or "daily free allocation" in texto:
                raise ErrorIA(f"se agotó la cuota gratuita de hoy; se renueva a las {_renovacion()}", True) from None
            if e.code in (401, 403) or codigo in (10000, 9109):
                raise ErrorIA("Cloudflare rechaza la clave; ejecuta otra vez conectar_cloudflare.sh", True) from None
            if e.code not in (408, 429, 500, 502, 503, 504):
                raise ErrorIA(f"Cloudflare rechazó el prompt o la petición ({e.code}: {texto})") from None
            fallo = f"Cloudflare está saturado ({e.code})"
        except OSError as e:
            fallo = f"no hay conexión con Cloudflare ({e})"
        if n == intentos:
            raise ErrorIA(fallo)
        if ej.cancelado.wait(4 * n):
            ej.comprobar()


def verificar(ej):
    """Comprueba cuenta y clave sin gastar cuota."""
    _pedir("/ai/models/search?per_page=1", ej, intentos=2)


def _formulario(campos):
    b = uuid.uuid4().hex
    partes = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n' for k, v in campos.items()]
    return "".join([*partes, f"--{b}--\r\n"]).encode(), f"multipart/form-data; boundary={b}"


def tamano(n_imagenes):
    """Full HD si cabe holgadamente en la cuota del día; si no, 1 megapíxel."""
    mp = 1088 * 1920 / 1024 ** 2
    return "hd" if n_imagenes * mp * NEURONAS_MP <= NEURONAS_DIA / 2 else "normal"


def prompt_de(escena, edicion):
    base = escena["visual_prompt"] or ". ".join(x for x in (escena["on_screen_text"], escena["narration"]) if x)
    look = pack._texto(edicion.get("look")).lower()
    return f"{base[:1600]}. {ESTILO.get(look, ESTILO['cinematografico'])}. Clean image without any text, letters or logos."


def _generar(prompt, w, h, semilla, ej):
    cuerpo, tipo = _formulario({"prompt": prompt, "width": w, "height": h, "seed": semilla})
    datos = _pedir("/ai/run/" + MODELO, ej, cuerpo, tipo)
    if datos[:1] == b"{":
        try:
            d = json.loads(datos)
            datos = base64.b64decode((d.get("result") or d)["image"])
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ErrorIA("Cloudflare devolvió una respuesta sin imagen") from None
    ext = ".png" if datos[:4] == b"\x89PNG" else ".webp" if datos[8:12] == b"WEBP" else ".jpg"
    with tempfile.NamedTemporaryFile(dir=config.TMP, suffix=ext, delete=False) as f:
        f.write(datos)
    try:
        ff.verificar(f.name)
    except ff.ErrorFF:
        Path(f.name).unlink(missing_ok=True)
        raise ErrorIA("la imagen recibida está dañada") from None
    return Path(f.name)


def crear(base, escena, edicion, formatos, calidad, ej):
    """Crea una imagen por formato y las enlaza con la escena. Repetir la llamada da una versión distinta."""
    if not conectada():
        raise ErrorIA("falta conectar Cloudflare: ejecuta conectar_cloudflare.sh", True)
    base = Path(base)
    (base / "assets").mkdir(exist_ok=True)
    k = 1
    while any((base / "assets").glob(f"{escena['id']}_ia{k}_*")):
        k += 1
    prompt, hechas = prompt_de(escena, edicion), []
    try:
        for f in formatos:
            hechas.append((f, _generar(prompt, *MEDIDAS[calidad][f], 1000 + k, ej)))
    except BaseException:
        for _, t in hechas:
            t.unlink(missing_ok=True)
        raise
    nombres = {}
    for f, t in hechas:
        lado = config.FORMATOS[f][0]
        nombres[f"asset_{lado}"] = f"{escena['id']}_ia{k}_{lado}{t.suffix}"
        t.replace(base / "assets" / nombres[f"asset_{lado}"])
    pack.asignar_varios(base, escena["id"], nombres)
    imagenes.anotar(base, escena["id"], {"ia": True, "modelo": "FLUX.2 klein",
                                         "archivos": [f"assets/{n}" for n in nombres.values()]})
    return list(nombres.values())
