"""Festivos de España sin red, con la librería `holidays`: nacionales y de cada comunidad.

La comunidad se deduce de las dos primeras cifras del CP. Los festivos locales (dos por
municipio) no se conocen: un festivo local se calcula como un día normal.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import holidays

# Provincia (dos primeras cifras del CP) -> subdivisión ISO 3166-2:ES que usa `holidays`.
SUBDIVISIONS = {
    "01": "PV", "02": "CM", "03": "VC", "04": "AN", "05": "CL", "06": "EX", "07": "IB",
    "08": "CT", "09": "CL", "10": "EX", "11": "AN", "12": "VC", "13": "CM", "14": "AN",
    "15": "GA", "16": "CM", "17": "CT", "18": "AN", "19": "CM", "20": "PV", "21": "AN",
    "22": "AR", "23": "AN", "24": "CL", "25": "CT", "26": "RI", "27": "GA", "28": "MD",
    "29": "AN", "30": "MC", "31": "NC", "32": "GA", "33": "AS", "34": "CL", "35": "CN",
    "36": "GA", "37": "CL", "38": "CN", "39": "CB", "40": "CL", "41": "AN", "42": "CL",
    "43": "CT", "44": "AR", "45": "CM", "46": "VC", "47": "CL", "48": "PV", "49": "CL",
    "50": "AR", "51": "CE", "52": "ML",
}  # fmt: skip


def subdivision(postal_code: str | None) -> str | None:
    """Comunidad autónoma del CP, o None si no es un CP español conocido."""
    value = str(postal_code or "").strip()
    if len(value) != 5 or not value.isdigit():
        return None
    return SUBDIVISIONS.get(value[:2])


@lru_cache(maxsize=64)
def _calendar(subdiv: str | None, year: int) -> holidays.HolidayBase:
    return holidays.country_holidays("ES", subdiv=subdiv, years=year, language="es")


def holiday(day: date, postal_code: str | None = None) -> str | None:
    """Nombre del festivo ese día en ese CP (sin CP, solo los nacionales), o None."""
    return _calendar(subdivision(postal_code), day.year).get(day)
