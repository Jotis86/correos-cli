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


def test_country_name():
    assert tracking.validate("LX123456785CN")["pais_origen_nombre"] == "China"
    assert tracking.validate("RR123456785ZZ")["pais_origen_nombre"] is None


def test_read_codes(tmp_path):
    text = "# mis envíos\nPQ0TST0000000000000001X,zapatillas\n\n rr123456785es ; regalo\nPQ0TST0000000000000001X\n"
    assert tracking.read_codes(None, text) == [CODE, "RR123456785ES"]
    path = tmp_path / "codigos.txt"
    path.write_text(text)
    assert tracking.read_codes(path) == [CODE, "RR123456785ES"]
    assert tracking.read_codes(None) == []
    with pytest.raises(UsageError):
        tracking.read_codes(tmp_path / "no-existe.txt")


def test_fetch_many_limit():
    with pytest.raises(UsageError):
        tracking.fetch_many(make_client(), ["RR123456785ES"] * (tracking.MAX_CODES + 1))


# --- Envíos parados ---------------------------------------------------------------------------

from datetime import datetime  # noqa: E402


def _in_transit():
    raw = fixture("envio_entregado.json")
    # Último evento: jueves 09/04/2026 18:48:01
    raw["shipment"][0]["events"] = raw["shipment"][0]["events"][:3]
    return raw


def test_timing_delivered():
    result = tracking.normalize(fixture("envio_entregado.json"), CODE)
    assert result["dias_en_transito"] == 5.1
    assert result["horas_sin_movimiento"] is None
    assert result["parado"] is False


@pytest.mark.parametrize(
    ("now", "stuck"),
    [
        (datetime(2026, 4, 10, 18, 0), False),  # viernes: un día
        (datetime(2026, 4, 13, 10, 0), False),  # lunes: 87 h reales, 39 laborables
        (datetime(2026, 4, 14, 19, 0), True),  # martes: 72 laborables
    ],
)
def test_timing_stuck_skips_weekends(now, stuck):
    result = tracking.normalize(_in_transit(), CODE, now=now)
    assert result["entregado"] is False
    assert result["parado"] is stuck
    assert result["horas_sin_movimiento"] > 0


def test_business_hours_between():
    thursday = datetime(2026, 4, 9, 12, 0)
    assert tracking.business_hours_between(thursday, thursday) == 0
    assert tracking.business_hours_between(thursday, datetime(2026, 4, 10, 12, 0)) == 24
    # De viernes 12:00 a lunes 12:00 solo cuentan 12 h del viernes y 12 h del lunes.
    assert (
        tracking.business_hours_between(datetime(2026, 4, 10, 12, 0), datetime(2026, 4, 13, 12, 0))
        == 24
    )


def test_timing_without_dates():
    assert tracking.timing([{"fecha": None}], False) == {
        "dias_en_transito": None,
        "horas_sin_movimiento": None,
        "parado": False,
        "umbral_parado_horas": 48,
    }


def test_business_hours_skip_national_holidays():
    # Martes 8 de diciembre de 2026 (Inmaculada) no cuenta: solo 12 h del lunes y 12 del miércoles.
    monday, wednesday = datetime(2026, 12, 7, 12, 0), datetime(2026, 12, 9, 12, 0)
    assert tracking.business_hours_between(monday, wednesday) == 24


@pytest.mark.parametrize(
    ("code", "threshold"),
    [
        (CODE, 48),
        ("RR123456785ES", 48),  # S10 de España: nacional
        ("LX123456785CN", 120),  # S10 del extranjero
    ],
)
def test_stuck_threshold_by_origin(code, threshold):
    assert tracking.stuck_threshold(code) == threshold


def test_custom_stuck_threshold():
    # Lunes 13/04 10:00: 39 h laborables sin eventos. Con 24 ya está parado.
    monday = datetime(2026, 4, 13, 10, 0)
    default = tracking.normalize(_in_transit(), CODE, now=monday)
    assert default["parado"] is False and default["umbral_parado_horas"] == 48
    custom = tracking.normalize(_in_transit(), CODE, now=monday, stuck_hours=24)
    assert custom["parado"] is True and custom["umbral_parado_horas"] == 24
    assert tracking.fetch(make_client(), CODE, stuck_hours=24)["umbral_parado_horas"] == 24


def test_invalid_stuck_threshold():
    assert tracking.check_threshold(None) is None
    with pytest.raises(UsageError):
        tracking.check_threshold(0)
    with pytest.raises(UsageError):
        tracking.fetch_many(make_client(), [CODE], stuck_hours=-1)
