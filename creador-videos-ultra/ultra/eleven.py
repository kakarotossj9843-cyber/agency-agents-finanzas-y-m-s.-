"""Voz de ElevenLabs (opcional). GASTA créditos de la cuenta del usuario: nunca se elige sola y no se repite un pago
por una frase ya creada."""
import hashlib
import json
import os
import shutil
import urllib.error
import urllib.request

from . import config

API = "https://api.elevenlabs.io/v1/"
MODELO = "eleven_multilingual_v2"


class ErrorEleven(Exception):
    pass


def _pedir(ruta, cuerpo=None):
    req = urllib.request.Request(API + ruta, data=json.dumps(cuerpo).encode() if cuerpo else None, headers={
        "xi-api-key": config.ELEVEN_CLAVE, "Content-Type": "application/json", "User-Agent": "CreadorVideosUltra/0.4"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.read(50_000_000)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read(50_000)).get("detail")
        except (ValueError, AttributeError):
            d = None
        d = d if isinstance(d, dict) else {"message": d}
        if "quota" in str(d.get("status") or d.get("code") or ""):
            raise ErrorEleven("ElevenLabs: no te quedan créditos suficientes. Elige otra voz en Ajustes.") from None
        if e.code == 401:
            raise ErrorEleven("ElevenLabs rechaza la clave o le falta un permiso. Ejecuta conectar_elevenlabs.sh") from None
        raise ErrorEleven(f"ElevenLabs respondió con un error ({e.code}): {str(d.get('message'))[:200]}") from None
    except OSError as e:
        raise ErrorEleven(f"No hay conexión con ElevenLabs ({e})") from None


def _lista():
    return config.HOME / "voces_elevenlabs.json"


def voces():
    """{nombre: identificador} de las voces guardadas al conectar."""
    try:
        return json.loads(_lista().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def conectada():
    return bool(config.ELEVEN_CLAVE and voces())


def actualizar_voces():
    """Descarga la lista de voces de la cuenta; no gasta créditos."""
    v = {str(x["name"])[:70]: x["voice_id"] for x in json.loads(_pedir("voices"))["voices"]}
    if not v:
        raise ErrorEleven("Tu cuenta de ElevenLabs no tiene voces")
    config.HOME.mkdir(parents=True, exist_ok=True)
    _lista().write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    return v


def sintetizar(texto, nombre, velocidad, salida, carpeta):
    voz = voces().get(nombre)
    if not voz:
        raise ErrorEleven("Esa voz de ElevenLabs ya no está; vuelve a elegirla en Ajustes")
    vel = round(min(1.2, max(0.7, velocidad)), 2)
    pagada = carpeta / f"el_{hashlib.sha256(json.dumps([texto, voz, vel, MODELO]).encode()).hexdigest()[:20]}.mp3"
    if not pagada.is_file():
        datos = _pedir(f"text-to-speech/{voz}?output_format=mp3_44100_128",
                       {"text": texto, "model_id": MODELO, "voice_settings": {"speed": vel}})
        tmp = pagada.with_suffix(".part")
        tmp.write_bytes(datos)
        os.replace(tmp, pagada)
    shutil.copyfile(pagada, salida)
