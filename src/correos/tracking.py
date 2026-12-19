"""Seguimiento de envíos: validación local del código y normalización de eventos."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import config, festivos, hours
from .errors import ApiChangedError, NotFoundError, UsageError
from .http import Client

_S10 = re.compile(r"^([A-Z]{2})(\d{8})(\d)([A-Z]{2})$")
_PAQ = re.compile(r"^P[A-Z0-9]{22}$")
_GENERIC = re.compile(r"^[A-Z0-9]{10,30}$")
_S10_WEIGHTS = (8, 6, 4, 2, 3, 5, 9, 7)
MAX_CODES = 50
# Un envío sin entregar que pasa más de 2 días laborables sin eventos se marca como `parado`.
# No cuentan los fines de semana ni los festivos nacionales (no sabemos en qué comunidad está el
# envío, así que los autonómicos y locales sí cuentan). Los internacionales que llegan de fuera
# pasan días sin eventos en aduana o en tránsito, así que su umbral es de 5 días laborables.
STUCK_BUSINESS_HOURS = 48
STUCK_BUSINESS_HOURS_INTERNATIONAL = 120

# País del operador postal de origen (sufijo de los códigos UPU S10). Lista corta: los más
# habituales en envíos que llegan a España. Si no está, se devuelve solo el código ISO.
COUNTRIES = {
    "AE": "Emiratos Árabes Unidos", "AR": "Argentina", "AT": "Austria", "AU": "Australia",
    "BE": "Bélgica", "BG": "Bulgaria", "BR": "Brasil", "CA": "Canadá", "CH": "Suiza",
    "CL": "Chile", "CN": "China", "CO": "Colombia", "CY": "Chipre", "CZ": "Chequia",
    "DE": "Alemania", "DK": "Dinamarca", "EE": "Estonia", "ES": "España", "FI": "Finlandia",
    "FR": "Francia", "GB": "Reino Unido", "GR": "Grecia", "HK": "Hong Kong", "HR": "Croacia",
    "HU": "Hungría", "ID": "Indonesia", "IE": "Irlanda", "IL": "Israel", "IN": "India",
    "IT": "Italia", "JP": "Japón", "KR": "Corea del Sur", "LT": "Lituania", "LU": "Luxemburgo",
    "LV": "Letonia", "MA": "Marruecos", "MT": "Malta", "MX": "México", "MY": "Malasia",
    "NL": "Países Bajos", "NO": "Noruega", "NZ": "Nueva Zelanda", "PE": "Perú",
    "PH": "Filipinas", "PL": "Polonia", "PT": "Portugal", "RO": "Rumanía", "SE": "Suecia",
    "SG": "Singapur", "SI": "Eslovenia", "SK": "Eslovaquia", "TH": "Tailandia",
    "TR": "Turquía", "TW": "Taiwán", "UA": "Ucrania", "US": "Estados Unidos",
    "UY": "Uruguay", "VE": "Venezuela", "VN": "Vietnam", "ZA": "Sudáfrica",
}  # fmt: skip


def clean(code: str) -> str:
    return re.sub(r"[\s-]", "", code or "").upper()


def _s10_check_digit(digits: str) -> int:
    total = sum(int(d) * w for d, w in zip(digits, _S10_WEIGHTS, strict=True))
    check = 11 - (total % 11)
    if check == 10:
        return 0
    if check == 11:
        return 5
    return check


def validate(code: str) -> dict[str, Any]:
    """Comprueba el formato sin llamar a la API. No garantiza que el envío exista."""
    value = clean(code)
    result: dict[str, Any] = {"codigo": value, "valido": False, "formato": None, "motivo": None}
    if not value:
        result["motivo"] = "código vacío"
        return result
    match = _S10.match(value)
    if match:
        result["formato"] = "upu_s10"
        expected = _s10_check_digit(match.group(2))
        result["pais_origen"] = match.group(4)
        result["pais_origen_nombre"] = COUNTRIES.get(match.group(4))
        if int(match.group(3)) != expected:
            result["motivo"] = f"dígito de control incorrecto (debería ser {expected})"
            return result
        result["valido"] = True
        return result
    if _PAQ.match(value):
        result.update(formato="correos_paq", valido=True)
        return result
    if _GENERIC.match(value):
        result.update(formato="otro", valido=True)
        return result
    result["motivo"] = "debe tener entre 10 y 30 letras o números"
    return result


def read_codes(path: Path | None, text: str | None = None) -> list[str]:
    """Códigos de un fichero (o de `text`): uno por línea, '#' comenta, admite 'código,nombre'."""
    if text is None:
        if path is None:
            return []
        try:
            text = path.expanduser().read_text("utf-8")
        except OSError as exc:
            raise UsageError(f"no se puede leer {path}: {exc.strerror}") from exc
    codes = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        code = clean(re.split(r"[,;\t]", line, maxsplit=1)[0])
        if code and code not in codes:
            codes.append(code)
    return codes


def _iso(date: str | None, time: str | None) -> str | None:
    if not date:
        return None
    try:
        parsed = datetime.strptime(f"{date} {time or '00:00:00'}", "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return None
    return parsed.isoformat()


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _event(raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "fecha": _iso(raw.get("eventDate"), raw.get("eventTime")),
        "fase": _int(raw.get("phase")),
        "estado": raw.get("desPhase"),
        "resumen": (raw.get("summaryText") or "").strip() or None,
        "detalle": (raw.get("extendedText") or "").strip() or None,
        "unidad": raw.get("codired"),
    }


def business_hours_between(start: datetime, end: datetime) -> float:
    """Horas entre dos momentos sin contar sábados, domingos ni festivos nacionales."""
    if end <= start:
        return 0.0
    total = 0.0
    cursor = start
    while cursor < end:
        next_day = (cursor + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        chunk_end = min(next_day, end)
        if cursor.weekday() < 5 and not festivos.holiday(cursor.date()):
            total += (chunk_end - cursor).total_seconds() / 3600
        cursor = chunk_end
    return total


def _local_naive_now() -> datetime:
    # Las fechas de Correos son hora local española sin zona.
    return hours.now().replace(tzinfo=None)


def stuck_threshold(code: str) -> int:
    """Horas laborables sin eventos para marcar `parado`: más en los que vienen de fuera."""
    check = validate(code)
    if check["formato"] == "upu_s10" and check.get("pais_origen") != "ES":
        return STUCK_BUSINESS_HOURS_INTERNATIONAL
    return STUCK_BUSINESS_HOURS


def check_threshold(hours_value: int | None) -> int | None:
    if hours_value is not None and hours_value < 1:
        raise UsageError("--umbral-horas debe ser un número de horas mayor que 0")
    return hours_value


def timing(
    events: list[dict[str, Any]],
    delivered: bool,
    now: datetime | None = None,
    threshold: int = STUCK_BUSINESS_HOURS,
) -> dict[str, Any]:
    """Días en tránsito, horas sin movimiento y si el envío parece parado."""
    dates = [datetime.fromisoformat(e["fecha"]) for e in events if e.get("fecha")]
    if not dates:
        return {
            "dias_en_transito": None,
            "horas_sin_movimiento": None,
            "parado": False,
            "umbral_parado_horas": threshold,
        }
    now = now or _local_naive_now()
    first, last = dates[0], dates[-1]
    end = last if delivered else max(now, last)
    result: dict[str, Any] = {
        "dias_en_transito": round((end - first).total_seconds() / 86400, 1),
        "horas_sin_movimiento": None,
        "parado": False,
        "umbral_parado_horas": threshold,
    }
    if not delivered:
        result["horas_sin_movimiento"] = round(max(0.0, (now - last).total_seconds()) / 3600, 1)
        result["parado"] = business_hours_between(last, now) > threshold
    return result


def normalize(
    raw: dict[str, Any],
    code: str,
    now: datetime | None = None,
    stuck_hours: int | None = None,
) -> dict[str, Any]:
    shipments = raw.get("shipment") if isinstance(raw, dict) else None
    if not isinstance(shipments, list):
        raise ApiChangedError()
    shipment = next(
        (s for s in shipments if isinstance(s, dict) and clean(s.get("shipmentCode", "")) == code),
        shipments[0] if shipments else None,
    )
    if not isinstance(shipment, dict):
        raise NotFoundError(f"Correos no tiene datos del envío {code}", extra={"codigo": code})
    error = shipment.get("error") or {}
    if str(error.get("errorCode", "0")) not in ("0", ""):
        raise NotFoundError(
            error.get("errorDesc") or f"Correos no tiene datos del envío {code}",
            extra={"codigo": code},
        )
    raw_events = shipment.get("events")
    if not isinstance(raw_events, list):
        raise ApiChangedError()
    events = [_event(e) for e in raw_events if isinstance(e, dict)]
    events.sort(key=lambda e: e["fecha"] or "")
    last = events[-1] if events else None
    delivered = last is not None and (
        last["fase"] == 4 or (last["resumen"] or "").lower().startswith("entregado")
    )
    associated = [
        clean(a.get("shipmentCode", "")) if isinstance(a, dict) else str(a)
        for a in shipment.get("associatedShipments") or []
    ]
    return {
        "codigo": clean(shipment.get("shipmentCode") or code),
        "estado": last["estado"] if last else None,
        "fase": last["fase"] if last else None,
        "resumen": last["resumen"] if last else None,
        "ultimo_evento": last["fecha"] if last else None,
        "entregado": delivered,
        **timing(events, delivered, now, stuck_hours or stuck_threshold(code)),
        "aduanas": bool((shipment.get("customs") or {}).get("callCustoms")),
        "envios_asociados": [a for a in associated if a],
        "eventos": events,
        "num_eventos": len(events),
    }


def fetch(
    client: Client, code: str, language: str = "ES", stuck_hours: int | None = None
) -> dict[str, Any]:
    """Consulta un envío. `stuck_hours` cambia el umbral de `parado` (por defecto, según el tipo)."""
    check_threshold(stuck_hours)
    value = clean(code)
    check = validate(value)
    if not check["valido"]:
        raise UsageError(f"código no válido: {check['motivo']}", extra={"codigo": value})
    raw = client.get_json(config.TRACKING_URL, {"text": value, "language": language.upper()})
    if raw is None:
        raise NotFoundError(
            f"Correos no tiene datos del envío {value} (los envíos caducan a los 6 meses)",
            extra={"codigo": value},
        )
    return normalize(raw, value, stuck_hours=stuck_hours)


def fetch_many(
    client: Client, codes: list[str], language: str = "ES", stuck_hours: int | None = None
) -> dict[str, Any]:
    check_threshold(stuck_hours)
    if len(codes) > MAX_CODES:
        raise UsageError(f"como mucho {MAX_CODES} códigos por consulta, para no saturar Correos")
    results: list[dict[str, Any]] = []
    for code in codes:
        try:
            item = fetch(client, code, language, stuck_hours)
            item["encontrado"] = True
        except (NotFoundError, UsageError) as error:
            item = {"codigo": clean(code), "encontrado": False, "error": error.message}
        results.append(item)
    return {
        "envios": results,
        "count": len(results),
        "encontrados": sum(1 for r in results if r["encontrado"]),
        "entregados": sum(1 for r in results if r.get("entregado")),
    }
