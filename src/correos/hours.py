"""Horarios: interpreta los textos de Correos y calcula si algo está abierto en un momento dado.

Formatos vistos en la API:
- Oficinas y puntos: "DE 08:30 A 20:30", "DE 11:00 A 13:30 Y DE 14:00 A 18:00", "SIN SERVICIO".
- Citypaq: "10:00-17:00", "-" y la marca `is24h`.

El domingo y los festivos nacionales y autonómicos (según el CP del sitio, ver `festivos`) usan
el horario de "festivos". Los festivos locales no se conocen: se calculan como un día normal.
"Ahora" se pasa a la hora del sitio (`local_now`); un momento pedido con --abierta-a se toma como
hora local del sitio.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from . import festivos
from .errors import UsageError

TZ_NAME = "Europe/Madrid"
CANARY_TZ = "Atlantic/Canary"
_CANARY_PREFIXES = ("35", "38")
DAY_KEYS = ("lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "festivos")
_WEEKDAYS = {
    "lunes": 0,
    "martes": 1,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sabado": 5,
    "domingo": 6,
}
_RANGE = re.compile(r"(\d{1,2})[:.h](\d{2})\s*(?:A|-|–|HASTA)\s*(\d{1,2})[:.h](\d{2})", re.I)
_HHMM = re.compile(r"^(\d{1,2})(?:[:.h](\d{2}))?h?$")
_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2})[ t](\S+)$", re.I)

Interval = tuple[int, int]


def now() -> datetime:
    try:
        return datetime.now(ZoneInfo(TZ_NAME))
    except Exception:  # noqa: BLE001 - sin base de zonas: hora local
        return datetime.now().astimezone()


def local_now(item: dict[str, Any], moment: datetime) -> datetime:
    """`moment` en la hora del sitio: en Canarias (CP 35xxx y 38xxx) una hora menos."""
    if str(item.get("codigo_postal") or "").startswith(_CANARY_PREFIXES) and moment.tzinfo:
        try:
            return moment.astimezone(ZoneInfo(CANARY_TZ))
        except Exception:  # noqa: BLE001
            return moment
    return moment


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower().strip()


def parse_hhmm(text: str) -> int:
    match = _HHMM.match(_plain(text))
    if not match:
        raise UsageError(f"hora no válida: '{text}'; usa por ejemplo 18:30")
    hours, minutes = int(match.group(1)), int(match.group(2) or 0)
    if hours > 24 or minutes > 59 or (hours == 24 and minutes):
        raise UsageError(f"hora no válida: '{text}'")
    return hours * 60 + minutes


def parse_intervals(text: str | None) -> list[Interval] | None:
    """Tramos en minutos desde las 00:00. [] = cerrado; None = texto que no se entiende."""
    if text is None:
        return []
    value = text.strip()
    if not value or _plain(value) in ("-", "sin servicio", "cerrado"):
        return []
    found = []
    for h1, m1, h2, m2 in _RANGE.findall(value):
        start, end = int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)
        if end <= start:  # cruza la medianoche o es "00:00-00:00" (todo el día)
            end += 1440
        found.append((start, end))
    return found or None


def day_key(moment: datetime, postal_code: str | None = None) -> str:
    """Clave del horario: el día de la semana, o "festivos" si ese día es festivo en el CP."""
    if festivos.holiday(moment.date(), postal_code):
        return "festivos"
    return DAY_KEYS[moment.weekday()]


def intervals_on(item: dict[str, Any], moment: datetime) -> list[Interval] | None:
    if item.get("24h"):
        return [(0, 1440)]
    hours = item.get("horario")
    if not isinstance(hours, dict):
        return None
    return parse_intervals(hours.get(day_key(moment, item.get("codigo_postal"))))


def _minute(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def is_open_at(item: dict[str, Any], moment: datetime) -> bool | None:
    spans = intervals_on(item, moment)
    if spans is None:
        return None
    minute = _minute(moment)
    if any(start <= minute < end for start, end in spans):
        return True
    # Tramo de ayer que cruza la medianoche.
    yesterday = intervals_on(item, moment - timedelta(days=1)) or []
    return any(end > 1440 and minute < end - 1440 for _, end in yesterday)


def minutes_to_close(item: dict[str, Any], moment: datetime) -> int | None:
    """Minutos hasta el cierre si está abierto en `moment`; None si cerrado o desconocido."""
    if item.get("24h"):
        return None
    spans = intervals_on(item, moment)
    if not spans:
        return None
    minute = _minute(moment)
    for start, end in spans:
        if start <= minute < end:
            return end - minute
    return None


def closes_after(item: dict[str, Any], moment: datetime, minute: int) -> bool | None:
    """¿Sigue abierto ese día a partir de `minute`? (cierra después de esa hora)."""
    spans = intervals_on(item, moment)
    if spans is None:
        return None
    return any(end > minute for _, end in spans)


def parse_when(text: str, reference: datetime | None = None) -> datetime:
    """'sábado 11:00', 'mañana 9', 'hoy 18:30', '18:30' o '2026-12-19 11:00'."""
    ref = reference or now()
    value = _plain(text)
    if not value:
        raise UsageError("indica un momento, por ejemplo 'sábado 11:00'")
    iso = _ISO.match(value)
    if iso:
        try:
            day = datetime.strptime(iso.group(1), "%Y-%m-%d")
        except ValueError as exc:
            raise UsageError(f"fecha no válida: '{text}'") from exc
        minute = parse_hhmm(iso.group(2))
        return day.replace(tzinfo=ref.tzinfo) + timedelta(minutes=minute)
    parts = value.split()
    if len(parts) == 1 and _HHMM.match(parts[0]):
        parts = ["hoy", parts[0]]
    if len(parts) != 2:
        raise UsageError("usa 'día hora', por ejemplo 'sábado 11:00' o 'mañana 9:30'")
    word, hour = parts
    if word == "hoy":
        offset = 0
    elif word == "manana":
        offset = 1
    elif word in _WEEKDAYS:
        offset = (_WEEKDAYS[word] - ref.weekday()) % 7
    else:
        raise UsageError(f"día no válido: '{parts[0]}'; usa hoy, mañana o lunes…domingo")
    minute = parse_hhmm(hour)
    base = ref.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=offset)
    return base + timedelta(minutes=minute)


def fmt_minute(minute: int) -> str:
    minute %= 1440
    return f"{minute // 60:02d}:{minute % 60:02d}"
