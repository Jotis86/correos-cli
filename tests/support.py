"""Utilidades compartidas por los tests offline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from correos.http import Client

FIXTURES = Path(__file__).parent / "fixtures"
CODE = "PQ0TST0000000000000001X"


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text("utf-8"))


def correos_handler(overrides: dict[str, Any] | None = None):
    """Simula la API de Correos con las fixtures. `overrides`: fragmento de ruta -> respuesta."""
    overrides = overrides or {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params
        for fragment, value in overrides.items():
            if fragment in str(request.url):
                if isinstance(value, httpx.Response):
                    return value
                return httpx.Response(200, json=value)
        if path.endswith("/envios"):
            if params.get("text") == CODE:
                return httpx.Response(200, json=fixture("envio_entregado.json"))
            return httpx.Response(204)
        if path.endswith("/suggestions"):
            text = params.get("text", "")
            if text == "36201":
                return httpx.Response(200, json=fixture("suggestions_36201.json"))
            if "urzaiz" in text.lower():
                return httpx.Response(200, json=fixture("suggestions_urzaiz.json"))
            return httpx.Response(200, json=fixture("not_found.json"))
        if path.endswith("/postalcodes/polygon"):
            if params.get("postalcode") == "36201":
                return httpx.Response(200, json=fixture("polygon_36201.json"))
            return httpx.Response(200, json=fixture("not_found.json"))
        if path.endswith("/postalcodes"):
            return httpx.Response(200, json=fixture("postalcodes_vigo.json"))
        if path.endswith("/offices"):
            return httpx.Response(200, json=fixture("offices_vigo.json"))
        return httpx.Response(404, json={"code": "404", "message": "Resource not found"})

    return handler


def make_client(handler=None, **kwargs) -> Client:
    return Client(
        transport=httpx.MockTransport(handler or correos_handler()),
        pacing=0,
        retries=kwargs.pop("retries", 0),
        **kwargs,
    )
