"""Guarda en .env las claves de los servicios opcionales, después de comprobarlas."""
import getpass
import os
import re
import sys

from . import config, eleven, ff, ia


def guardar(valores):
    """Sustituye esas variables en .env, con permisos solo para el usuario, y conserva el resto."""
    env = config.RAIZ / ".env"
    lineas = env.read_text(encoding="utf-8").splitlines() if env.is_file() else []
    lineas = [x for x in lineas if x.split("=", 1)[0].strip() not in valores]
    tmp = env.with_name(".env.tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write("\n".join([*lineas, *(f"{k}={v}" for k, v in valores.items())]) + "\n")
    os.replace(tmp, env)


def _clave(servicio):
    c = getpass.getpass("Clave API (al pegarla no se verá nada; pulsa Enter): ").strip()
    if not re.fullmatch(r"[\w.-]{20,300}", c):
        raise SystemExit(f"ERROR: eso no parece una clave. Cópiala entera desde {servicio}.")
    return c


def cloudflare():
    print("Conectar Cloudflare (imágenes con IA, plan gratuito)\n")
    cuenta = input("Account ID (32 letras y números): ").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{32}", cuenta):
        raise SystemExit("ERROR: el Account ID tiene 32 caracteres, solo números y letras de la a a la f.")
    config.CF_CUENTA, config.CF_TOKEN = cuenta, _clave("Cloudflare")
    ia.verificar(ff.Ejecutor())
    guardar({"ULTRA_CF_CUENTA": cuenta, "ULTRA_CF_TOKEN": config.CF_TOKEN})
    print("\nListo: Cloudflare conectado. La clave se queda en este dispositivo.")


def elevenlabs():
    print("Conectar ElevenLabs. ATENCIÓN: esta voz gasta créditos de tu cuenta, más o menos uno por letra.\n")
    config.ELEVEN_CLAVE = _clave("ElevenLabs")
    n = len(eleven.actualizar_voces())
    guardar({"ULTRA_ELEVEN_CLAVE": config.ELEVEN_CLAVE})
    print(f"\nListo: {n} voces disponibles. No se usará hasta que la elijas en Ajustes.")


if __name__ == "__main__":
    try:
        {"cloudflare": cloudflare, "elevenlabs": elevenlabs}[sys.argv[1]]()
    except (ia.ErrorIA, eleven.ErrorEleven) as e:
        raise SystemExit(f"ERROR: no se ha guardado nada. {e}") from None
