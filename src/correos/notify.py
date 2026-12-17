"""Avisos de `watch`: webhook JSON, ntfy, Telegram y notificación de escritorio.

Ningún aviso corta la vigilancia: si uno falla, se marca como `false` en `avisos` y se sigue.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from . import config
from .errors import UsageError

NTFY_BASE = "https://ntfy.sh"
TELEGRAM_TOKEN_ENV = "CORREOS_TELEGRAM_TOKEN"
TELEGRAM_CHAT_ENV = "CORREOS_TELEGRAM_CHAT"
_TOPIC = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass
class Notifiers:
    webhook: str | None = None
    ntfy: str | None = None
    telegram: tuple[str, str] | None = None
    desktop: bool = False

    def __bool__(self) -> bool:
        return bool(self.webhook or self.ntfy or self.telegram or self.desktop)


def configure(
    *,
    webhook: str | None = None,
    ntfy: str | None = None,
    telegram: bool = False,
    desktop: bool = False,
    env: dict[str, str] | None = None,
) -> Notifiers:
    env = dict(os.environ) if env is None else env
    if webhook is not None and not re.match(r"^https?://[^\s/]+", webhook):
        raise UsageError("--webhook debe ser una URL http(s)")
    ntfy_url = None
    if ntfy is not None:
        if re.match(r"^https?://[^\s/]+/[A-Za-z0-9_-]+$", ntfy):
            ntfy_url = ntfy
        elif _TOPIC.match(ntfy):
            ntfy_url = f"{NTFY_BASE}/{ntfy}"
        else:
            raise UsageError("--ntfy debe ser un tema (letras, números, - y _) o una URL completa")
    chat = None
    if telegram:
        token, chat_id = env.get(TELEGRAM_TOKEN_ENV), env.get(TELEGRAM_CHAT_ENV)
        if not token or not chat_id:
            raise UsageError(
                f"--telegram necesita las variables {TELEGRAM_TOKEN_ENV} y {TELEGRAM_CHAT_ENV}"
            )
        chat = (token, chat_id)
    return Notifiers(webhook=webhook, ntfy=ntfy_url, telegram=chat, desktop=desktop)


def title(event: dict[str, Any]) -> str:
    return f"Correos: {event.get('nombre') or event['codigo']}"


def message(event: dict[str, Any]) -> str:
    """Texto legible: '📦 zapatillas: EN REPARTO · Envío en reparto para su entrega'."""
    who = event.get("nombre") or event["codigo"]
    icon = "✅" if event.get("entregado") else "⚠️" if event.get("parado") else "📦"
    parts = [p for p in (event.get("estado"), event.get("resumen")) if p]
    text = f"{icon} {who}: {' · '.join(parts) or 'sin estado'}"
    if event.get("parado") and event.get("horas_sin_movimiento") is not None:
        days = event["horas_sin_movimiento"] / 24
        text += f"\nSin movimiento desde hace {days:.0f} días: quizá toque reclamar"
    if event.get("nombre"):
        text += f"\n{event['codigo']}"
    if event.get("ultimo_evento"):
        text += f"\n{event['ultimo_evento'].replace('T', ' ')}"
    return text


def _post(url: str, transport: httpx.BaseTransport | None, **kwargs: Any) -> bool:
    headers = {"User-Agent": config.user_agent(), **kwargs.pop("headers", {})}
    try:
        with httpx.Client(timeout=10, transport=transport) as http:
            response = http.post(url, headers=headers, **kwargs)
        return response.status_code < 400
    except httpx.HTTPError:
        return False


def _applescript_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def desktop(
    head: str, body: str, run: Callable[..., Any] = subprocess.run, platform: str = sys.platform
) -> bool:
    if platform == "darwin":
        script = f"display notification {_applescript_string(body)} with title {_applescript_string(head)}"
        command = ["osascript", "-e", script]
    elif shutil.which("notify-send"):
        command = ["notify-send", head, body]
    else:
        return False
    try:
        result = run(command, capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return getattr(result, "returncode", 1) == 0


def send(
    event: dict[str, Any],
    notifiers: Notifiers,
    *,
    transport: httpx.BaseTransport | None = None,
    run: Callable[..., Any] = subprocess.run,
) -> dict[str, bool]:
    results: dict[str, bool] = {}
    text = message(event)
    if notifiers.webhook:
        results["webhook"] = _post(notifiers.webhook, transport, json=event)
    if notifiers.ntfy:
        results["ntfy"] = _post(
            notifiers.ntfy,
            transport,
            content=text.encode("utf-8"),
            # Las cabeceras HTTP van en latin-1: el título sin emojis ni caracteres raros.
            headers={
                "Title": title(event).encode("latin-1", "replace").decode("latin-1"),
                "Tags": "white_check_mark"
                if event.get("entregado")
                else "warning"
                if event.get("parado")
                else "package",
            },
        )
    if notifiers.telegram:
        token, chat = notifiers.telegram
        results["telegram"] = _post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            transport,
            json={"chat_id": chat, "text": text, "disable_web_page_preview": True},
        )
    if notifiers.desktop:
        results["escritorio"] = desktop(title(event), text, run=run)
    return results
