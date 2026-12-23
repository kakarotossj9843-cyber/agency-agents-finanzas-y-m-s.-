"""Voz en español latino con proveedores intercambiables."""
import re
import subprocess
import wave
from xml.sax.saxutils import escape, quoteattr

from . import config, db
from .red import pedir

HZ = 24000


def _escribir(ruta, pcm):
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(HZ)
        w.writeframes(pcm)


def _ejecutar(orden, entrada=None, limite=120):
    try:
        return subprocess.run(orden, input=entrada, capture_output=True, check=True, timeout=limite).stdout
    except FileNotFoundError:
        raise RuntimeError(f"Falta el programa {orden[0]}: ejecuta bash instalar.sh") from None
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"{orden[0]} falló: {e.stderr.decode('utf-8', 'replace')[-400:]}") from None


def _espeak(texto):
    wav = _ejecutar(["espeak-ng", "-v", "es-419", "-s", "158", "-p", "42", "--stdin", "--stdout"], texto.encode())
    return _ejecutar(["ffmpeg", "-v", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar", str(HZ), "pipe:1"], wav)


def caracteres_mes():
    return db.fila("SELECT COALESCE(SUM(unidades),0) t FROM consumo WHERE servicio='azure' AND fecha LIKE ?",
                   f"{config.ahora():%Y-%m}%")["t"]


def _azure(texto):
    clave, region = config.exigir("AZURE_SPEECH_KEY"), config.exigir("AZURE_SPEECH_REGION")
    if not re.fullmatch(r"[a-z0-9]+", region):
        raise config.ErrorConfig("AZURE_SPEECH_REGION no es válida; ejemplo: eastus")
    if caracteres_mes() + len(texto) > config.numero("AZURE_LIMITE_CARACTERES"):
        raise config.ErrorConfig("Se alcanzó AZURE_LIMITE_CARACTERES este mes")
    voz = config.get("AZURE_VOZ")
    ssml = (f"<speak version='1.0' xml:lang='{voz[:5]}'><voice name={quoteattr(voz)}>{escape(texto)}</voice></speak>")
    pcm, _ = pedir(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", ssml.encode(), {
        "Ocp-Apim-Subscription-Key": clave, "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": "raw-24khz-16bit-mono-pcm"})
    db.ejecutar("INSERT INTO consumo (fecha,servicio,unidades) VALUES (?,'azure',?)", config.marca(), len(texto))
    return pcm


def _ninguna(texto):
    """Silencio con la duración aproximada de lectura, para vídeos solo con texto."""
    return bytes(2 * int(HZ * max(1.2, len(texto) / 15)))


PROVEEDORES = {"espeak": _espeak, "azure": _azure, "ninguna": _ninguna}


def sintetizar(frases, ruta, pausa=0.18):
    """Une las frases en un WAV y devuelve la duración real de cada una, pausa incluida."""
    nombre = config.get("VOZ_PROVEEDOR")
    if nombre not in PROVEEDORES:
        raise config.ErrorConfig(f"VOZ_PROVEEDOR desconocido: {nombre}")
    silencio = bytes(2 * int(HZ * pausa))
    total, duraciones = bytearray(), []
    for frase in frases:
        # «S/ 20» se lee mejor como «20 soles».
        pcm = PROVEEDORES[nombre](re.sub(r"S/\s*(\d+(?:[.,]\d+)?)", r"\1 soles", frase))
        if not pcm:
            raise RuntimeError("La voz devolvió un audio vacío")
        pcm = pcm[:len(pcm) // 2 * 2] + silencio
        total += pcm
        duraciones.append(len(pcm) / 2 / HZ)
    _escribir(ruta, bytes(total))
    return duraciones
