#!/usr/bin/env bash
# Arranca el motor y abre el panel en el navegador del teléfono.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
URL="$(entorno/bin/python -c 'from ultra import config; print(f"http://127.0.0.1:{config.PUERTO}")')"
if command -v termux-wake-lock >/dev/null; then
  termux-wake-lock || true # evita que Android duerma Termux durante el render
  trap 'termux-wake-unlock || true' EXIT
  (sleep 3; termux-open-url "$URL" || true) &
fi
echo "Panel: $URL   (para cerrar: Ctrl+C)"
entorno/bin/python -m ultra
