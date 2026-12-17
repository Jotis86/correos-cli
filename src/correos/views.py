"""Salida: JSON (defecto) o tabla de texto para leer a mano. Sin dependencias extra."""

from __future__ import annotations

import json
import unicodedata
from typing import Any

DEFAULT_COLUMNS = {
    "eventos": ["fecha", "estado", "resumen", "detalle"],
    "envios": ["codigo", "estado", "resumen", "ultimo_evento"],
    "oficinas": ["distancia_m", "nombre", "direccion", "abierta_ahora", "sabado", "telefono"],
    "puntos": ["distancia_m", "nombre", "tipo", "direccion", "abierta_ahora", "sabado"],
    "citypaq": ["distancia_m", "id", "nombre", "direccion", "24h", "abierta_ahora"],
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
    if column == "sabado":
        return (row.get("horario") or {}).get("sabado")
    return row.get(column)


def _pick(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], str] | None:
    if "resultados" in payload and "tipo" in payload:
        return payload["resultados"], payload["tipo"]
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
        return "\n".join(f"{k}: {_cell(v)}" for k, v in payload.items() if not isinstance(v, dict))
    rows, kind = picked
    columns = (
        [c.strip() for c in fields.split(",") if c.strip()] if fields else DEFAULT_COLUMNS[kind]
    )
    header = []
    if kind == "eventos":
        header.append(
            f"{payload.get('codigo')}  ·  {payload.get('estado')}  ·  {payload.get('resumen')}"
        )
    elif kind in ("oficinas", "puntos", "citypaq", "buzones"):
        place = payload.get("lugar") or {}
        where = place.get("texto") or f"{place.get('lat')},{place.get('lon')}"
        header.append(f"{payload.get('count')} {kind} cerca de {where}")
    body = table(rows, columns)
    return "\n\n".join([*header, body]) if header else body


def render(payload: Any, fmt: str = "json", fields: str | None = None) -> str:
    if fmt == "table":
        return render_table(payload, fields)
    return render_json(payload)
