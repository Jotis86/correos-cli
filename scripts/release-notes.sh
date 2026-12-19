#!/bin/sh
# Imprime la sección "## [VERSION]" de CHANGELOG.md, sin el título. Vacío si no existe.
# Uso: ./scripts/release-notes.sh 0.4.0
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
awk -v v="$1" '
  index($0, "## [" v "]") == 1 { found = 1; next }
  found && /^## \[/ { exit }
  found { print }
' "$ROOT/CHANGELOG.md" | sed -e '/./,$!d'
