from datetime import datetime, timedelta, timezone

import pytest

from correos import hours
from correos.errors import UsageError

TZ = timezone(timedelta(hours=1))
# Jueves 17/12/2026 10:15
THU = datetime(2026, 12, 17, 10, 15, tzinfo=TZ)


def office(**days):
    base = {k: None for k in hours.DAY_KEYS}
    base.update(days)
    return {"horario": base}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("DE 08:30 A 20:30", [(510, 1230)]),
        ("DE 11:00 A 13:30 Y DE 14:00 A 18:00", [(660, 810), (840, 1080)]),
        ("10:00-17:00", [(600, 1020)]),
        ("SIN SERVICIO", []),
        ("-", []),
        (None, []),
        ("22:00-02:00", [(1320, 1560)]),
        ("CONSULTAR", None),
    ],
)
def test_parse_intervals(text, expected):
    assert hours.parse_intervals(text) == expected


def test_is_open_and_minutes_to_close():
    item = office(jueves="DE 08:30 A 20:30")
    assert hours.is_open_at(item, THU) is True
    assert hours.minutes_to_close(item, THU) == 20 * 60 + 30 - (10 * 60 + 15)
    assert hours.is_open_at(item, THU.replace(hour=21)) is False
    assert hours.minutes_to_close(item, THU.replace(hour=21)) is None


def test_split_shift_and_sunday_uses_holidays():
    item = office(jueves="DE 09:00 A 14:00 Y DE 17:00 A 20:00", festivos="DE 10:00 A 12:00")
    assert hours.is_open_at(item, THU.replace(hour=15)) is False
    assert hours.is_open_at(item, THU.replace(hour=18)) is True
    sunday = THU + timedelta(days=3)
    assert hours.day_key(sunday) == "festivos"
    assert hours.is_open_at(item, sunday.replace(hour=11)) is True


def test_overnight_from_yesterday():
    item = office(miercoles="22:00-02:00")
    assert hours.is_open_at(item, THU.replace(hour=1, minute=0)) is True
    assert hours.is_open_at(item, THU.replace(hour=3, minute=0)) is False


def test_24h_and_unknown():
    assert hours.is_open_at({"24h": True}, THU) is True
    assert hours.minutes_to_close({"24h": True}, THU) is None
    assert hours.is_open_at({}, THU) is None
    assert hours.is_open_at(office(jueves="CONSULTAR"), THU) is None
    assert hours.closes_after({}, THU, 600) is None


def test_closes_after():
    item = office(jueves="DE 08:30 A 20:30")
    assert hours.closes_after(item, THU, hours.parse_hhmm("20:00")) is True
    assert hours.closes_after(item, THU, hours.parse_hhmm("21:00")) is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sábado 11:00", datetime(2026, 12, 19, 11, 0, tzinfo=TZ)),
        ("SABADO 11", datetime(2026, 12, 19, 11, 0, tzinfo=TZ)),
        ("jueves 9:30", datetime(2026, 12, 17, 9, 30, tzinfo=TZ)),
        ("miércoles 9:30", datetime(2026, 12, 23, 9, 30, tzinfo=TZ)),
        ("mañana 9.30", datetime(2026, 12, 18, 9, 30, tzinfo=TZ)),
        ("hoy 18h", datetime(2026, 12, 17, 18, 0, tzinfo=TZ)),
        ("18:30", datetime(2026, 12, 17, 18, 30, tzinfo=TZ)),
        ("2026-12-24 10:00", datetime(2026, 12, 24, 10, 0, tzinfo=TZ)),
    ],
)
def test_parse_when(text, expected):
    assert hours.parse_when(text, THU) == expected


@pytest.mark.parametrize(
    "text", ["", "luna 9", "sábado", "sábado 25:00", "2026-13-01 10:00", "a b c"]
)
def test_parse_when_rejects(text):
    with pytest.raises(UsageError):
        hours.parse_when(text, THU)


def test_parse_hhmm_and_fmt():
    assert hours.parse_hhmm("24:00") == 1440
    with pytest.raises(UsageError):
        hours.parse_hhmm("24:30")
    assert hours.fmt_minute(1230) == "20:30"
    assert hours.now().tzinfo is not None


def test_local_now_canary():
    moment = datetime(2026, 12, 17, 10, 15, tzinfo=hours.ZoneInfo(hours.TZ_NAME))
    canary = hours.local_now({"codigo_postal": "35001"}, moment)
    assert canary.hour == 9
    assert hours.local_now({"codigo_postal": "36201"}, moment) is moment
    item = {"codigo_postal": "38001", "horario": {"jueves": "DE 08:30 A 14:00"}}
    assert hours.minutes_to_close(item, hours.local_now(item, moment)) == 14 * 60 - (9 * 60 + 15)


def test_weekday_holiday_uses_holiday_hours():
    # Martes 8/12/2026 es festivo nacional: vale el horario de "festivos" (aquí, cerrado).
    item = {**office(martes="DE 08:30 A 20:30"), "codigo_postal": "36201"}
    holiday = datetime(2026, 12, 8, 10, 0, tzinfo=TZ)
    assert hours.day_key(holiday) == "festivos"
    assert hours.is_open_at(item, holiday) is False
    assert hours.is_open_at(item, holiday + timedelta(days=7)) is True


def test_regional_holiday_uses_postal_code():
    # Viernes 11/9/2026: Diada en Barcelona, día normal en Vigo.
    diada = datetime(2026, 9, 11, 10, 0, tzinfo=TZ)
    barcelona = {**office(viernes="DE 08:30 A 20:30"), "codigo_postal": "08001"}
    vigo = {**barcelona, "codigo_postal": "36201"}
    assert hours.is_open_at(barcelona, diada) is False
    assert hours.minutes_to_close(barcelona, diada) is None
    assert hours.is_open_at(vigo, diada) is True
