import pytest

from correos import postal
from correos.errors import ApiChangedError, NotFoundError, UsageError

from .support import make_client


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("36201", True),
        ("01001", True),
        ("52001", True),
        ("00123", False),
        ("53001", False),
        ("3620", False),
        ("abcde", False),
    ],
)
def test_is_postal_code(value, ok):
    assert postal.is_postal_code(value) is ok


def test_parse_suggestion_full_and_cp_only():
    full = postal.parse_suggestion(
        {
            "text": "Rua Urzaiz 10, 36201, Vigo, Pontevedra, Galicia, ESP",
            "latitude": 1,
            "longitude": 2,
        }
    )
    assert full["direccion"] == "Rua Urzaiz 10"
    assert full["codigo_postal"] == "36201"
    assert (full["municipio"], full["provincia"], full["comunidad"]) == (
        "Vigo",
        "Pontevedra",
        "Galicia",
    )
    cp_only = postal.parse_suggestion({"text": "36201, Vigo, Pontevedra, Galicia, ESP"})
    assert cp_only["direccion"] is None
    assert cp_only["municipio"] == "Vigo"
    odd = postal.parse_suggestion({"text": "Algo raro 99999 sin comas"})
    assert odd["codigo_postal"] == "99999"


def test_lookup_address():
    result = postal.lookup(make_client(), "Urzaiz 10 Vigo", limit=2)
    assert result["codigo_postal"] == "36201"
    assert result["count"] == 2
    assert "nucleos" not in result


def test_lookup_address_with_detail():
    result = postal.lookup(make_client(), "Urzaiz 10 Vigo", detail=True)
    assert {n["codigo_postal"] for n in result["nucleos"]} == {"36201"}


def test_lookup_postal_code_card():
    result = postal.lookup(make_client(), "36201")
    assert result["municipio"] == "Vigo"
    assert result["provincia"] == "Pontevedra"
    assert {n["nucleo"] for n in result["nucleos"]} == {"VIGO", "CÍES (DIS)"}
    assert "36201" not in result["cercanos"]
    assert "36202" in result["cercanos"]


def test_lookup_not_found_and_short():
    with pytest.raises(NotFoundError):
        postal.lookup(make_client(), "zzqxqzzqx")
    with pytest.raises(UsageError):
        postal.lookup(make_client(), "ab")


def test_suggestions_api_changed():
    client = make_client(lambda r: __import__("httpx").Response(200, json={"x": 1}))
    with pytest.raises(ApiChangedError):
        postal.suggestions(client, "Urzaiz")


def test_zone_geojson_and_contains():
    feature = postal.zone(make_client(), "36201", address="Urzaiz 10 Vigo")
    assert feature["type"] == "Feature"
    assert feature["geometry"]["type"] == "Polygon"
    props = feature["properties"]
    assert props["dentro"] is True
    assert props["codigo_postal_direccion"] == "36201"
    outside = postal.zone(make_client(), "36201", point=(42.2254, -8.7537))
    assert outside["properties"]["dentro"] is False
    plain = postal.zone(make_client(), "36201")
    assert "dentro" not in plain["properties"]
    assert len(plain["properties"]["bbox"]) == 4


def test_zone_errors():
    with pytest.raises(UsageError):
        postal.zone(make_client(), "999")
    with pytest.raises(NotFoundError):
        postal.zone(make_client(), "28001")


def test_rings_to_geometry_with_hole_and_parts():
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]  # horario -> exterior ESRI
    hole = [[2, 2], [4, 2], [4, 4], [2, 4], [2, 2]]  # antihorario -> hueco
    island = [[20, 0], [20, 5], [25, 5], [25, 0], [20, 0]]
    geometry = postal.rings_to_geometry([outer, hole, island])
    assert geometry["type"] == "MultiPolygon"
    assert len(geometry["coordinates"][0]) == 2
    rings = [outer, hole, island]
    assert postal.rings_contain(rings, 5, 5)
    assert not postal.rings_contain(rings, 3, 3)
    assert postal.rings_contain(rings, 22, 2)
    # Solo anillos antihorarios: se tratan como exteriores.
    assert postal.rings_to_geometry([hole])["type"] == "Polygon"


def test_reverse_verified_inside():
    result = postal.reverse(make_client(), 42.235754, -8.71979)
    assert result["codigo_postal"] == "36201"
    assert result["verificado"] is True
    assert result["municipio"] == "VIGO"
    assert "36202" in result["cercanos"]


def test_reverse_unverified_falls_back_to_first():
    result = postal.reverse(make_client(), 42.2254, -8.7537)
    assert result["codigo_postal"] == "36201"
    assert result["verificado"] is False


def test_reverse_errors():
    import httpx

    with pytest.raises(UsageError):
        postal.reverse(make_client(), 99, 0)
    empty = make_client(lambda r: httpx.Response(200, json={"postalCodes": []}))
    with pytest.raises(NotFoundError):
        postal.reverse(empty, 42.0, -8.0)


# --- comprobar --------------------------------------------------------------------------------


def test_check_wrong_and_right_cp():
    wrong = postal.check_address(make_client(), "Rua Urzaiz 10, 36205 Vigo")
    assert wrong["correcto"] is False
    assert wrong["cp_correos"] == "36201"
    assert wrong["confianza"] == "alta"
    assert "36201" in wrong["motivo"]
    right = postal.check_address(make_client(), "Rúa Urzaiz 10, 36201 Vigo")
    assert right["correcto"] is True


def test_check_without_cp_or_number():
    no_cp = postal.check_address(make_client(), "Urzaiz 10 Vigo")
    assert no_cp["correcto"] is None and no_cp["cp_correos"] == "36201"
    no_number = postal.check_address(make_client(), "Rua Urzaiz, 36201 Vigo")
    assert no_number["confianza"] == "baja" and "aviso" in no_number


@pytest.mark.parametrize(
    "text",
    [
        "Rua Urzaiz 7, 36201 Vigo",  # el número no coincide
        "Rua Urzaiz 10 Lugo",  # otro municipio y sin CP
    ],
)
def test_check_rejects_doubtful_matches(text):
    with pytest.raises(NotFoundError) as exc:
        postal.check_address(make_client(), text)
    assert "sugerencias" in exc.value.to_payload()["error"]


def test_check_retries_without_cp():
    import httpx

    from .support import fixture

    queries = []

    def handler(request):
        text = request.url.params.get("text", "")
        queries.append(text)
        if "36299" in text:
            return httpx.Response(200, json=fixture("suggestions_36201.json"))
        return httpx.Response(200, json=fixture("suggestions_urzaiz.json"))

    result = postal.check_address(make_client(handler), "Rua Urzaiz 10, 36299 Vigo")
    assert queries == ["Rua Urzaiz 10, 36299 Vigo", "Rua Urzaiz 10 Vigo"]
    assert result["cp_correos"] == "36201" and result["correcto"] is False


def test_check_too_short():
    with pytest.raises(UsageError):
        postal.check_address(make_client(), "abc")
