#!/usr/bin/env bash
# Conecta tu cuenta gratuita de Hugging Face para que el sujeto de tus fotos se mueva.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
entorno/bin/python -m ultra.conectar huggingface
