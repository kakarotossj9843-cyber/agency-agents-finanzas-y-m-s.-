#!/usr/bin/env bash
# Conecta tu cuenta de Meta para crear clips con Muse. Es de pago: se cobra a tu cuenta por segundo de vídeo.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
entorno/bin/python -m ultra.conectar muse
