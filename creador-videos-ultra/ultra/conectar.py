"""Guarda en .env la cuenta y la clave de Cloudflare, después de comprobarlas."""
import getpass
import os
import re

from . import config, ff, ia


def main():
    print("Conectar Cloudflare (imágenes con IA, plan gratuito)\n")
    cuenta = input("Account ID (32 letras y números): ").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{32}", cuenta):
        raise SystemExit("ERROR: el Account ID tiene 32 caracteres, solo números y letras de la a a la f.")
    clave = getpass.getpass("API Token (al pegarlo no se verá nada; pulsa Enter): ").strip()
    if not re.fullmatch(r"[\w.-]{20,300}", clave):
        raise SystemExit("ERROR: eso no parece un API Token. Cópialo entero desde Cloudflare.")
    config.CF_CUENTA, config.CF_TOKEN = cuenta, clave
    try:
        ia.verificar(ff.Ejecutor())
    except ia.ErrorIA as e:
        raise SystemExit(f"ERROR: no se ha guardado nada. {e}") from None
    env = config.RAIZ / ".env"
    lineas = env.read_text(encoding="utf-8").splitlines() if env.is_file() else []
    lineas = [x for x in lineas if not x.startswith(("ULTRA_CF_CUENTA=", "ULTRA_CF_TOKEN="))]
    tmp = env.with_name(".env.tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write("\n".join([*lineas, f"ULTRA_CF_CUENTA={cuenta}", f"ULTRA_CF_TOKEN={clave}"]) + "\n")
    os.replace(tmp, env)
    print("\nListo: Cloudflare conectado. La clave se queda en este dispositivo.")


if __name__ == "__main__":
    main()
