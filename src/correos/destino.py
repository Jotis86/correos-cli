"""`correos destino`: qué implica enviar a un CP (territorio, impuesto y aduana).

Todo se calcula en local a partir de las dos primeras cifras del CP. Es orientativo: los
umbrales de valor y los documentos exactos cambian, así que se enlaza la información oficial
en vez de fijarlos aquí.
"""

from __future__ import annotations

from typing import Any

from .postal import require_postal_code

INFO_URL = "https://www.correos.es/es/es/atencion-al-cliente/informacion-aduanera"
ARANCEL_URL = (
    "https://www.correos.es/es/es/atencion-al-cliente/informacion-aduanera/"
    "arancel-para-envios-de-bajo-valor-en-la-ue"
)

PROVINCES = {
    "01": "Álava", "02": "Albacete", "03": "Alicante", "04": "Almería", "05": "Ávila",
    "06": "Badajoz", "07": "Illes Balears", "08": "Barcelona", "09": "Burgos", "10": "Cáceres",
    "11": "Cádiz", "12": "Castellón", "13": "Ciudad Real", "14": "Córdoba", "15": "A Coruña",
    "16": "Cuenca", "17": "Girona", "18": "Granada", "19": "Guadalajara", "20": "Gipuzkoa",
    "21": "Huelva", "22": "Huesca", "23": "Jaén", "24": "León", "25": "Lleida",
    "26": "La Rioja", "27": "Lugo", "28": "Madrid", "29": "Málaga", "30": "Murcia",
    "31": "Navarra", "32": "Ourense", "33": "Asturias", "34": "Palencia", "35": "Las Palmas",
    "36": "Pontevedra", "37": "Salamanca", "38": "Santa Cruz de Tenerife", "39": "Cantabria",
    "40": "Segovia", "41": "Sevilla", "42": "Soria", "43": "Tarragona", "44": "Teruel",
    "45": "Toledo", "46": "Valencia", "47": "Valladolid", "48": "Bizkaia", "49": "Zamora",
    "50": "Zaragoza", "51": "Ceuta", "52": "Melilla",
}  # fmt: skip

TERRITORIES = {
    "peninsula": ("Península", "IVA"),
    "baleares": ("Illes Balears", "IVA"),
    "canarias": ("Canarias", "IGIC"),
    "ceuta": ("Ceuta", "IPSI"),
    "melilla": ("Melilla", "IPSI"),
}
# Dentro del territorio de aplicación del IVA de la UE. Entre ellos no hay aduana.
_VAT_AREA = {"peninsula", "baleares"}


def territory(cp: str) -> str:
    prefix = cp[:2]
    if prefix == "07":
        return "baleares"
    if prefix in ("35", "38"):
        return "canarias"
    if prefix == "51":
        return "ceuta"
    if prefix == "52":
        return "melilla"
    return "peninsula"


def _place(cp: str | None, zone: str, assumed: bool = False) -> dict[str, Any]:
    name, tax = TERRITORIES[zone]
    place: dict[str, Any] = {
        "codigo_postal": cp,
        "provincia": PROVINCES.get(cp[:2]) if cp else None,
        "territorio": name,
        "zona": zone,
        "impuesto_indirecto": tax,
    }
    if assumed:
        place["supuesto"] = True
    return place


def customs_needed(origin: str, destination: str) -> bool:
    if origin == destination:
        return False
    return not (origin in _VAT_AREA and destination in _VAT_AREA)


def describe(destination_cp: str, origin_cp: str | None = None) -> dict[str, Any]:
    destination_cp = require_postal_code(destination_cp)
    to_zone = territory(destination_cp)
    if origin_cp is not None:
        origin_cp = require_postal_code(origin_cp)
        origin = _place(origin_cp, territory(origin_cp))
    else:
        origin = _place(None, "peninsula", assumed=True)
    from_zone = origin["zona"]
    customs = customs_needed(from_zone, to_zone)
    payload: dict[str, Any] = {
        "destino": _place(destination_cp, to_zone),
        "origen": origin,
        "aduana_mercancias": customs,
        "aduana_documentos": False,
    }
    if customs:
        outside = [TERRITORIES[z][0] for z in (from_zone, to_zone) if z not in _VAT_AREA]
        payload["explicacion"] = (
            f"{' y '.join(dict.fromkeys(outside))} "
            f"{'están' if len(set(outside)) > 1 else 'está'} fuera del territorio del IVA de la "
            "UE: los envíos con mercancía pasan trámite de aduana (declaración de contenido y, "
            "según el valor y el contenido, DUA) y pueden pagar impuestos al llegar. Los envíos "
            "solo con documentos no lo necesitan."
        )
    else:
        payload["explicacion"] = "envío nacional sin aduana: origen y destino comparten régimen."
    if from_zone in ("ceuta", "melilla") and to_zone not in ("ceuta", "melilla"):
        payload["arancel_ue"] = (
            "desde el 1 de julio de 2026 los envíos desde Ceuta y Melilla a Península, Baleares "
            "y Canarias se tratan como procedentes de fuera de la UE: pueden pagar arancel y "
            "tasa UE"
        )
        payload["mas_informacion_arancel"] = ARANCEL_URL
    if origin.get("supuesto"):
        payload["aviso_origen"] = "sin --desde se supone que envías desde la Península"
    payload["mas_informacion"] = INFO_URL
    payload["aviso"] = (
        "orientativo: los umbrales de valor y los documentos cambian; confírmalo con Correos"
    )
    return payload
