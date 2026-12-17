"""Códigos postales: sugerencias de dirección, ficha del CP y contorno (polígono)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import config
from .errors import ApiChangedError, NotFoundError, UsageError
from .http import Client

_CP = re.compile(r"^(0[1-9]|[1-4]\d|5[0-2])\d{3}$")
_CP_IN_TEXT = re.compile(r"\b(\d{5})\b")


def is_postal_code(value: str) -> bool:
    return bool(_CP.match((value or "").strip()))


def require_postal_code(value: str) -> str:
    value = (value or "").strip()
    if not is_postal_code(value):
        raise UsageError(f"'{value}' no es un código postal español (5 cifras, 01000-52999)")
    return value


def parse_suggestion(raw: dict[str, Any]) -> dict[str, Any]:
    """'Rua Urzaiz 10, 36201, Vigo, Pontevedra, Galicia, ESP' -> campos."""
    text = str(raw.get("text") or "")
    parts = [p.strip() for p in text.split(",")]
    cp_index = next((i for i, p in enumerate(parts) if _CP.match(p)), None)
    item: dict[str, Any] = {
        "texto": text,
        "direccion": None,
        "codigo_postal": None,
        "municipio": None,
        "provincia": None,
        "comunidad": None,
        "lat": raw.get("latitude"),
        "lon": raw.get("longitude"),
    }
    if cp_index is None:
        match = _CP_IN_TEXT.search(text)
        item["codigo_postal"] = match.group(1) if match else None
        return item
    rest = parts[cp_index + 1 :]
    if rest and rest[-1] == "ESP":
        rest = rest[:-1]
    item["direccion"] = ", ".join(parts[:cp_index]) or None
    item["codigo_postal"] = parts[cp_index]
    item["municipio"] = rest[0] if len(rest) > 0 else None
    item["provincia"] = rest[1] if len(rest) > 1 else None
    item["comunidad"] = rest[2] if len(rest) > 2 else None
    return item


def suggestions(client: Client, text: str) -> list[dict[str, Any]]:
    text = (text or "").strip()
    if len(text) < 3:
        raise UsageError("escribe al menos 3 caracteres de la dirección")
    raw = client.get_json(f"{config.SEARCHLOC_URL}/suggestions", {"text": text})
    if raw is None:
        return []
    items = raw.get("suggestions") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise ApiChangedError()
    return [parse_suggestion(s) for s in items if isinstance(s, dict)]


def locate(client: Client, text: str) -> dict[str, Any]:
    """Primera sugerencia con coordenadas para un CP o una dirección."""
    found = suggestions(client, text)
    if is_postal_code(text):
        exact = [s for s in found if s["codigo_postal"] == text.strip()]
        found = exact
    found = [s for s in found if s["lat"] is not None and s["lon"] is not None]
    if not found:
        raise NotFoundError(f"Correos no encuentra '{text.strip()}'")
    return found[0]


def nuclei(client: Client, lat: float, lon: float) -> list[dict[str, Any]]:
    """Códigos postales y núcleos de población alrededor de un punto."""
    raw = client.get_json(
        f"{config.SEARCHLOC_URL}/postalcodes", {"latitude": lat, "longitude": lon}
    )
    if raw is None:
        return []
    items = raw.get("postalCodes") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        raise ApiChangedError()
    return [
        {
            "codigo_postal": i.get("postalCode"),
            "nucleo": i.get("populationNucleusName"),
            "tipo_nucleo": i.get("dsTypeName"),
            "municipio": i.get("municipalityName"),
            "codigo_municipio": i.get("municipalityCode"),
            "provincia": i.get("provinceName"),
            "codigo_provincia": i.get("provinceCode"),
            "comunidad": i.get("acName"),
        }
        for i in items
        if isinstance(i, dict)
    ]


def lookup(client: Client, query: str, *, limit: int = 5, detail: bool = False) -> dict[str, Any]:
    """`correos cp`: CP de una dirección, o ficha de un CP si la consulta ya es un CP."""
    query = (query or "").strip()
    if is_postal_code(query):
        return postal_code_card(client, query)
    found = suggestions(client, query)
    if not found:
        raise NotFoundError(f"Correos no encuentra la dirección '{query}'")
    found = found[: max(1, limit)]
    payload: dict[str, Any] = {
        "consulta": query,
        "codigo_postal": found[0]["codigo_postal"],
        "resultados": found,
        "count": len(found),
    }
    if detail and found[0]["lat"] is not None:
        cp = found[0]["codigo_postal"]
        payload["nucleos"] = [
            n for n in nuclei(client, found[0]["lat"], found[0]["lon"]) if n["codigo_postal"] == cp
        ]
    return payload


REVERSE_MAX_CHECKS = 4


def reverse(client: Client, lat: float, lon: float) -> dict[str, Any]:
    """CP que contiene un punto.

    `/postalcodes` devuelve los CP de alrededor con el del propio punto primero (visto en Vigo,
    Madrid y Barcelona). Se confirma con el contorno; si el primero no lo contiene, se prueban
    los siguientes hasta `REVERSE_MAX_CHECKS`.
    """
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise UsageError("coordenadas fuera de rango")
    around = nuclei(client, lat, lon)
    candidates = list(dict.fromkeys(n["codigo_postal"] for n in around if n["codigo_postal"]))
    if not candidates:
        raise NotFoundError("Correos no tiene códigos postales para ese punto")
    chosen, verified = candidates[0], False
    for cp in candidates[:REVERSE_MAX_CHECKS]:
        try:
            inside = rings_contain(polygon(client, cp), lon, lat)
        except NotFoundError:
            continue
        if inside:
            chosen, verified = cp, True
            break
    own = [n for n in around if n["codigo_postal"] == chosen]
    first = own[0] if own else {}
    return {
        "consulta": {"lat": lat, "lon": lon},
        "codigo_postal": chosen,
        "verificado": verified,
        "municipio": first.get("municipio"),
        "provincia": first.get("provincia"),
        "comunidad": first.get("comunidad"),
        "lat": lat,
        "lon": lon,
        "nucleos": own,
        "cercanos": [c for c in candidates if c != chosen],
    }


def postal_code_card(client: Client, cp: str) -> dict[str, Any]:
    cp = require_postal_code(cp)
    point = locate(client, cp)
    around = nuclei(client, point["lat"], point["lon"])
    own = [n for n in around if n["codigo_postal"] == cp]
    first = own[0] if own else {}
    return {
        "consulta": cp,
        "codigo_postal": cp,
        "municipio": point["municipio"] or first.get("municipio"),
        "provincia": point["provincia"] or first.get("provincia"),
        "comunidad": point["comunidad"] or first.get("comunidad"),
        "lat": point["lat"],
        "lon": point["lon"],
        "nucleos": own,
        "cercanos": sorted({n["codigo_postal"] for n in around if n["codigo_postal"] != cp}),
    }


# --- Contorno del CP -------------------------------------------------------------------------


def _signed_area(ring: list[list[float]]) -> float:
    return (
        sum(
            x1 * y2 - x2 * y1
            for (x1, y1, *_), (x2, y2, *_) in zip(ring, ring[1:] + ring[:1], strict=True)
        )
        / 2
    )


def _ring_contains(ring: list[list[float]], lon: float, lat: float) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def rings_contain(rings: list[list[list[float]]], lon: float, lat: float) -> bool:
    """Regla par-impar sobre todos los anillos: respeta huecos y partes separadas."""
    return sum(_ring_contains(r, lon, lat) for r in rings) % 2 == 1


def rings_to_geometry(rings: list[list[list[float]]]) -> dict[str, Any]:
    """Anillos ESRI (exterior en sentido horario) -> Polygon o MultiPolygon GeoJSON."""
    outers: list[list[list[list[float]]]] = []
    holes: list[list[list[float]]] = []
    for ring in rings:
        (outers.append([ring]) if _signed_area(ring) <= 0 else holes.append(ring))
    if not outers:  # anillos en sentido contrario: trátalos todos como exteriores
        outers = [[r] for r in holes]
        holes = []
    for hole in holes:
        x, y = hole[0][0], hole[0][1]
        owner = next((p for p in outers if _ring_contains(p[0], x, y)), outers[0])
        owner.append(hole)
    if len(outers) == 1:
        return {"type": "Polygon", "coordinates": outers[0]}
    return {"type": "MultiPolygon", "coordinates": outers}


def polygon(client: Client, cp: str) -> list[list[list[float]]]:
    cp = require_postal_code(cp)
    raw = client.get_json(f"{config.SEARCHLOC_URL}/postalcodes/polygon", {"postalcode": cp})
    if raw is None:
        raise NotFoundError(f"Correos no tiene el contorno del código postal {cp}")
    features = raw.get("features") if isinstance(raw, dict) else None
    if not isinstance(features, list):
        raise ApiChangedError()
    rings: list[list[list[float]]] = []
    for feature in features:
        geometry = (feature or {}).get("geometry") or {}
        for ring in geometry.get("rings") or []:
            if isinstance(ring, list) and len(ring) >= 4:
                rings.append([[float(p[0]), float(p[1])] for p in ring])
    if not rings:
        raise NotFoundError(f"Correos no tiene el contorno del código postal {cp}")
    return rings


def zone(
    client: Client,
    cp: str,
    *,
    point: tuple[float, float] | None = None,
    address: str | None = None,
) -> dict[str, Any]:
    """GeoJSON del CP. Con `point` o `address` dice además si cae dentro."""
    rings = polygon(client, cp)
    lons = [p[0] for r in rings for p in r]
    lats = [p[1] for r in rings for p in r]
    properties: dict[str, Any] = {
        "codigo_postal": cp,
        "anillos": len(rings),
        "bbox": [min(lons), min(lats), max(lons), max(lats)],
    }
    if address:
        found = locate(client, address)
        point = (found["lat"], found["lon"])
        properties["direccion"] = found["texto"]
        properties["codigo_postal_direccion"] = found["codigo_postal"]
    if point is not None:
        lat, lon = point
        properties["punto"] = {"lat": lat, "lon": lon}
        properties["dentro"] = rings_contain(rings, lon, lat)
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": rings_to_geometry(rings),
    }


# --- Comprobar el CP de una dirección ---------------------------------------------------------

_NUMBER = re.compile(r"\b(\d{1,4})[A-Za-z]?\b")


def _plain(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _street_number(text: str, cp: str | None) -> str | None:
    for match in _NUMBER.finditer(text):
        if match.group(0) != cp and match.group(1) != cp:
            return match.group(1)
    return None


def _has_number(direccion: str | None, number: str) -> bool:
    return bool(direccion and re.search(rf"\b{re.escape(number)}[A-Za-z]?\b", direccion))


def _accept(candidate: dict[str, Any], text: str, cp: str | None, number: str | None) -> bool:
    """¿Es esta sugerencia la dirección escrita? Calle con el mismo número y mismo sitio."""
    if not candidate["direccion"] or not candidate["codigo_postal"]:
        return False
    if number is not None and not _has_number(candidate["direccion"], number):
        return False
    same_town = bool(candidate["municipio"]) and _plain(candidate["municipio"]) in _plain(text)
    same_province = cp is not None and candidate["codigo_postal"][:2] == cp[:2]
    return same_town or same_province


def check_address(client: Client, text: str) -> dict[str, Any]:
    """`correos comprobar`: ¿el CP escrito en la dirección es el que da Correos?

    Busca con el texto tal cual y, si no sale nada fiable, sin el CP. Solo acepta sugerencias con
    la misma calle y número (si lo hay) y del mismo municipio o provincia: la primera sugerencia de
    Correos a veces es de otro pueblo.
    """
    text = (text or "").strip()
    if len(text) < 5:
        raise UsageError(
            "escribe la dirección completa, por ejemplo 'Calle Mayor 5, 26001 Logroño'"
        )
    cp = next((m.group(1) for m in _CP_IN_TEXT.finditer(text) if is_postal_code(m.group(1))), None)
    number = _street_number(text, cp)
    queries = [text]
    if cp:
        queries.append(re.sub(rf"\s*,?\s*\b{cp}\b\s*,?\s*", " ", text).strip(" ,"))
    seen: list[dict[str, Any]] = []
    chosen = None
    for query in queries:
        for candidate in suggestions(client, query):
            seen.append(candidate)
            if chosen is None and _accept(candidate, text, cp, number):
                chosen = candidate
        if chosen is not None:
            break
    payload: dict[str, Any] = {
        "consulta": text,
        "cp_escrito": cp,
        "numero": number,
    }
    if chosen is None:
        raise NotFoundError(
            "Correos no encuentra esa calle con ese número; no se puede comprobar el CP",
            extra={"sugerencias": list(dict.fromkeys(s["texto"] for s in seen))[:5]},
        )
    good = chosen["codigo_postal"]
    payload.update(
        correcto=None if cp is None else cp == good,
        cp_correos=good,
        direccion_correos=chosen["texto"],
        confianza="alta" if number is not None else "baja",
        lat=chosen["lat"],
        lon=chosen["lon"],
    )
    if cp is None:
        payload["motivo"] = f"no has escrito CP; según Correos es el {good}"
    elif cp == good:
        payload["motivo"] = "el CP coincide con el de Correos"
    else:
        payload["motivo"] = f"según Correos el CP de esa dirección es el {good}, no el {cp}"
    if number is None:
        payload["aviso"] = "sin número: en calles largas el CP cambia según el número"
    return payload
