"""Oficinas, puntos de conveniencia, Citypaq y buzones alrededor de un punto.

Una sola llamada a `/offices` devuelve las cuatro categorías; aquí se normalizan y se filtran
con funciones puras.
"""

from __future__ import annotations

from typing import Any

from . import config, postal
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


def _base(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "direccion": raw.get("address"),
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
        "detalle": raw.get("addressExt"),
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


def filter_items(
    items: list[dict[str, Any]],
    *,
    open_now: bool = False,
    saturday: bool = False,
    appointment: bool = False,
    radius_m: int | None = None,
    include_private: bool = False,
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
        out.append(item)
    return out[:limit] if limit else out


def search(
    client: Client,
    kind: str,
    *,
    lugar: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    **filters: Any,
) -> dict[str, Any]:
    if kind not in KINDS:
        raise UsageError(f"tipo desconocido: {kind}")
    point = resolve_point(client, lugar, lat, lon)
    items = filter_items(normalize(fetch_raw(client, point["lat"], point["lon"]), kind), **filters)
    payload: dict[str, Any] = {
        "lugar": {"consulta": lugar, **point},
        "tipo": kind,
        "resultados": items,
        "count": len(items),
    }
    if filters.get("saturday") and kind == "oficinas":
        # Visto en dic. 2026: la API marca "SIN SERVICIO" el sábado en todas las oficinas de
        # Madrid, Barcelona y Sevilla, incluidas las principales. No es fiable.
        payload["aviso"] = (
            "el horario de sábado de las oficinas viene de Correos y puede estar incompleto; "
            "confírmalo en la url de la oficina"
        )
    return payload
