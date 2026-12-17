"""`correos watch`: consulta uno o varios envíos cada cierto tiempo y avisa cuando cambian.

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

from . import config, notify, tracking
from .errors import CorreosError, NotFoundError, UpstreamError, UsageError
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


def signature(shipment: dict[str, Any]) -> str:
    last = shipment["eventos"][-1] if shipment.get("eventos") else {}
    # `parado` forma parte de la firma: cuando un envío se atasca, también es un cambio.
    stuck = "parado" if shipment.get("parado") else ""
    return f"{shipment.get('fase')}|{last.get('fecha')}|{last.get('resumen')}|{stuck}"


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


Target = tuple[str, str | None]


def check_once(
    client: Client,
    code: str,
    store: StateStore,
    *,
    name: str | None = None,
    notifiers: notify.Notifiers | None = None,
    language: str = "ES",
    transport: httpx.BaseTransport | None = None,
    run_command: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    code = tracking.clean(code)
    shipment = tracking.fetch(client, code, language)
    current = signature(shipment)
    previous = store.get(code)
    changed = previous != current
    event = {
        "codigo": code,
        "nombre": name,
        "comprobado": datetime.now(UTC).isoformat(timespec="seconds"),
        "cambio": changed,
        "primera_vez": previous is None,
        "estado": shipment["estado"],
        "fase": shipment["fase"],
        "resumen": shipment["resumen"],
        "ultimo_evento": shipment["ultimo_evento"],
        "entregado": shipment["entregado"],
        "parado": shipment["parado"],
        "horas_sin_movimiento": shipment["horas_sin_movimiento"],
    }
    if changed:
        store.set(code, current)
        if notifiers:
            extra = {"run": run_command} if run_command else {}
            event["avisos"] = notify.send(event, notifiers, transport=transport, **extra)
    return event


def run(
    client: Client,
    targets: Callable[[], list[Target]],
    store: StateStore,
    *,
    interval: int,
    emit: Callable[[dict[str, Any]], None],
    notifiers: notify.Notifiers | None = None,
    language: str = "ES",
    stop_when_all_delivered: bool = True,
    skip_delivered: bool = True,
    tolerate_not_found: bool = False,
    max_rounds: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    on_error: Callable[[CorreosError], None] | None = None,
) -> list[dict[str, Any]]:
    """Bucle de vigilancia sobre `targets()`, que se relee en cada vuelta.

    Un fallo puntual de Correos no lo corta: se avisa con `on_error` y se sigue. Los envíos
    entregados dejan de consultarse (`skip_delivered`). Devuelve el último evento de cada envío.
    """
    rounds = 0
    done: set[str] = set()
    last: dict[str, dict[str, Any]] = {}
    while True:
        rounds += 1
        for code, name in targets():
            if code in done:
                continue
            try:
                event = check_once(
                    client, code, store, name=name, notifiers=notifiers, language=language
                )
            except (UpstreamError, NotFoundError) as error:
                if on_error is None or (
                    isinstance(error, NotFoundError) and not tolerate_not_found
                ):
                    raise
                on_error(error)
                continue
            last[code] = event
            if event["cambio"] or rounds == 1:
                emit(event)
            if event["entregado"] and skip_delivered:
                done.add(code)
        codes = [code for code, _ in targets()]
        if stop_when_all_delivered and codes and all(c in done for c in codes):
            return list(last.values())
        if max_rounds and rounds >= max_rounds:
            return list(last.values())
        sleep(interval)
