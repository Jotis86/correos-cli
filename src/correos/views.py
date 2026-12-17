"""Salida: JSON (defecto), tabla de texto o GeoJSON. Sin dependencias extra."""

from __future__ import annotations

import json
import unicodedata
from typing import Any

from .errors import UsageError

FORMATS = ("json", "table", "geojson")

DEFAULT_COLUMNS = {
    "eventos": ["fecha", "estado", "resumen", "detalle"],
    "envios": ["codigo", "estado", "resumen", "ultimo_evento", "parado"],
    "mis_envios": ["nombre", "codigo", "estado", "resumen", "ultimo_evento", "parado"],
    "oficinas": [
        "distancia_m",
        "nombre",
        "direccion",
        "abierta_ahora",
        "cierra_en_min",
        "sabado",
        "telefono",
    ],
    "puntos": ["distancia_m", "nombre", "tipo", "direccion", "abierta_ahora", "cierra_en_min"],
    "citypaq": ["distancia_m", "id", "nombre", "direccion", "24h", "abierta_ahora"],
    "cerca": ["categoria", "distancia_m", "nombre", "direccion", "abierta_ahora", "cierra_en_min"],
    "buzones": ["distancia_m", "id", "direccion", "detalle"],
    "cp": ["codigo_postal", "direccion", "municipio", "provincia"],
    "nucleos": ["codigo_postal", "nucleo", "tipo_nucleo", "municipio", "provincia"],
}
MAX_WIDTH = 48


def render_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def render_line(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if value is True:
        return "sí"
    if value is False:
        return "no"
    text = str(value).replace("\n", " ")
    return text if len(text) <= MAX_WIDTH else text[: MAX_WIDTH - 1] + "…"


def table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows:
        return "(sin resultados)"
    cells = [[_cell(_get(r, c)) for c in columns] for r in rows]
    widths = [max(_width(c), *(_width(row[i]) for row in cells)) for i, c in enumerate(columns)]
    line = lambda values: "  ".join(  # noqa: E731
        v + " " * (w - _width(v)) for v, w in zip(values, widths, strict=True)
    ).rstrip()
    out = [line(columns), line(["-" * w for w in widths])]
    out.extend(line(row) for row in cells)
    return "\n".join(out)


def _get(row: dict[str, Any], column: str) -> Any:
    if column == "estado" and row.get("encontrado") is False:
        return "NO ENCONTRADO"
    if column == "sabado":
        return (row.get("horario") or {}).get("sabado")
    return row.get(column)


def _flatten(payload: dict[str, Any], prefix: str = "") -> list[tuple[str, str]]:
    """Vista clave: valor sin recortar; los dicts anidados con clave.subclave."""
    out: list[tuple[str, str]] = []
    for key, value in payload.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            out.extend(_flatten(value, f"{name}."))
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            continue
        else:
            out.append(
                (
                    name,
                    "-"
                    if value is None
                    else _cell(value)
                    if isinstance(value, bool)
                    else str(value),
                )
            )
    return out


def _pick(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str] | None:
    if "resultados" in payload and "tipo" in payload:
        return payload["resultados"], payload["tipo"]
    if "mis_envios" in payload:
        return payload["mis_envios"], "mis_envios"
    if "quitados" in payload:
        return payload["quitados"], "mis_envios"
    if "envios" in payload:
        return payload["envios"], "envios"
    if "eventos" in payload:
        return payload["eventos"], "eventos"
    if "resultados" in payload:
        return payload["resultados"], "cp"
    if "nucleos" in payload:
        return payload["nucleos"], "nucleos"
    return None


def render_table(payload: Any, fields: str | None = None) -> str:
    if not isinstance(payload, dict):
        return render_json(payload)
    if payload.get("type") == "Feature":
        payload = payload.get("properties") or {}
    picked = _pick(payload)
    if picked is None:
        return "\n".join(f"{k}: {v}" for k, v in _flatten(payload))
    rows, kind = picked
    columns = (
        [c.strip() for c in fields.split(",") if c.strip()] if fields else DEFAULT_COLUMNS[kind]
    )
    header = []
    if kind == "eventos":
        header.append(
            f"{payload.get('codigo')}  ·  {payload.get('estado')}  ·  {payload.get('resumen')}"
        )
        if payload.get("parado"):
            header.append(f"⚠️  parado: {payload.get('horas_sin_movimiento')} h sin movimiento")
        elif payload.get("dias_en_transito") is not None:
            header.append(f"{payload['dias_en_transito']} días en tránsito")
    elif kind in ("oficinas", "puntos", "citypaq", "buzones", "cerca"):
        place = payload.get("lugar") or {}
        where = place.get("texto") or f"{place.get('lat')},{place.get('lon')}"
        label = "lo más cercano a" if kind == "cerca" else f"{kind} cerca de"
        header.append(f"{payload.get('count')} {label} {where}")
        if payload.get("abierta_a"):
            header.append(f"abiertas el {payload['abierta_a'][:16].replace('T', ' a las ')}")
    body = table(rows, columns)
    return "\n\n".join([*header, body]) if header else body


def _point(row: dict[str, Any]) -> dict[str, Any] | None:
    lat, lon = row.get("lat"), row.get("lon")
    if lat is None or lon is None:
        return None
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {k: v for k, v in row.items() if k not in ("lat", "lon")},
    }


def to_geojson(payload: Any) -> dict[str, Any]:
    """Resultados con coordenadas -> FeatureCollection. `zona` ya es un Feature."""
    if isinstance(payload, dict) and payload.get("type") in ("Feature", "FeatureCollection"):
        return payload
    rows = payload.get("resultados") if isinstance(payload, dict) else None
    if isinstance(payload, dict) and rows is None and payload.get("lat") is not None:
        rows = [payload]
    features = [f for f in (_point(r) for r in rows or []) if f]
    if not features:
        raise UsageError("--format geojson solo vale para resultados con coordenadas")
    collection: dict[str, Any] = {"type": "FeatureCollection", "features": features}
    place = payload.get("lugar") if isinstance(payload, dict) else None
    if isinstance(place, dict):
        collection["lugar"] = place
    return collection


def render(payload: Any, fmt: str = "json", fields: str | None = None) -> str:
    if fmt == "table":
        return render_table(payload, fields)
    if fmt == "geojson":
        return render_json(to_geojson(payload))
    return render_json(payload)
