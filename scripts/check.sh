#!/bin/sh
# Comprobaciones offline: lint y tests con cobertura.
# Uso: ./scripts/check.sh [args de pytest...]
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
RUFF="$ROOT/.venv/bin/ruff"
if [ ! -x "$PYTHON" ] || [ ! -x "$RUFF" ]; then
    echo "faltan herramientas en .venv; ejecuta: uv sync" >&2
    exit 1
fi

"$RUFF" check .
if [ -x "$ROOT/.venv/bin/mypy" ]; then
    "$ROOT/.venv/bin/mypy" src/correos
fi
"$PYTHON" -m pytest -q --cov=correos --cov-report=term-missing --cov-fail-under=90 "$@"
