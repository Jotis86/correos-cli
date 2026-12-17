"""Cliente HTTP mínimo para la API de la web de Correos.

Sin cookies, sin claves y con un User-Agent honesto. Reintenta poco y separa las peticiones.
La API devuelve "no encontrado" de tres formas: 204 sin cuerpo, 404, o 200 con
{"code": "404", ...} en el cuerpo. Las tres se traducen a `None`.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from . import config
from .errors import ApiChangedError, BlockedError, UpstreamError


class Client:
    def __init__(
        self,
        *,
        timeout: float = config.TIMEOUT_SECONDS,
        pacing: float = config.PACING_SECONDS,
        retries: int = config.RETRIES,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.pacing = pacing
        self.retries = retries
        self._last = 0.0
        self._http = httpx.Client(
            timeout=timeout,
            headers={"User-Agent": config.user_agent(), "Accept": "application/json"},
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def _wait(self) -> None:
        if self.pacing <= 0:
            return
        delta = time.monotonic() - self._last
        if delta < self.pacing:
            time.sleep(self.pacing - delta)

    def get_json(self, url: str, params: dict[str, Any]) -> Any | None:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            self._wait()
            try:
                response = self._http.get(url, params=params)
            except httpx.TimeoutException as exc:
                last_error = exc
                continue
            except httpx.HTTPError as exc:
                last_error = exc
                continue
            finally:
                self._last = time.monotonic()

            status = response.status_code
            if status in (204, 404):
                return None
            if status in (401, 403, 429):
                raise BlockedError(http_status=status)
            if status >= 500:
                last_error = UpstreamError(http_status=status)
                if attempt < self.retries:
                    time.sleep(min(2.0, 0.5 * (attempt + 1)) if self.pacing > 0 else 0)
                continue
            if status == 400:
                raise ApiChangedError(
                    "Correos ha rechazado los parámetros de la consulta; la API puede haber cambiado",
                    http_status=status,
                )
            if status != 200:
                raise UpstreamError(http_status=status)
            if not response.content.strip():
                return None
            try:
                data = response.json()
            except json.JSONDecodeError as exc:
                raise ApiChangedError("Correos ha devuelto algo que no es JSON") from exc
            if isinstance(data, dict) and str(data.get("code", "")) == "404" and "message" in data:
                return None
            return data

        if isinstance(last_error, UpstreamError):
            raise last_error
        if isinstance(last_error, httpx.TimeoutException):
            raise UpstreamError("Correos no ha respondido a tiempo; inténtalo más tarde")
        raise UpstreamError("no se ha podido conectar con Correos; revisa la conexión")
