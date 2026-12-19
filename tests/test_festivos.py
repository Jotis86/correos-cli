from datetime import date

import pytest

from correos import festivos


@pytest.mark.parametrize(
    ("postal_code", "subdiv"),
    [
        ("28013", "MD"),
        ("08001", "CT"),
        ("36201", "GA"),
        ("35001", "CN"),
        ("51001", "CE"),
        ("99000", None),
        ("2801", None),
        ("2801a", None),
        (None, None),
    ],
)
def test_subdivision(postal_code, subdiv):
    assert festivos.subdivision(postal_code) == subdiv


def test_every_province_has_a_community():
    assert sorted(festivos.SUBDIVISIONS) == [f"{n:02d}" for n in range(1, 53)]


def test_national_holiday_without_postal_code():
    assert festivos.holiday(date(2026, 12, 8)) == "Inmaculada Concepción"
    assert festivos.holiday(date(2026, 12, 17)) is None


def test_regional_holiday_depends_on_postal_code():
    # 11 de septiembre: Diada en Cataluña, día normal en Galicia y sin CP.
    diada = date(2026, 9, 11)
    assert festivos.holiday(diada, "08001")
    assert festivos.holiday(diada, "36201") is None
    assert festivos.holiday(diada) is None
