import json

import httpx
import pytest

from correos import notify, watch
from correos.errors import NotFoundError, UpstreamError, UsageError

from .support import CODE, correos_handler, fixture, make_client

OTHER = "RR123456785ES"


def in_transit():
    raw = fixture("envio_entregado.json")
    raw["shipment"][0]["events"] = raw["shipment"][0]["events"][:2]
    return raw


def single(code=CODE, name=None):
    return lambda: [(code, name)]


@pytest.mark.parametrize(("text", "seconds"), [("900", 900), ("15m", 900), ("1h", 3600)])
def test_parse_interval(text, seconds):
    assert watch.parse_interval(text) == seconds


@pytest.mark.parametrize("text", ["1m", "abc", ""])
def test_parse_interval_rejects(text):
    with pytest.raises(UsageError):
        watch.parse_interval(text)


def test_state_store_roundtrip_and_corrupt(tmp_path):
    store = watch.StateStore(tmp_path)
    assert store.get(CODE) is None
    store.set(CODE, "a")
    assert store.get(CODE) == "a"
    store.path.write_text("[1,2]")
    assert store.load() == {}


def test_check_once_detects_change_and_notifies(tmp_path):
    posted = []

    def hook(request):
        posted.append(json.loads(request.content))
        return httpx.Response(200)

    store = watch.StateStore(tmp_path)
    notifiers = notify.Notifiers(webhook="https://h.test")
    first = watch.check_once(
        make_client(),
        CODE,
        store,
        name="zapatillas",
        notifiers=notifiers,
        transport=httpx.MockTransport(hook),
    )
    assert first["cambio"] and first["primera_vez"]
    assert first["avisos"] == {"webhook": True}
    assert posted[0]["nombre"] == "zapatillas"
    second = watch.check_once(make_client(), CODE, store, notifiers=notifiers)
    assert second["cambio"] is False
    assert "avisos" not in second


def test_check_once_desktop_uses_runner(tmp_path, monkeypatch):
    # En Linux el aviso de escritorio usa notify-send si está instalado.
    monkeypatch.setattr(notify.shutil, "which", lambda name: f"/usr/bin/{name}")
    calls = []

    class Done:
        returncode = 0

    def runner(command, **kwargs):
        calls.append(command)
        return Done()

    event = watch.check_once(
        make_client(),
        CODE,
        watch.StateStore(tmp_path),
        notifiers=notify.Notifiers(desktop=True),
        run_command=runner,
    )
    assert event["avisos"] == {"escritorio": True}
    assert calls


def test_run_single_until_delivered(tmp_path):
    responses = [in_transit(), in_transit(), fixture("envio_entregado.json")]

    def handler(request):
        return httpx.Response(200, json=responses.pop(0))

    emitted, sleeps = [], []
    last = watch.run(
        make_client(handler),
        single(),
        watch.StateStore(tmp_path),
        interval=300,
        emit=emitted.append,
        sleep=sleeps.append,
    )
    assert last[0]["entregado"] is True
    assert [e["estado"] for e in emitted] == ["EN CAMINO", "ENTREGADO"]
    assert sleeps == [300, 300]


def test_run_many_skips_delivered_and_tolerates_not_found(tmp_path):
    calls = []
    base = correos_handler()

    def handler(request):
        calls.append(request.url.params.get("text"))
        return base(request)

    errors = []
    last = watch.run(
        make_client(handler),
        lambda: [(CODE, "zapas"), (OTHER, None)],
        watch.StateStore(tmp_path),
        interval=300,
        emit=lambda e: None,
        sleep=lambda s: None,
        stop_when_all_delivered=False,
        tolerate_not_found=True,
        on_error=errors.append,
        max_rounds=2,
    )
    assert [e["codigo"] for e in last] == [CODE]
    # El entregado no se vuelve a consultar en la segunda vuelta; el desconocido sí.
    assert calls == [CODE, OTHER, OTHER]
    assert all(isinstance(e, NotFoundError) for e in errors)


def test_run_single_not_found_raises(tmp_path):
    with pytest.raises(NotFoundError):
        watch.run(
            make_client(),
            single(OTHER),
            watch.StateStore(tmp_path),
            interval=300,
            emit=lambda e: None,
            sleep=lambda s: None,
            on_error=lambda e: None,
        )


def test_run_survives_upstream_errors(tmp_path):
    calls = {"n": 0}
    ok = correos_handler()

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        return ok(request)

    errors = []
    last = watch.run(
        make_client(handler),
        single(),
        watch.StateStore(tmp_path),
        interval=300,
        emit=lambda e: None,
        sleep=lambda s: None,
        on_error=errors.append,
    )
    assert len(errors) == 1 and last[0]["entregado"]

    with pytest.raises(UpstreamError):
        watch.run(
            make_client(lambda r: httpx.Response(503)),
            single(),
            watch.StateStore(tmp_path),
            interval=300,
            emit=lambda e: None,
            sleep=lambda s: None,
        )


def test_run_keeps_delivered_when_asked(tmp_path):
    calls = []
    base = correos_handler()

    def handler(request):
        calls.append(1)
        return base(request)

    watch.run(
        make_client(handler),
        single(),
        watch.StateStore(tmp_path),
        interval=300,
        emit=lambda e: None,
        sleep=lambda s: None,
        stop_when_all_delivered=False,
        skip_delivered=False,
        max_rounds=3,
    )
    assert len(calls) == 3


# --- Fases y silencio -------------------------------------------------------------------------

from datetime import datetime  # noqa: E402

NIGHT = datetime(2026, 12, 17, 23, 30)
DAY = datetime(2026, 12, 17, 10, 0)


def webhook_recorder():
    posted = []

    def hook(request):
        posted.append(json.loads(request.content))
        return httpx.Response(200)

    return posted, httpx.MockTransport(hook)


@pytest.mark.parametrize(("text", "phases"), [("3,4", {3, 4}), ("4", {4}), (" 2, 3 ", {2, 3})])
def test_parse_phases(text, phases):
    assert watch.parse_phases(text) == phases


@pytest.mark.parametrize("text", ["", "5", "a,b", "0,4"])
def test_parse_phases_rejects(text):
    with pytest.raises(UsageError):
        watch.parse_phases(text)


def test_parse_quiet():
    assert watch.parse_quiet("23:00-08:00") == (1380, 480)
    assert watch.parse_quiet("13-15") == (780, 900)
    for text in ("noche", "10:00-10:00", "25:00-01:00", "-08:00"):
        with pytest.raises(UsageError):
            watch.parse_quiet(text)


def test_policy():
    assert watch.Policy().wants({"fase": 2}) is True
    only_delivered = watch.Policy(phases=frozenset({4}))
    assert only_delivered.wants({"fase": 2}) is False
    assert only_delivered.wants({"fase": 4}) is True
    assert only_delivered.wants({"fase": 2, "parado": True}) is True
    assert watch.Policy().is_quiet() is False
    overnight = (1380, 480)
    assert watch.Policy(quiet=overnight, clock=lambda: NIGHT).is_quiet() is True
    assert watch.Policy(quiet=overnight, clock=lambda: DAY).is_quiet() is False
    lunch = (780, 900)
    assert watch.Policy(quiet=lunch, clock=lambda: DAY.replace(hour=14)).is_quiet() is True
    assert watch.Policy(quiet=lunch, clock=lambda: DAY).is_quiet() is False


def test_check_once_skips_unwanted_phase(tmp_path):
    posted, transport = webhook_recorder()
    event = watch.check_once(
        make_client(),
        CODE,
        watch.StateStore(tmp_path),
        notifiers=notify.Notifiers(webhook="https://h.test"),
        policy=watch.Policy(phases=frozenset({3})),
        transport=transport,
    )
    assert event["cambio"] is True and event["aviso"] == "omitido"
    assert "avisos" not in event and posted == []


def test_quiet_hours_defer_and_flush(tmp_path):
    posted, transport = webhook_recorder()
    store = watch.StateStore(tmp_path)
    notifiers = notify.Notifiers(webhook="https://h.test")
    event = watch.check_once(
        make_client(),
        CODE,
        store,
        name="zapas",
        notifiers=notifiers,
        policy=watch.Policy(quiet=(1380, 480), clock=lambda: NIGHT),
        transport=transport,
    )
    assert event["aviso"] == "aplazado" and posted == []
    assert list(store.pending()) == [CODE]
    # Aún de noche no se envía; de día, sí, y una sola vez.
    night = watch.Policy(quiet=(1380, 480), clock=lambda: NIGHT)
    assert watch.flush_pending(store, notifiers, night, transport=transport) == []
    day = watch.Policy(quiet=(1380, 480), clock=lambda: DAY)
    sent = watch.flush_pending(store, notifiers, day, transport=transport)
    assert sent[0]["aviso"] == "enviado_tras_silencio" and sent[0]["avisos"] == {"webhook": True}
    assert posted[0]["nombre"] == "zapas"
    assert store.pending() == {}
    assert watch.flush_pending(store, notifiers, day, transport=transport) == []
    assert watch.flush_pending(store, None, day) == []


def test_pending_store_corrupt(tmp_path):
    store = watch.StateStore(tmp_path)
    store.pending_path.write_text("[1]")
    assert store.pending() == {}
    store.pending_path.write_text('{"a": 1, "b": {"codigo": "b"}}')
    assert list(store.pending()) == ["b"]


def test_run_waits_for_quiet_hours_before_exiting(tmp_path):
    posted, transport = webhook_recorder()
    times = iter([NIGHT, NIGHT, NIGHT, DAY, DAY])
    emitted, sleeps = [], []
    watch.run(
        make_client(),
        single(),
        watch.StateStore(tmp_path),
        interval=300,
        emit=emitted.append,
        notifiers=notify.Notifiers(webhook="https://h.test"),
        policy=watch.Policy(quiet=(1380, 480), clock=lambda: next(times)),
        transport=transport,
        sleep=sleeps.append,
    )
    # Entregado a las 23:30: espera una vuelta y avisa al acabar el silencio.
    assert [e.get("aviso") for e in emitted] == ["aplazado", "enviado_tras_silencio"]
    assert len(posted) == 1 and sleeps == [300, 300]
