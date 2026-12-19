import json
import subprocess

import httpx
import pytest

from correos import notify
from correos.errors import UsageError

EVENT = {
    "codigo": "PQ0TST0000000000000001X",
    "nombre": "zapatillas",
    "estado": "EN ENTREGA",
    "resumen": "En reparto",
    "ultimo_evento": "2026-04-13T14:50:27",
    "entregado": False,
}


def test_configure():
    assert not notify.configure()
    n = notify.configure(webhook="https://x.test/h", ntfy="mi-tema", desktop=True)
    assert n.ntfy == "https://ntfy.sh/mi-tema" and n.desktop and n
    assert notify.configure(ntfy="https://ntfy.example.com/tema").ntfy.endswith("/tema")
    env = {notify.TELEGRAM_TOKEN_ENV: "t", notify.TELEGRAM_CHAT_ENV: "c"}
    assert notify.configure(telegram=True, env=env).telegram == ("t", "c")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"webhook": "ftp://x"},
        {"ntfy": "tema con espacios"},
        {"telegram": True, "env": {}},
    ],
)
def test_configure_rejects(kwargs):
    with pytest.raises(UsageError):
        notify.configure(**kwargs)


def test_message():
    text = notify.message(EVENT)
    assert text.startswith("📦 zapatillas: EN ENTREGA · En reparto")
    assert "PQ0TST" in text and "2026-04-13 14:50:27" in text
    done = notify.message({"codigo": "X", "entregado": True})
    assert done == "✅ X: sin estado"
    assert notify.title({"codigo": "X"}) == "Correos: X"


def test_send_all_channels(monkeypatch):
    # En Linux el aviso de escritorio usa notify-send si está instalado.
    monkeypatch.setattr(notify.shutil, "which", lambda name: f"/usr/bin/{name}")
    seen = {}

    def handler(request):
        seen[request.url.host] = request
        return httpx.Response(200)

    class Done:
        returncode = 0

    commands = []
    result = notify.send(
        EVENT,
        notify.Notifiers(
            webhook="https://hook.test/x",
            ntfy="https://ntfy.sh/tema",
            telegram=("TOKEN", "42"),
            desktop=True,
        ),
        transport=httpx.MockTransport(handler),
        run=lambda cmd, **kw: commands.append(cmd) or Done(),
    )
    assert result == {"webhook": True, "ntfy": True, "telegram": True, "escritorio": True}
    assert json.loads(seen["hook.test"].content)["codigo"] == EVENT["codigo"]
    ntfy = seen["ntfy.sh"]
    assert ntfy.headers["Title"] == "Correos: zapatillas"
    assert ntfy.headers["Tags"] == "package"
    assert "En reparto" in ntfy.content.decode()
    telegram = seen["api.telegram.org"]
    assert telegram.url.path == "/botTOKEN/sendMessage"
    assert json.loads(telegram.content)["chat_id"] == "42"
    assert commands


def test_send_failures():
    def boom(request):
        raise httpx.ConnectError("x")

    result = notify.send(
        EVENT, notify.Notifiers(webhook="https://h.test"), transport=httpx.MockTransport(boom)
    )
    assert result == {"webhook": False}


def test_desktop_platforms(monkeypatch):
    class Done:
        returncode = 0

    captured = []
    ok = notify.desktop(
        'Tí"tulo', "cuerpo", run=lambda cmd, **kw: captured.append(cmd) or Done(), platform="darwin"
    )
    assert ok and captured[0][0] == "osascript"
    assert '\\"' in captured[0][2]

    monkeypatch.setattr(notify.shutil, "which", lambda name: None)
    assert notify.desktop("t", "b", platform="linux") is False
    monkeypatch.setattr(notify.shutil, "which", lambda name: "/usr/bin/notify-send")
    assert notify.desktop("t", "b", run=lambda cmd, **kw: Done(), platform="linux")

    def broken(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 10)

    assert notify.desktop("t", "b", run=broken, platform="darwin") is False


def test_message_stuck():
    text = notify.message({**EVENT, "parado": True, "horas_sin_movimiento": 80.0})
    assert text.startswith("⚠️ zapatillas")
    assert "hace 3 días" in text


def test_ntfy_stuck_tag():
    seen = {}

    def handler(request):
        seen["tags"] = request.headers["Tags"]
        return httpx.Response(200)

    notify.send(
        {**EVENT, "parado": True},
        notify.Notifiers(ntfy="https://ntfy.sh/t"),
        transport=httpx.MockTransport(handler),
    )
    assert seen["tags"] == "warning"
