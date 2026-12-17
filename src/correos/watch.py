"""`correos watch`: consulta un envío cada cierto tiempo y avisa cuando cambia.

El último estado visto se guarda en local (solo código, fase y último evento) para que
`--once` desde cron detecte cambios entre ejecuciones.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from . import config, tracking
from .errors import UpstreamError, UsageError
from .http import Client

_INTERVAL = re.compile(r"^(\d+)\s*([smh]?)$")


def parse_interval(text: str) -> int:
    match = _INTERVAL.match((text or "").strip().lower())
    if not match:
        raise UsageError("intervalo no válido; usa por ejemplo 900, 15m o 1h")
    value = int(match.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[match.group(2)]
    if value < config.WATCH_MIN_INTERVAL:
        raise UsageError(
            f"el intervalo mínimo es {config.WATCH_MIN_INTERVAL // 60} minutos para no saturar Correos"
        )
    return value


def check_webhook(url: str | None) -> str | None:
    if url is None:
        return None
    if not re.match(r"^https?://[^\s/]+", url):
        raise UsageError("--webhook debe ser una URL http(s)")
    return url


def signature(shipment: dict[str, Any]) -> str:
    last = shipment["eventos"][-1] if shipment.get("eventos") else {}
    return f"{shipment.get('fase')}|{last.get('fecha')}|{last.get('resumen')}"


class StateStore:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "watch.json"

    def load(self) -> dict[str, str]:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, code: str) -> str | None:
        return self.load().get(code)

    def set(self, code: str, value: str) -> None:
        data = self.load()
        data[code] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def notify(url: str, payload: dict[str, Any], transport: httpx.BaseTransport | None = None) -> bool:
    try:
        with httpx.Client(timeout=10, transport=transport) as http:
            response = http.post(url, json=payload, headers={"User-Agent": config.user_agent()})
        return response.status_code < 400
    except httpx.HTTPError:
        return False


def check_once(
    client: Client,
    code: str,
    store: StateStore,
    *,
    webhook: str | None = None,
    language: str = "ES",
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    code = tracking.clean(code)
    shipment = tracking.fetch(client, code, language)
    current = signature(shipment)
    previous = store.get(code)
    changed = previous != current
    event = {
        "codigo": code,
        "comprobado": datetime.now(UTC).isoformat(timespec="seconds"),
        "cambio": changed,
        "primera_vez": previous is None,
        "estado": shipment["estado"],
        "fase": shipment["fase"],
        "resumen": shipment["resumen"],
        "ultimo_evento": shipment["ultimo_evento"],
        "entregado": shipment["entregado"],
    }
    if changed:
        store.set(code, current)
        if webhook:
            event["webhook_ok"] = notify(webhook, event, transport)
    return event


def run(
    client: Client,
    code: str,
    store: StateStore,
    *,
    interval: int,
    emit: Callable[[dict[str, Any]], None],
    webhook: str | None = None,
    language: str = "ES",
    stop_when_delivered: bool = True,
    max_checks: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    on_error: Callable[[UpstreamError], None] | None = None,
) -> dict[str, Any] | None:
    """Bucle de vigilancia. Un fallo puntual de Correos no lo corta: se avisa y se reintenta."""
    checks = 0
    event: dict[str, Any] | None = None
    while True:
        checks += 1
        try:
            event = check_once(client, code, store, webhook=webhook, language=language)
        except UpstreamError as error:
            if on_error is None:
                raise
            on_error(error)
            if max_checks and checks >= max_checks:
                return event
            sleep(interval)
            continue
        if event["cambio"] or checks == 1:
            emit(event)
        if (stop_when_delivered and event["entregado"]) or (max_checks and checks >= max_checks):
            return event
        sleep(interval)
