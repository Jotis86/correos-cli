"""`correos mis-envios`: lista local de tus envíos, con un nombre para reconocerlos.

Se guarda en `<estado>/envios.json` y nunca sale de tu ordenador.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import tracking
from .errors import NotFoundError, UsageError
from .http import Client


class ShipmentList:
    def __init__(self, directory: Path) -> None:
        self.path = directory / "envios.json"

    def load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        items = data.get("envios") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []
        return [i for i in items if isinstance(i, dict) and i.get("codigo")]

    def save(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"envios": items}, ensure_ascii=False, indent=2)
        self.path.write_text(text, encoding="utf-8")

    def names(self) -> dict[str, str | None]:
        return {i["codigo"]: i.get("nombre") for i in self.load()}

    def add(self, code: str, name: str | None = None) -> dict[str, Any]:
        check = tracking.validate(code)
        if not check["valido"]:
            raise UsageError(
                f"código no válido: {check['motivo']}", extra={"codigo": check["codigo"]}
            )
        value = check["codigo"]
        items = self.load()
        existing = next((i for i in items if i["codigo"] == value), None)
        if existing is not None:
            if name:
                existing["nombre"] = name
                self.save(items)
            return {"accion": "actualizado" if name else "ya_estaba", **existing}
        entry = {
            "codigo": value,
            "nombre": (name or "").strip() or None,
            "anadido": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        items.append(entry)
        self.save(items)
        return {"accion": "anadido", **entry}

    def remove(self, key: str) -> dict[str, Any]:
        items = self.load()
        code = tracking.clean(key)
        target = next(
            (
                i
                for i in items
                if i["codigo"] == code or (i.get("nombre") or "").lower() == key.strip().lower()
            ),
            None,
        )
        if target is None:
            raise NotFoundError(f"'{key}' no está en tu lista")
        self.save([i for i in items if i is not target])
        return {"accion": "quitado", **target}


def status(
    client: Client, store: ShipmentList, language: str = "ES", stuck_hours: int | None = None
) -> dict[str, Any]:
    """Consulta a Correos cada envío de la lista."""
    entries = store.load()
    rows = []
    for entry in entries:
        row: dict[str, Any] = {"codigo": entry["codigo"], "nombre": entry.get("nombre")}
        try:
            shipment = tracking.fetch(client, entry["codigo"], language, stuck_hours)
        except NotFoundError as error:
            row.update(encontrado=False, error=error.message)
        else:
            row.update(
                encontrado=True,
                estado=shipment["estado"],
                resumen=shipment["resumen"],
                ultimo_evento=shipment["ultimo_evento"],
                entregado=shipment["entregado"],
                parado=shipment["parado"],
                umbral_parado_horas=shipment["umbral_parado_horas"],
                horas_sin_movimiento=shipment["horas_sin_movimiento"],
                dias_en_transito=shipment["dias_en_transito"],
            )
        rows.append(row)
    return {
        "mis_envios": rows,
        "count": len(rows),
        "entregados": sum(1 for r in rows if r.get("entregado")),
        "pendientes": sum(1 for r in rows if r.get("encontrado") and not r.get("entregado")),
        "no_encontrados": sum(1 for r in rows if not r.get("encontrado")),
        "parados": sum(1 for r in rows if r.get("parado")),
    }


def clean_up(
    client: Client, store: ShipmentList, *, not_found: bool = False, language: str = "ES"
) -> dict[str, Any]:
    """Quita los entregados (y con `not_found`, los que Correos ya no conoce)."""
    current = status(client, store, language)["mis_envios"]
    drop = {
        r["codigo"]
        for r in current
        if r.get("entregado") or (not_found and not r.get("encontrado"))
    }
    kept = [i for i in store.load() if i["codigo"] not in drop]
    store.save(kept)
    removed = [r for r in current if r["codigo"] in drop]
    return {"quitados": removed, "count": len(removed), "quedan": len(kept)}
