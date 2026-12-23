#!/usr/bin/env bash
# Instala AHORRALAB en Termux (Android) o en Debian/Ubuntu.
set -euo pipefail
cd "$(dirname "$0")"

if command -v termux-info >/dev/null 2>&1; then
  # Pillow viene ya compilado: con pip habría que compilarlo en el teléfono.
  pkg install -y python python-pillow ffmpeg espeak
else
  echo "Fuera de Termux instala tú mismo: python3, python3-pil, ffmpeg y espeak-ng"
fi

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
fi
python3 -m app.main init
python3 -m app.main status
echo
echo "Listo. Abre el panel con:  python -m app.main panel"
