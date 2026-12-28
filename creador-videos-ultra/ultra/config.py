"""Configuración. Todo lo sensible llega por variables de entorno o .env (nunca a Git)."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUENTES = Path(__file__).resolve().parent / "fuentes"


def _cargar_env():
    f = RAIZ / ".env"
    if not f.is_file():
        return
    for linea in f.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


_cargar_env()

HOME = Path(os.environ.get("ULTRA_HOME") or Path.home() / "ultra-datos").expanduser().resolve()
HOST = os.environ.get("ULTRA_HOST", "127.0.0.1")
PUERTO = int(os.environ.get("ULTRA_PUERTO", "8765"))
TOKEN = os.environ.get("ULTRA_TOKEN", "")
FFMPEG = os.environ.get("ULTRA_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("ULTRA_FFPROBE", "ffprobe")
MAX_TAREAS = max(1, int(os.environ.get("ULTRA_MAX_TAREAS", "1")))
CF_CUENTA = os.environ.get("ULTRA_CF_CUENTA", "").strip().lower()
CF_TOKEN = os.environ.get("ULTRA_CF_TOKEN", "").strip()
ELEVEN_CLAVE = os.environ.get("ULTRA_ELEVEN_CLAVE", "").strip()
HF_TOKEN = os.environ.get("ULTRA_HF_TOKEN", "").strip()
META_CLAVE = os.environ.get("ULTRA_META_CLAVE", "").strip()
META_TOPE = float(os.environ.get("ULTRA_META_TOPE", "5"))  # dólares al mes
GEMINI_CLAVE = os.environ.get("ULTRA_GEMINI_CLAVE", "").strip()
GEMINI_TOPE = float(os.environ.get("ULTRA_GEMINI_TOPE", "5"))  # dólares al mes
HILOS = int(os.environ.get("ULTRA_HILOS", "0"))  # 0 = automático
ESCENAS_A_LA_VEZ = int(os.environ.get("ULTRA_ESCENAS_A_LA_VEZ", "0"))  # 0 = automático

PROYECTOS = HOME / "proyectos"
BIBLIOTECA = HOME / "biblioteca"
VOCES = HOME / "voces"
TMP = HOME / "tmp"
DB = HOME / "ultra.db"

FORMATOS = {"9:16": ("vertical", 9, 16), "16:9": ("horizontal", 16, 9)}
# lado corto en píxeles, preset de x264, CRF y sobremuestreo del movimiento de cámara
CALIDADES = {
    "borrador": (540, "ultrafast", 26, 1.0),
    "720p": (720, "veryfast", 21, 1.0),
    "1080p": (1080, "veryfast", 20, 1.2),
}

AJUSTES = {
    "calidad": "1080p",
    "fps": 30,
    "formatos": ["9:16", "16:9"],
    "duracion": 60,
    "voz_proveedor": "auto",
    "voz_nombre": "",
    "voz_velocidad": 1.0,
    "permitir_voz_online": False,
}

IMAGENES = {".png", ".jpg", ".jpeg", ".webp"}
CLIPS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
AUDIOS = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac", ".opus"}


def medidas(formato, calidad):
    corto = CALIDADES[calidad][0]
    largo = corto * 16 // 9
    return (corto, largo) if formato == "9:16" else (largo, corto)


def preparar():
    for d in (PROYECTOS, BIBLIOTECA, VOCES, TMP):
        d.mkdir(parents=True, exist_ok=True)
