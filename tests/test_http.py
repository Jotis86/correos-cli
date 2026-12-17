import httpx
import pytest

from correos.errors import ApiChangedError, BlockedError, UpstreamError

from .support import make_client

URL = "https://api1.correos.es/x"


def _client(response=None, exc=None, retries=0):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if exc is not None:
            raise exc
        return response

    return make_client(handler, retries=retries), calls


def test_user_agent_is_honest_and_no_keys():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={"ok": True})

    make_client(handler).get_json(URL, {})
    assert seen["user-agent"].startswith("correos-cli/")
    assert not any(k in seen for k in ("client_id", "client_secret", "ocp-apim-subscription-key"))


@pytest.mark.parametrize("status", [204, 404])
def test_not_found_statuses(status):
    client, _ = _client(httpx.Response(status))
    assert client.get_json(URL, {}) is None


def test_not_found_in_body_and_empty_body():
    client, _ = _client(httpx.Response(200, json={"code": "404", "message": "Not Found"}))
    assert client.get_json(URL, {}) is None
    client, _ = _client(httpx.Response(200, content=b"  "))
    assert client.get_json(URL, {}) is None


@pytest.mark.parametrize("status", [401, 403, 429])
def test_blocked(status):
    client, _ = _client(httpx.Response(status))
    with pytest.raises(BlockedError) as exc:
        client.get_json(URL, {})
    assert exc.value.exit_code == 5


def test_bad_request_and_not_json():
    client, _ = _client(httpx.Response(400))
    with pytest.raises(ApiChangedError):
        client.get_json(URL, {})
    client, _ = _client(httpx.Response(200, content=b"<html>"))
    with pytest.raises(ApiChangedError):
        client.get_json(URL, {})


def test_retries_server_errors_then_fails():
    client, calls = _client(httpx.Response(503), retries=2)
    with pytest.raises(UpstreamError) as exc:
        client.get_json(URL, {})
    assert calls["n"] == 3
    assert exc.value.http_status == 503


def test_other_status():
    client, _ = _client(httpx.Response(302))
    with pytest.raises(UpstreamError):
        client.get_json(URL, {})


def test_timeout_and_connection_errors():
    client, calls = _client(exc=httpx.ReadTimeout("t"), retries=1)
    with pytest.raises(UpstreamError, match="a tiempo"):
        client.get_json(URL, {})
    assert calls["n"] == 2
    client, _ = _client(exc=httpx.ConnectError("c"))
    with pytest.raises(UpstreamError, match="conectar"):
        client.get_json(URL, {})
    client.close()
