#!/usr/bin/env bash
# Instala Creador de Vídeos Ultra en Termux (Android) o en Debian/Ubuntu. Se puede repetir sin riesgo.
set -euo pipefail
cd "$(dirname "$0")"

VOZ="${ULTRA_VOZ:-es_MX-claude-high}"
VOZ_RUTA="es/es_MX/claude/high"
[ "$VOZ" = "es_MX-ald-medium" ] && VOZ_RUTA="es/es_MX/ald/medium"

if [ -n "${TERMUX_VERSION:-}" ] || [ -d /data/data/com.termux ]; then
  # Termux no admite mezclar paquetes viejos y nuevos: FFmpeg no arranca si sus bibliotecas van atrasadas.
  # Se actualiza todo y se reintenta, porque una instalación a medias puede necesitar una segunda pasada.
  export DEBIAN_FRONTEND=noninteractive
  APT="-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"
  echo "==> Actualizando Termux (la primera vez puede tardar varios minutos)"
  pkg update -y </dev/null || true
  for intento in 1 2 3; do
    # shellcheck disable=SC2086
    if apt-get $APT full-upgrade </dev/null && dpkg --configure -a </dev/null; then break; fi
    if [ "$intento" = 3 ]; then
      echo "ERROR: Termux no ha podido actualizar sus paquetes. Ejecuta «termux-change-repo», elige otro servidor y repite."
      exit 1
    fi
    echo "==> Reparando paquetes a medio instalar (intento $((intento + 1)) de 3)"
    dpkg --configure -a </dev/null || true
    # shellcheck disable=SC2086
    apt-get $APT --fix-broken install </dev/null || true
  done
  echo "==> Instalando paquetes de Termux"
  pkg install -y python ffmpeg espeak curl </dev/null
  # Voz natural sin conexión. Si tu repositorio no la ofrece, se usa eSpeak.
  pkg install -y python-numpy python-onnxruntime </dev/null || echo "AVISO: no se pudo instalar el motor de voz natural."
else
  for x in python3 ffmpeg espeak-ng curl; do
    command -v "$x" >/dev/null || { echo "Falta $x. En Debian/Ubuntu: sudo apt install python3-venv ffmpeg espeak-ng curl"; exit 1; }
  done
fi

if ! fallo="$(ffmpeg -version 2>&1 >/dev/null)"; then
  echo "ERROR: FFmpeg está instalado pero no arranca:"
  echo "$fallo" | head -n 3
  echo "En Termux, ejecuta «termux-change-repo», elige otro servidor y repite: bash instalar.sh"
  exit 1
fi

echo "==> Creando el entorno de Python"
# Si Python cambió de versión al actualizar, el entorno anterior ya no sirve; solo contiene bibliotecas.
version() { "$1" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null; }
if [ -d entorno ] && [ "$(version entorno/bin/python)" != "$(version python3)" ]; then rm -rf entorno; fi
[ -d entorno ] || python3 -m venv --system-site-packages entorno
entorno/bin/python -m pip install --quiet --disable-pip-version-check --only-binary=:all: -r requirements.txt
if [ -z "${TERMUX_VERSION:-}" ] && [ ! -d /data/data/com.termux ]; then
  entorno/bin/python -m pip install --quiet --disable-pip-version-check numpy onnxruntime || echo "AVISO: sin voz natural."
fi

DATOS="$(entorno/bin/python -c 'from ultra import config; print(config.VOCES)')"
mkdir -p "$DATOS"
if fallo="$(entorno/bin/python -c 'import numpy, onnxruntime' 2>&1)"; then
  if [ ! -s "$DATOS/$VOZ.onnx" ]; then
    echo "==> Descargando la voz natural $VOZ (63 MB, gratuita)"
    B="https://huggingface.co/rhasspy/piper-voices/resolve/main/$VOZ_RUTA/$VOZ.onnx"
    curl -fL --retry 3 -o "$DATOS/$VOZ.onnx.json" "$B.json"
    curl -fL --retry 3 -o "$DATOS/$VOZ.part" "$B"
    mv "$DATOS/$VOZ.part" "$DATOS/$VOZ.onnx"
  fi
  echo "==> Voz natural lista"
else
  echo
  echo "AVISO: la voz natural no funciona y se usará la robótica. Motivo:"
  echo "$fallo" | tail -n 2
fi
echo
echo "Listo. Para abrir el programa:  bash iniciar.sh"
