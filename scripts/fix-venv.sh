#!/bin/sh
# Repara el editable install cuando macOS marca su .pth como oculto.
# Uso: ./scripts/fix-venv.sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VENV="$ROOT/.venv"

if [ ! -x "$VENV/bin/python" ]; then
    echo "no hay virtualenv en $VENV; ejecuta: uv sync" >&2
    exit 1
fi

if [ "$(uname -s)" = "Darwin" ] && command -v chflags >/dev/null 2>&1; then
    chflags -R nohidden "$VENV"
fi

if ! "$VENV/bin/python" -c "import correos" >/dev/null 2>&1; then
    echo "correos todavía no es importable; usa ./scripts/run.sh o: uv sync --no-editable" >&2
    exit 1
fi

printf 'ok: correos se importa desde %s\n' \
    "$("$VENV/bin/python" -c 'import correos; print(correos.__file__)')"
