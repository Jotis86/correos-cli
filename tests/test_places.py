import httpx
import pytest

from correos import places
from correos.errors import ApiChangedError, NotFoundError, UsageError

from .support import fixture, make_client


def test_offices_normalized_and_sorted():
    rows = places.normalize(fixture("offices_vigo.json")["others"], "oficinas")
    assert [r["distancia_m"] for r in rows] == sorted(r["distancia_m"] for r in rows)
    op = next(r for r in rows if r["id"] == "3600011")
    assert op["nombre"] == "VIGO OP"
    assert op["tipo"] == "OFICINA PRINCIPAL"
    assert op["horario"]["lunes"] == "DE 08:30 A 20:30"
    assert op["horario"]["sabado"] is None
    assert op["abre_sabado"] is False
    assert op["cita_previa"] is True
    assert op["servicios"] == ["AXA MEDIACIÓN DE SEGUROS"]


def test_filters():
    rows = places.normalize(fixture("offices_vigo.json")["others"], "oficinas")
    assert all(r["abierta_ahora"] for r in places.filter_items(rows, open_now=True))
    saturday = places.filter_items(rows, saturday=True)
    assert [r["nombre"] for r in saturday] == ["VIGO SUC 3. CALVARIO"]
    assert all(r["cita_previa"] for r in places.filter_items(rows, appointment=True))
    assert all(r["distancia_m"] <= 600 for r in places.filter_items(rows, radius_m=600))
    assert len(places.filter_items(rows, limit=2)) == 2


def test_citypaq_hides_private_by_default():
    rows = places.normalize(fixture("offices_vigo.json")["others"], "citypaq")
    assert any(r["privado"] for r in rows)
    assert not any(r["privado"] for r in places.filter_items(rows))
    assert len(places.filter_items(rows, include_private=True)) == len(rows)


def test_mailboxes_and_points():
    others = fixture("offices_vigo.json")["others"]
    boxes = places.normalize(others, "buzones")
    assert boxes[0]["id"] and boxes[0]["activo"] is True
    points = places.normalize(others, "puntos")
    assert {p["codigo_tipo"] for p in points} == {"PCI", "PCE"}
    assert any(p["abre_sabado"] for p in points)


def test_search_by_cp_and_coords():
    result = places.search(make_client(), "oficinas", lugar="36201", limit=3)
    assert result["count"] == 3
    assert result["lugar"]["texto"].startswith("36201")
    by_coords = places.search(make_client(), "buzones", lat=42.2358, lon=-8.7197)
    assert by_coords["lugar"]["texto"] is None
    assert by_coords["count"] == 4


def test_search_saturday_adds_warning():
    result = places.search(make_client(), "oficinas", lugar="36201", saturday=True)
    assert "aviso" in result


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"lat": 1.0},
        {"lugar": "36201", "lat": 1.0, "lon": 2.0},
        {"lat": 100.0, "lon": 0.0},
    ],
)
def test_resolve_point_usage_errors(kwargs):
    with pytest.raises(UsageError):
        places.resolve_point(make_client(), **kwargs)


def test_search_unknown_kind_and_not_found():
    with pytest.raises(UsageError):
        places.search(make_client(), "farmacias", lugar="36201")
    with pytest.raises(NotFoundError):
        places.search(make_client(), "oficinas", lugar="zzqxqzzqx")


def test_api_changed():
    client = make_client(lambda r: httpx.Response(200, json={"others": []}))
    with pytest.raises(ApiChangedError):
        places.fetch_raw(client, 1, 2)
    with pytest.raises(ApiChangedError):
        places.normalize({"offices": "x"}, "oficinas")
    assert places.normalize({}, "oficinas") == []


# --- v0.2: horarios calculados y `cerca` ------------------------------------------------------

from datetime import datetime, timedelta, timezone  # noqa: E402

THU = datetime(2026, 12, 17, 10, 15, tzinfo=timezone(timedelta(hours=1)))


def test_annotate_adds_minutes_to_close():
    rows = places.annotate(
        places.normalize(fixture("offices_vigo.json")["others"], "oficinas"), THU
    )
    op = next(r for r in rows if r["id"] == "3600011")
    assert op["cierra_en_min"] == 615
    boxes = places.annotate(
        places.normalize(fixture("offices_vigo.json")["others"], "buzones"), THU
    )
    assert "cierra_en_min" not in boxes[0]


def test_annotate_fills_missing_open_flag():
    item = {"horario": {"jueves": "DE 08:00 A 09:00"}, "abierta_ahora": None}
    assert places.annotate([item], THU)[0]["abierta_ahora"] is False


def test_search_open_at_and_close_after():
    result = places.search(
        make_client(), "oficinas", lugar="36201", abierta_a="sábado 10:00", moment=THU
    )
    assert [r["nombre"] for r in result["resultados"]] == ["VIGO SUC 3. CALVARIO"]
    assert result["abierta_a"].startswith("2026-12-19T10:00")
    assert "aviso_horario" in result and "aviso" in result
    late = places.search(
        make_client(), "oficinas", lugar="36201", cierra_despues="20:00", moment=THU
    )
    assert late["cierra_despues"] == "20:00"
    assert {r["nombre"] for r in late["resultados"]} >= {"VIGO OP"}
    assert all(places.hours.closes_after(r, THU, 1200) for r in late["resultados"])


def test_nearby_one_per_kind():
    result = places.nearby(make_client(), lugar="36201", moment=THU)
    assert [r["categoria"] for r in result["resultados"]] == [
        "oficina",
        "citypaq",
        "punto",
        "buzon",
    ]
    citypaq = result["resultados"][1]
    assert citypaq["privado"] is False
    assert result["resultados"][3]["nombre"]  # el buzón usa el detalle como nombre
    assert result["totales"]["oficinas"] == 4


def test_nearby_open_now_skips_closed():
    result = places.nearby(make_client(), lugar="36201", open_now=True, moment=THU)
    office = result["resultados"][0]
    assert office["categoria"] == "oficina" and office["abierta_ahora"] is True
    assert result["resultados"][-1]["categoria"] == "buzon"
