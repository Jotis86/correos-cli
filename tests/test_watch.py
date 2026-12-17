import json

import httpx
import pytest

from correos import watch
from correos.errors import UpstreamError, UsageError

from .support import CODE, correos_handler, fixture, make_client


@pytest.mark.parametrize(("text", "seconds"), [("900", 900), ("15m", 900), ("1h", 3600)])
def test_parse_interval(text, seconds):
    assert watch.parse_interval(text) == seconds


@pytest.mark.parametrize("text", ["1m", "abc", ""])
def test_parse_interval_rejects(text):
    with pytest.raises(UsageError):
        watch.parse_interval(text)


def test_check_webhook():
    assert watch.check_webhook(None) is None
    assert watch.check_webhook("https://example.com/hook") == "https://example.com/hook"
    with pytest.raises(UsageError):
        watch.check_webhook("ftp://x")


def test_state_store_roundtrip_and_corrupt(tmp_path):
    store = watch.StateStore(tmp_path)
    assert store.get(CODE) is None
    store.set(CODE, "a")
    assert store.get(CODE) == "a"
    store.path.write_text("[1,2]")
    assert store.load() == {}


def test_check_once_detects_change_and_posts_webhook(tmp_path):
    posted = []

    def hook(request):
        posted.append(json.loads(request.content))
        return httpx.Response(200)

    store = watch.StateStore(tmp_path)
    first = watch.check_once(
        make_client(), CODE, store, webhook="https://h.test", transport=httpx.MockTransport(hook)
    )
    assert first["cambio"] and first["primera_vez"] and first["webhook_ok"]
    assert posted[0]["codigo"] == CODE
    second = watch.check_once(make_client(), CODE, store, webhook="https://h.test")
    assert second["cambio"] is False
    assert "webhook_ok" not in second


def test_notify_failure():
    def boom(request):
        raise httpx.ConnectError("x")

    assert watch.notify("https://h.test", {}, httpx.MockTransport(boom)) is False
    assert (
        watch.notify("https://h.test", {}, httpx.MockTransport(lambda r: httpx.Response(500)))
        is False
    )


def test_run_emits_changes_until_delivered(tmp_path):
    full = fixture("envio_entregado.json")
    in_transit = fixture("envio_entregado.json")
    in_transit["shipment"][0]["events"] = in_transit["shipment"][0]["events"][:2]
    responses = [in_transit, in_transit, full]

    def handler(request):
        return httpx.Response(200, json=responses.pop(0))

    emitted, sleeps = [], []
    last = watch.run(
        make_client(handler),
        CODE,
        watch.StateStore(tmp_path),
        interval=300,
        emit=emitted.append,
        sleep=sleeps.append,
    )
    assert last["entregado"] is True
    assert [e["estado"] for e in emitted] == ["EN CAMINO", "ENTREGADO"]
    assert sleeps == [300, 300]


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
        CODE,
        watch.StateStore(tmp_path),
        interval=300,
        emit=lambda e: None,
        sleep=lambda s: None,
        on_error=errors.append,
    )
    assert len(errors) == 1 and last["entregado"]

    with pytest.raises(UpstreamError):
        watch.run(
            make_client(lambda r: httpx.Response(503)),
            CODE,
            watch.StateStore(tmp_path),
            interval=300,
            emit=lambda e: None,
            sleep=lambda s: None,
        )
    assert (
        watch.run(
            make_client(lambda r: httpx.Response(503)),
            CODE,
            watch.StateStore(tmp_path),
            interval=300,
            emit=lambda e: None,
            sleep=lambda s: None,
            on_error=lambda e: None,
            max_checks=2,
        )
        is None
    )


def test_run_max_checks_without_delivery(tmp_path):
    in_transit = fixture("envio_entregado.json")
    in_transit["shipment"][0]["events"] = in_transit["shipment"][0]["events"][:2]
    last = watch.run(
        make_client(lambda r: httpx.Response(200, json=in_transit)),
        CODE,
        watch.StateStore(tmp_path),
        interval=300,
        emit=lambda e: None,
        sleep=lambda s: None,
        max_checks=2,
    )
    assert last["entregado"] is False
