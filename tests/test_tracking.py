import pytest

from correos import tracking
from correos.errors import ApiChangedError, NotFoundError, UsageError

from .support import CODE, fixture, make_client


@pytest.mark.parametrize(
    ("code", "valid", "fmt"),
    [
        ("RR123456785ES", True, "upu_s10"),
        ("rr 1234 5678 5es", True, "upu_s10"),
        ("RR123456780ES", False, "upu_s10"),
        (CODE, True, "correos_paq"),
        ("ABC1234567890", True, "otro"),
        ("XX", False, None),
        ("", False, None),
    ],
)
def test_validate(code, valid, fmt):
    result = tracking.validate(code)
    assert result["valido"] is valid
    assert result["formato"] == fmt


def test_s10_check_digit_edge_cases():
    # 11 - (suma % 11) == 11 -> 5 ; == 10 -> 0
    assert tracking._s10_check_digit("00000000") == 5
    assert tracking.validate("RR000000005ES")["valido"]


def test_fetch_delivered():
    result = tracking.fetch(make_client(), CODE.lower())
    assert result["codigo"] == CODE
    assert result["entregado"] is True
    assert result["fase"] == 4
    assert result["estado"] == "ENTREGADO"
    assert result["ultimo_evento"] == "2026-04-13T14:50:51"
    assert result["num_eventos"] == 9
    first = result["eventos"][0]
    assert first == {
        "fecha": "2026-04-08T13:10:02",
        "fase": 2,
        "estado": "EN CAMINO",
        "resumen": "Admitido.",
        "detalle": "El envío ha tenido admisión en origen.",
        "unidad": "2145004",
    }


def test_fetch_not_found_is_exit_4():
    with pytest.raises(NotFoundError) as exc:
        tracking.fetch(make_client(), "PQ0000000000000000000000X")
    assert exc.value.exit_code == 4


def test_fetch_invalid_code_does_not_call_api():
    def boom(request):  # pragma: no cover - no debe llamarse
        raise AssertionError("no debería llamar a la API")

    with pytest.raises(UsageError):
        tracking.fetch(make_client(boom), "XX")


def test_normalize_error_code():
    raw = fixture("envio_entregado.json")
    raw["shipment"][0]["error"] = {"errorCode": "1", "errorDesc": "Envío no encontrado"}
    with pytest.raises(NotFoundError, match="no encontrado"):
        tracking.normalize(raw, CODE)


def test_normalize_api_changed():
    with pytest.raises(ApiChangedError):
        tracking.normalize({"foo": 1}, CODE)
    raw = fixture("envio_entregado.json")
    raw["shipment"][0]["events"] = "x"
    with pytest.raises(ApiChangedError):
        tracking.normalize(raw, CODE)


def test_normalize_in_transit_and_bad_dates():
    raw = fixture("envio_entregado.json")
    events = raw["shipment"][0]["events"][:3]
    events.append({**events[0], "eventDate": "fecha rara", "phase": None})
    raw["shipment"][0]["events"] = events
    raw["shipment"][0]["associatedShipments"] = [{"shipmentCode": "ab 123"}]
    result = tracking.normalize(raw, CODE)
    assert result["entregado"] is False
    assert result["estado"] == "EN CAMINO"
    assert result["envios_asociados"] == ["AB123"]
    assert result["eventos"][0]["fecha"] is None


def test_fetch_many_mixes_found_and_missing():
    result = tracking.fetch_many(make_client(), [CODE, "PQ0000000000000000000000X", "XX"])
    assert result["count"] == 3
    assert result["encontrados"] == 1
    assert result["entregados"] == 1
    assert [r["encontrado"] for r in result["envios"]] == [True, False, False]
