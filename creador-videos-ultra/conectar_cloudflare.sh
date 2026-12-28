#!/usr/bin/env bash
# Conecta tu cuenta gratuita de Cloudflare para crear imágenes con IA.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
entorno/bin/python -m ultra.conectar cloudflare
