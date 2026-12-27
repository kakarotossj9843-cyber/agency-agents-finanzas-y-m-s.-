#!/usr/bin/env bash
# Instala Creador de Vídeos Ultra en Termux (Android) o en Debian/Ubuntu. Se puede repetir sin riesgo.
set -euo pipefail
cd "$(dirname "$0")"

VOZ="${ULTRA_VOZ:-es_MX-claude-high}"
VOZ_RUTA="es/es_MX/claude/high"
[ "$VOZ" = "es_MX-ald-medium" ] && VOZ_RUTA="es/es_MX/ald/medium"

if [ -n "${TERMUX_VERSION:-}" ] || [ -d /data/data/com.termux ]; then
  echo "==> Instalando paquetes de Termux"
  pkg update -y
  pkg install -y python ffmpeg espeak curl
  # Voz natural sin conexión. Si tu repositorio no la ofrece, se usa eSpeak.
  pkg install -y python-numpy onnxruntime || echo "AVISO: sin voz natural; se usará la voz robótica."
else
  for x in python3 ffmpeg espeak-ng curl; do
    command -v "$x" >/dev/null || { echo "Falta $x. En Debian/Ubuntu: sudo apt install python3-venv ffmpeg espeak-ng curl"; exit 1; }
  done
fi

echo "==> Creando el entorno de Python"
[ -d entorno ] || python3 -m venv --system-site-packages entorno
entorno/bin/python -m pip install --quiet --disable-pip-version-check --only-binary=:all: -r requirements.txt
if [ -z "${TERMUX_VERSION:-}" ] && [ ! -d /data/data/com.termux ]; then
  entorno/bin/python -m pip install --quiet --disable-pip-version-check numpy onnxruntime || echo "AVISO: sin voz natural."
fi

DATOS="$(entorno/bin/python -c 'from ultra import config; print(config.VOCES)')"
mkdir -p "$DATOS"
if entorno/bin/python -c 'import numpy, onnxruntime' 2>/dev/null; then
  if [ ! -s "$DATOS/$VOZ.onnx" ]; then
    echo "==> Descargando la voz natural $VOZ (63 MB, gratuita)"
    B="https://huggingface.co/rhasspy/piper-voices/resolve/main/$VOZ_RUTA/$VOZ.onnx"
    curl -fL --retry 3 -o "$DATOS/$VOZ.onnx.json" "$B.json"
    curl -fL --retry 3 -o "$DATOS/$VOZ.part" "$B"
    mv "$DATOS/$VOZ.part" "$DATOS/$VOZ.onnx"
  fi
fi
echo
echo "Listo. Para abrir el programa:  bash iniciar.sh"
