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
