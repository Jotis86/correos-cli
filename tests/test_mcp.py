"""Humo del adaptador MCP. Se salta si el extra `mcp` no está instalado."""

import asyncio

import pytest

pytest.importorskip("mcp")

from correos import mcp as mcp_mod  # noqa: E402


def test_tools_are_registered():
    server = mcp_mod._build()
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {
        "correos_seguir",
        "correos_validar",
        "correos_codigo_postal",
        "correos_zona",
        "correos_oficinas",
        "correos_puntos",
        "correos_citypaq",
        "correos_buzones",
        "correos_mis_envios",
        "correos_cerca",
        "correos_comprobar_direccion",
        "correos_destino",
    }


def test_safe_wraps_errors():
    from correos.errors import NotFoundError

    def boom():
        raise NotFoundError("x")

    assert mcp_mod._safe(boom)["error"]["type"] == "not_found"
    assert mcp_mod._safe(lambda: 1 / 0)["error"]["type"] == "internal"
    assert mcp_mod._limit("x", 7) == 7
    assert mcp_mod._limit(500, 7) == 50
