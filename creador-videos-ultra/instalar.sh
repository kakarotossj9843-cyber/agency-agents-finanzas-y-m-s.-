#!/usr/bin/env bash
# Instala Creador de Vídeos Ultra en Termux (Android) o en Debian/Ubuntu. Se puede repetir sin riesgo.
set -euo pipefail
cd "$(dirname "$0")"

# Kokoro-82M (Apache 2.0): la voz sin conexión que mejor se entiende de las comparadas. Versión fijada.
KOKORO="https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/1939ad2a8e416c0acfeecc08a694d14ef25f2231"
KOKORO_SHA=fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478
# Depth Anything V2 Small (Apache 2.0): profundidad de una foto, para animarla en 3D. Versión fijada.
PROF="https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/4472b7362082ad9968fee890ca0f1e5aca36b93d/onnx/model_quantized.onnx"
PROF_SHA=fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d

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
mkdir -p "$DATOS/kokoro"
baja() { [ -s "$DATOS/kokoro/${1##*/}" ] || { curl -fL --retry 3 -o "$DATOS/kokoro/parte" "$KOKORO/$1" && mv "$DATOS/kokoro/parte" "$DATOS/kokoro/${1##*/}"; }; }
if fallo="$(entorno/bin/python -c 'import numpy, onnxruntime' 2>&1)"; then
  M="$DATOS/kokoro/model_quantized.onnx"
  [ -s "$M" ] || echo "==> Descargando la voz natural Kokoro (93 MB, gratuita)"
  if baja tokenizer.json && baja voices/ef_dora.bin && baja voices/em_alex.bin && baja onnx/model_quantized.onnx &&
    echo "$KOKORO_SHA  $M" | sha256sum -c --status; then
    echo "==> Voz natural lista (Kokoro)"
  else
    rm -f "$M"
    echo "AVISO: no se pudo descargar la voz Kokoro. Repite «bash instalar.sh» con buena conexión."
    if ls "$DATOS"/*.onnx >/dev/null 2>&1; then echo "Mientras tanto se usará la voz natural anterior."; fi
  fi
  P="$DATOS/profundidad/model_quantized.onnx"
  mkdir -p "$DATOS/profundidad"
  [ -s "$P" ] || { echo "==> Descargando el modelo para animar fotos (27 MB, gratuito)"; curl -fL --retry 3 -o "$P.parte" "$PROF" && mv "$P.parte" "$P" || true; }
  if echo "$PROF_SHA  $P" | sha256sum -c --status 2>/dev/null; then
    echo "==> Animación de fotos lista"
  else
    rm -f "$P"
    echo "AVISO: no se pudo descargar el modelo para animar fotos. Repite «bash instalar.sh» con buena conexión."
  fi
else
  echo
  echo "AVISO: la voz natural no funciona y se usará la robótica. Motivo:"
  echo "$fallo" | tail -n 2
fi
echo
echo "Listo. Para abrir el programa:  bash iniciar.sh"
