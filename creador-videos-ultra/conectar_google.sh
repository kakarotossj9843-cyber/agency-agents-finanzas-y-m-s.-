#!/usr/bin/env bash
# Conecta tu cuenta de Google para crear clips de vídeo con IA. Es de pago: se cobra a tu cuenta por segundo de vídeo.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
entorno/bin/python -m ultra.conectar google
