"""Configuración desde .env y rutas del proyecto."""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RECURSOS = RAIZ / "recursos"
# Perú no usa horario de verano; un desfase fijo evita depender de tzdata en Termux.
LIMA = timezone(timedelta(hours=-5), "America/Lima")

SECRETOS = ("IA_API_KEY", "AZURE_SPEECH_KEY", "YOUTUBE_API_KEY", "YOUTUBE_CLIENT_SECRET")
DEFECTOS = {
    "IA_PROVEEDOR": "plantillas", "PRESUPUESTO_IA_SOLES": "0", "TIPO_CAMBIO": "4.00",
    "VOZ_PROVEEDOR": "espeak", "AZURE_VOZ": "es-PE-CamilaNeural", "AZURE_LIMITE_CARACTERES": "450000",
    "PIEZAS_POR_DIA": "1", "HORA_CICLO": "06:00", "HORA_PUBLICACION": "19:00",
    "PLATAFORMAS": "tiktok,facebook,instagram,youtube", "FPS": "24", "PERMITIR_SUBIDAS": "0",
    "CAPITAL_SOLES": "100", "META_MENSUAL_SOLES": "1000", "PUERTO_PANEL": "8765",
}


class ErrorConfig(Exception):
    """Falta o es incorrecto un ajuste; el mensaje se muestra al usuario."""


def _leer_env(ruta):
    valores = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if linea and not linea.startswith("#") and "=" in linea:
                clave, valor = linea.split("=", 1)
                valores[clave.strip()] = valor.strip().strip("\"'")
    return valores


def get(clave):
    """Prioridad: variable de entorno, .env, valor por defecto."""
    return os.environ.get(clave) or _leer_env(RAIZ / ".env").get(clave) or DEFECTOS.get(clave, "")


def numero(clave):
    try:
        return float(get(clave))
    except ValueError:
        raise ErrorConfig(f"{clave} debe ser un número en el archivo .env") from None


def exigir(clave):
    valor = get(clave)
    if not valor:
        raise ErrorConfig(f"Falta {clave} en el archivo .env")
    return valor


def datos():
    ruta = Path(os.environ.get("AHORRALAB_DATOS") or RAIZ / "datos")
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def salida():
    ruta = Path(os.environ.get("AHORRALAB_SALIDA") or RAIZ / "salida")
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def ahora():
    return datetime.now(LIMA)


def marca():
    return ahora().strftime("%Y-%m-%d %H:%M:%S")


def plataformas():
    return [p.strip() for p in get("PLATAFORMAS").split(",") if p.strip()]
