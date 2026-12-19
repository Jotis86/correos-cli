"""`correos watch`: consulta uno o varios envíos cada cierto tiempo y avisa cuando cambian.

El último estado visto se guarda en local (solo código, fase y último evento) para que
`--once` desde cron detecte cambios entre ejecuciones.

`Policy` decide qué cambios se avisan (`--solo-fases`) y cuándo (`--silencio`). Un aviso que cae
en las horas de silencio se guarda y se envía en la primera comprobación fuera de ellas; también
entre ejecuciones de `--once`. Los cambios se escriben en stdout igual, se avisen o no.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from . import config, hours, notify, tracking
from .errors import CorreosError, NotFoundError, UpstreamError, UsageError
from .http import Client

_INTERVAL = re.compile(r"^(\d+)\s*([smh]?)$")
PHASES = (1, 2, 3, 4)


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


def parse_phases(text: str) -> frozenset[int]:
    """'3,4' -> {3, 4}. Fases de Correos: 2 en camino, 3 en entrega, 4 entregado."""
    try:
        phases = frozenset(int(p) for p in (text or "").replace(" ", "").split(",") if p)
    except ValueError:
        phases = frozenset()
    if not phases or not phases <= set(PHASES):
        raise UsageError("--solo-fases debe ser una lista de fases (1 a 4), por ejemplo 3,4")
    return phases


def parse_quiet(text: str) -> tuple[int, int]:
    """'23:00-08:00' -> minutos de inicio y fin. Puede cruzar la medianoche."""
    parts = (text or "").replace(" ", "").split("-")
    if len(parts) != 2 or not all(parts):
        raise UsageError("--silencio debe ser un tramo de horas, por ejemplo 23:00-08:00")
    start, end = (hours.parse_hhmm(p) % 1440 for p in parts)
    if start == end:
        raise UsageError("--silencio: la hora de inicio y la de fin no pueden ser iguales")
    return start, end


@dataclass
class Policy:
    """Qué cambios se avisan y cuándo. Por defecto, todos y en cualquier momento."""

    phases: frozenset[int] | None = None
    quiet: tuple[int, int] | None = None
    clock: Callable[[], datetime] = hours.now

    def wants(self, event: dict[str, Any]) -> bool:
        # Un envío parado se avisa siempre: es cuando quizá toque reclamar.
        return self.phases is None or event.get("fase") in self.phases or bool(event.get("parado"))

    def is_quiet(self) -> bool:
        if self.quiet is None:
            return False
        moment = self.clock()
        minute = moment.hour * 60 + moment.minute
        start, end = self.quiet
        if start < end:
            return start <= minute < end
        return minute >= start or minute < end


def signature(shipment: dict[str, Any]) -> str:
    last = shipment["eventos"][-1] if shipment.get("eventos") else {}
    # `parado` forma parte de la firma: cuando un envío se atasca, también es un cambio.
    stuck = "parado" if shipment.get("parado") else ""
    return f"{shipment.get('fase')}|{last.get('fecha')}|{last.get('resumen')}|{stuck}"


class StateStore:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "watch.json"
        self.pending_path = directory / "watch_pendientes.json"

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

    def pending(self) -> dict[str, dict[str, Any]]:
        """Avisos aplazados por el silencio: el último de cada envío."""
        try:
            data = json.loads(self.pending_path.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, dict)}

    def defer(self, event: dict[str, Any]) -> None:
        data = self.pending()
        data[event["codigo"]] = event
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, ensure_ascii=False, indent=2)
        self.pending_path.write_text(text, encoding="utf-8")

    def take_pending(self) -> list[dict[str, Any]]:
        events = list(self.pending().values())
        self.pending_path.unlink(missing_ok=True)
        return events


Target = tuple[str, str | None]


def check_once(
    client: Client,
    code: str,
    store: StateStore,
    *,
    name: str | None = None,
    notifiers: notify.Notifiers | None = None,
    language: str = "ES",
    stuck_hours: int | None = None,
    policy: Policy | None = None,
    transport: httpx.BaseTransport | None = None,
    run_command: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    code = tracking.clean(code)
    policy = policy or Policy()
    shipment = tracking.fetch(client, code, language, stuck_hours)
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
            if not policy.wants(event):
                event["aviso"] = "omitido"
            elif policy.is_quiet():
                event["aviso"] = "aplazado"
                store.defer(event)
            else:
                event["avisos"] = _send(event, notifiers, transport, run_command)
    return event


def _send(
    event: dict[str, Any],
    notifiers: notify.Notifiers,
    transport: httpx.BaseTransport | None,
    run_command: Callable[..., Any] | None,
) -> dict[str, bool]:
    extra = {"run": run_command} if run_command else {}
    return notify.send(event, notifiers, transport=transport, **extra)


def flush_pending(
    store: StateStore,
    notifiers: notify.Notifiers | None,
    policy: Policy,
    *,
    transport: httpx.BaseTransport | None = None,
    run_command: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Envía los avisos aplazados si ya no es hora de silencio."""
    if not notifiers or policy.is_quiet():
        return []
    sent = []
    for event in store.take_pending():
        event = {**event, "aviso": "enviado_tras_silencio"}
        event["avisos"] = _send(event, notifiers, transport, run_command)
        sent.append(event)
    return sent


def run(
    client: Client,
    targets: Callable[[], list[Target]],
    store: StateStore,
    *,
    interval: int,
    emit: Callable[[dict[str, Any]], None],
    notifiers: notify.Notifiers | None = None,
    language: str = "ES",
    stuck_hours: int | None = None,
    policy: Policy | None = None,
    transport: httpx.BaseTransport | None = None,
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
    policy = policy or Policy()
    while True:
        rounds += 1
        for event in flush_pending(store, notifiers, policy, transport=transport):
            emit(event)
        for code, name in targets():
            if code in done:
                continue
            try:
                event = check_once(
                    client,
                    code,
                    store,
                    name=name,
                    notifiers=notifiers,
                    language=language,
                    stuck_hours=stuck_hours,
                    policy=policy,
                    transport=transport,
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
        # Si la entrega cae en horas de silencio, se espera a que acaben para avisar.
        waiting = bool(notifiers) and policy.quiet is not None and bool(store.pending())
        if stop_when_all_delivered and codes and all(c in done for c in codes) and not waiting:
            return list(last.values())
        if max_rounds and rounds >= max_rounds:
            return list(last.values())
        sleep(interval)
