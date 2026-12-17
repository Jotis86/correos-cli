#!/bin/sh
# `uv sync` más la reparación del editable en macOS.
# Uso: ./scripts/sync.sh [args de uv sync...]
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

uv sync "$@"
"$ROOT/scripts/fix-venv.sh"
