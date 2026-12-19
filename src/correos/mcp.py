"""Servidor MCP (stdio) que expone los comandos como herramientas de solo lectura.

Requiere el extra opcional `mcp` (ver `config.MCP_INSTALL`).
"""

from __future__ import annotations

import sys
from typing import Any

from . import config, destino, places, postal, shipments, tracking
from .errors import CorreosError
from .http import Client

_CLIENT: Client | None = None


def _client() -> Client:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = Client()
    return _CLIENT


def _safe(fn: Any) -> Any:
    try:
        return fn()
    except CorreosError as error:
        return error.to_payload()
    except Exception as exc:  # noqa: BLE001
        return {"error": {"type": "internal", "message": type(exc).__name__}}


def _limit(value: int, default: int, maximum: int = 50) -> int:
    try:
        return max(1, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _build() -> Any:
    try:
        from mcp.server.fastmcp import FastMCP as Server  # type: ignore[attr-defined]
    except ImportError:
        from mcp.server.mcpserver import MCPServer as Server  # type: ignore[no-redef]

    server = Server("correos")

    @server.tool()
    def correos_seguir(
        codigos: list[str], idioma: str = "ES", umbral_horas: int | None = None
    ) -> dict[str, Any]:
        """Estado y eventos de uno o varios envíos de Correos (últimos 6 meses).

        `umbral_horas`: horas laborables sin eventos para marcar `parado` (por defecto 48, y 120
        en los que vienen del extranjero).
        """
        if len(codigos) == 1:
            return _safe(lambda: tracking.fetch(_client(), codigos[0], idioma, umbral_horas))
        return _safe(
            lambda: tracking.fetch_many(_client(), codigos[:20], idioma, umbral_horas)
        )

    @server.tool()
    def correos_validar(codigo: str) -> dict[str, Any]:
        """Comprueba en local el formato de un código de envío (no consulta a Correos)."""
        return tracking.validate(codigo)

    @server.tool()
    def correos_codigo_postal(
        consulta: str | None = None,
        lat: float | None = None,
        lon: float | None = None,
        detalle: bool = False,
    ) -> dict[str, Any]:
        """CP de una dirección española o de unas coordenadas (lat/lon), o ficha de un CP."""
        if lat is not None and lon is not None:
            return _safe(lambda: postal.reverse(_client(), lat, lon))
        return _safe(lambda: postal.lookup(_client(), consulta or "", detail=detalle))

    @server.tool()
    def correos_comprobar_direccion(direccion: str) -> dict[str, Any]:
        """¿Es correcto el CP de esta dirección? Devuelve `correcto`, `cp_correos` y `motivo`."""
        return _safe(lambda: postal.check_address(_client(), direccion))

    @server.tool()
    def correos_destino(codigo_postal: str, desde: str | None = None) -> dict[str, Any]:
        """Territorio, impuesto y si hay aduana al enviar a ese CP (Canarias, Ceuta, Melilla…)."""
        return _safe(lambda: destino.describe(codigo_postal, desde))

    @server.tool()
    def correos_mis_envios() -> dict[str, Any]:
        """Estado de los envíos que el usuario guardó con `correos mis-envios add`."""
        store = shipments.ShipmentList(config.default_state_dir())
        return _safe(lambda: shipments.status(_client(), store))

    @server.tool()
    def correos_cerca(lugar: str, abierta_ahora: bool = False) -> dict[str, Any]:
        """La oficina, Citypaq, punto de recogida y buzón más cercanos a un CP o dirección."""
        return _safe(lambda: places.nearby(_client(), lugar=lugar, open_now=abierta_ahora))

    @server.tool()
    def correos_zona(
        codigo_postal: str,
        lat: float | None = None,
        lon: float | None = None,
        direccion: str | None = None,
    ) -> dict[str, Any]:
        """Contorno GeoJSON de un CP. Con lat/lon o direccion, dice si el punto cae dentro."""
        point = (lat, lon) if lat is not None and lon is not None else None
        return _safe(lambda: postal.zone(_client(), codigo_postal, point=point, address=direccion))

    @server.tool()
    def correos_oficinas(
        lugar: str,
        abierta_ahora: bool = False,
        sabado: bool = False,
        cita_previa: bool = False,
        abierta_a: str | None = None,
        cierra_despues: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Oficinas de Correos cerca de un CP o dirección, con horario y si están abiertas.

        abierta_a: momento como 'sábado 11:00' o 'mañana 9:30'. cierra_despues: hora 'HH:MM'.
        """
        return _safe(
            lambda: places.search(
                _client(),
                "oficinas",
                lugar=lugar,
                open_now=abierta_ahora,
                saturday=sabado,
                appointment=cita_previa,
                abierta_a=abierta_a,
                cierra_despues=cierra_despues,
                limit=_limit(limit, 10),
            )
        )

    @server.tool()
    def correos_puntos(lugar: str, abierta_ahora: bool = False, limit: int = 10) -> dict[str, Any]:
        """Puntos de conveniencia (comercios) donde dejar o recoger paquetes de Correos."""
        return _safe(
            lambda: places.search(
                _client(), "puntos", lugar=lugar, open_now=abierta_ahora, limit=_limit(limit, 10)
            )
        )

    @server.tool()
    def correos_citypaq(lugar: str, abierta_ahora: bool = False, limit: int = 10) -> dict[str, Any]:
        """Taquillas Citypaq públicas cerca de un CP o dirección."""
        return _safe(
            lambda: places.search(
                _client(), "citypaq", lugar=lugar, open_now=abierta_ahora, limit=_limit(limit, 10)
            )
        )

    @server.tool()
    def correos_buzones(lugar: str, limit: int = 5) -> dict[str, Any]:
        """Buzones de Correos más cercanos a un CP o dirección."""
        return _safe(
            lambda: places.search(_client(), "buzones", lugar=lugar, limit=_limit(limit, 5))
        )

    return server


def main() -> None:
    try:
        server = _build()
    except ImportError:
        print(
            f'{{"error":{{"type":"usage","message":"falta el extra mcp: {config.MCP_INSTALL}"}}}}',
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    server.run()


if __name__ == "__main__":
    main()
