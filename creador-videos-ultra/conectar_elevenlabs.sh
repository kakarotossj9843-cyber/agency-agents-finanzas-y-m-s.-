#!/usr/bin/env bash
# Conecta tu cuenta de ElevenLabs. Es una voz de pago: gasta créditos de tu cuenta.
set -euo pipefail
cd "$(dirname "$0")"
[ -x entorno/bin/python ] || { echo "Primero ejecuta: bash instalar.sh"; exit 1; }
entorno/bin/python -m ultra.conectar elevenlabs
