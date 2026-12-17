"""Constantes y rutas por defecto."""

from __future__ import annotations

import os
from pathlib import Path

from . import package_version

BASE_URL = "https://api1.correos.es/digital-services"
TRACKING_URL = f"{BASE_URL}/searchengines/api/v1/envios"
SEARCHLOC_URL = f"{BASE_URL}/searchloc/api/v1"

TIMEOUT_SECONDS = 15.0
# Pausa mínima entre peticiones dentro de un mismo proceso.
PACING_SECONDS = 0.5
RETRIES = 2

# `watch` no consulta más a menudo que esto: es una API interna y no queremos martillearla.
WATCH_MIN_INTERVAL = 300
WATCH_DEFAULT_INTERVAL = 900

MCP_INSTALL = "uv tool install 'correos-cli[mcp]'"


def user_agent() -> str:
    return f"correos-cli/{package_version() or 'dev'} (uso personal; sin credenciales)"


def default_state_dir() -> Path:
    env = os.environ.get("CORREOS_STATE_DIR")
    if env:
        return Path(env).expanduser()
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(base).expanduser() / "correos-cli"
