"""Oficinas, puntos de conveniencia, Citypaq y buzones alrededor de un punto.

Una sola llamada a `/offices` devuelve las cuatro categorías; aquí se normalizan y se filtran
con funciones puras.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from . import config, hours, postal
from .errors import ApiChangedError, NotFoundError, UsageError
from .http import Client

KINDS = {
    "oficinas": "offices",
    "puntos": "conveniencepoints",
    "citypaq": "citypaqs",
    "buzones": "mailboxes",
}

_DAYS = {
    "lunes": "desMonday",
    "martes": "desTuesday",
    "miercoles": "desWednesday",
    "jueves": "desThursday",
    "viernes": "desFriday",
    "sabado": "desSaturday",
    "festivos": "desHoliday",
}
_CLOSED = {"", "-", "SIN SERVICIO", "CERRADO"}


def _hours(raw: dict[str, Any] | None) -> dict[str, str | None]:
    raw = raw or {}
    hours: dict[str, str | None] = {}
    for day, key in _DAYS.items():
        value = (raw.get(key) or "").strip()
        hours[day] = None if value.upper() in _CLOSED else value
    return hours


def _text(value: Any) -> str | None:
    return str(value).strip() or None if value is not None else None


def _base(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "direccion": _text(raw.get("address")),
        "codigo_postal": raw.get("postalCode"),
        "municipio": raw.get("cityName"),
        "provincia": raw.get("provinceName"),
        "lat": raw.get("latitude"),
        "lon": raw.get("longitude"),
        "distancia_m": raw.get("distance"),
    }


def _office(raw: dict[str, Any]) -> dict[str, Any]:
    hours = _hours(raw.get("timetables"))
    return {
        "id": raw.get("officeId"),
        "nombre": raw.get("unitName"),
        "tipo": raw.get("typeName"),
        "codigo_tipo": raw.get("officeType"),
        **_base(raw),
        "telefono": raw.get("phoneNumber") or None,
        "email": raw.get("email") or None,
        "abierta_ahora": raw.get("isOpenNow"),
        "cita_previa": bool(raw.get("appointments")),
        "abre_sabado": hours["sabado"] is not None,
        "horario": hours,
        "servicios": [
            s.get("serviceName") for s in raw.get("specialServices") or [] if isinstance(s, dict)
        ],
        "url": raw.get("urlOfficeId"),
    }


def _citypaq(raw: dict[str, Any]) -> dict[str, Any]:
    hours = _hours(raw.get("timetables"))
    return {
        "id": raw.get("citypaqId"),
        "nombre": raw.get("channelDetail") or raw.get("location"),
        "tipo": raw.get("channelDescription"),
        **_base(raw),
        "abierta_ahora": raw.get("isOpenNow"),
        "24h": bool(raw.get("is24h")),
        "privado": bool(raw.get("isPrivate")),
        "admite_envios": (raw.get("admisionIndex") or "").lower() == "activo",
        "abre_sabado": bool(raw.get("is24h")) or hours["sabado"] is not None,
        "horario": hours,
        "url": raw.get("urlCitypaqId"),
    }


def _mailbox(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": raw.get("mailboxId"),
        **_base(raw),
        "detalle": _text(raw.get("addressExt")),
        "activo": raw.get("active"),
    }


_NORMALIZERS = {
    "oficinas": _office,
    "puntos": _office,
    "citypaq": _citypaq,
    "buzones": _mailbox,
}


def resolve_point(
    client: Client,
    lugar: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    if (lat is None) != (lon is None):
        raise UsageError("--lat y --lon van juntos")
    if lat is not None and lon is not None:
        if lugar:
            raise UsageError("usa un lugar o --lat/--lon, no los dos")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise UsageError("coordenadas fuera de rango")
        return {"texto": None, "lat": lat, "lon": lon}
    if not lugar or not lugar.strip():
        raise UsageError("indica un código postal, una dirección o --lat/--lon")
    found = postal.locate(client, lugar)
    return {"texto": found["texto"], "lat": found["lat"], "lon": found["lon"]}


def fetch_raw(client: Client, lat: float, lon: float) -> dict[str, Any]:
    raw = client.get_json(f"{config.SEARCHLOC_URL}/offices", {"latitude": lat, "longitude": lon})
    if raw is None:
        raise NotFoundError("Correos no devuelve puntos de atención cerca de ese lugar")
    others = raw.get("others") if isinstance(raw, dict) else None
    if not isinstance(others, dict):
        raise ApiChangedError()
    return others


def normalize(others: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    items = others.get(KINDS[kind])
    if items is None:
        return []
    if not isinstance(items, list):
        raise ApiChangedError()
    rows = [_NORMALIZERS[kind](i) for i in items if isinstance(i, dict)]
    rows.sort(key=lambda r: r["distancia_m"] if r["distancia_m"] is not None else 1e12)
    return rows


def annotate(items: list[dict[str, Any]], moment: datetime) -> list[dict[str, Any]]:
    """Añade `cierra_en_min` calculado con el horario, y `abierta_ahora` si Correos no lo da."""
    for item in items:
        if "horario" not in item:
            continue
        local = hours.local_now(item, moment)
        if item.get("abierta_ahora") is None:
            item["abierta_ahora"] = hours.is_open_at(item, local)
        item["cierra_en_min"] = hours.minutes_to_close(item, local)
    return items


def filter_items(
    items: list[dict[str, Any]],
    *,
    open_now: bool = False,
    saturday: bool = False,
    appointment: bool = False,
    radius_m: int | None = None,
    include_private: bool = False,
    open_at: datetime | None = None,
    close_after: int | None = None,
    close_day: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    out = []
    for item in items:
        if open_now and item.get("abierta_ahora") is not True:
            continue
        if saturday and not item.get("abre_sabado"):
            continue
        if appointment and not item.get("cita_previa"):
            continue
        if not include_private and item.get("privado"):
            continue
        if item.get("activo") is False:
            continue
        if radius_m is not None and (item.get("distancia_m") or 0) > radius_m:
            continue
        if open_at is not None and hours.is_open_at(item, open_at) is not True:
            continue
        if close_after is not None:
            day = close_day or open_at or hours.now()
            if hours.closes_after(item, day, close_after) is not True:
                continue
        out.append(item)
    return out[:limit] if limit else out


def _when_filters(
    abierta_a: str | None, cierra_despues: str | None, moment: datetime
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Traduce --abierta-a y --cierra-despues a filtros y a campos para la respuesta."""
    filters: dict[str, Any] = {}
    extra: dict[str, Any] = {}
    if abierta_a:
        when = hours.parse_when(abierta_a, moment)
        filters["open_at"] = when
        extra["abierta_a"] = when.isoformat(timespec="minutes")
    if cierra_despues:
        filters["close_after"] = hours.parse_hhmm(cierra_despues)
        filters["close_day"] = filters.get("open_at") or moment
        extra["cierra_despues"] = hours.fmt_minute(filters["close_after"])
    if extra:
        extra["aviso_horario"] = (
            "calculado con el horario que publica Correos; tiene en cuenta los festivos "
            "nacionales y autonómicos, pero no los locales"
        )
    return filters, extra


def search(
    client: Client,
    kind: str,
    *,
    lugar: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    abierta_a: str | None = None,
    cierra_despues: str | None = None,
    moment: datetime | None = None,
    **filters: Any,
) -> dict[str, Any]:
    if kind not in KINDS:
        raise UsageError(f"tipo desconocido: {kind}")
    moment = moment or hours.now()
    when_filters, extra = _when_filters(abierta_a, cierra_despues, moment)
    point = resolve_point(client, lugar, lat, lon)
    rows = annotate(normalize(fetch_raw(client, point["lat"], point["lon"]), kind), moment)
    items = filter_items(rows, **filters, **when_filters)
    payload: dict[str, Any] = {
        "lugar": {"consulta": lugar, **point},
        "tipo": kind,
        "resultados": items,
        "count": len(items),
        **extra,
    }
    if (filters.get("saturday") or "open_at" in when_filters) and kind == "oficinas":
        # Visto en dic. 2026: la API marca "SIN SERVICIO" el sábado en todas las oficinas de
        # Madrid, Barcelona y Sevilla, incluidas las principales. No es fiable.
        payload["aviso"] = (
            "el horario de sábado de las oficinas viene de Correos y puede estar incompleto; "
            "confírmalo en la url de la oficina"
        )
    return payload


_NEARBY = (
    ("oficina", "oficinas"),
    ("citypaq", "citypaq"),
    ("punto", "puntos"),
    ("buzon", "buzones"),
)


def nearby(
    client: Client,
    *,
    lugar: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    open_now: bool = False,
    moment: datetime | None = None,
) -> dict[str, Any]:
    """Lo más cercano de cada tipo, con una sola llamada a Correos."""
    moment = moment or hours.now()
    point = resolve_point(client, lugar, lat, lon)
    others = fetch_raw(client, point["lat"], point["lon"])
    results = []
    totals = {}
    for label, kind in _NEARBY:
        rows = annotate(normalize(others, kind), moment)
        # El filtro de abiertas no aplica a los buzones (no tienen horario).
        candidates = filter_items(rows, open_now=open_now and kind != "buzones")
        totals[kind] = len(candidates)
        if candidates:
            first = candidates[0]
            results.append(
                {
                    "categoria": label,
                    "nombre": first.get("nombre") or first.get("detalle"),
                    **{k: v for k, v in first.items() if k != "nombre"},
                }
            )
    return {
        "lugar": {"consulta": lugar, **point},
        "tipo": "cerca",
        "resultados": results,
        "count": len(results),
        "totales": totals,
    }
