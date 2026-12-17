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
