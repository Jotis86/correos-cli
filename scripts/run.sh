#!/bin/sh
# Ejecuta el CLI desde este checkout sin depender del .pth editable.
# Uso: ./scripts/run.sh --help
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}" exec "$ROOT/.venv/bin/python" -m correos "$@"
