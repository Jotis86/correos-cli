"""Errores tipados y códigos de salida.

Errores a stderr como {"error": {...}}; stdout solo lleva el resultado. Los códigos son estables
para que un script pueda distinguir "no existe" de "Correos falla".
"""

from __future__ import annotations

from typing import Any

EXIT_INTERNAL = 1
EXIT_USAGE = 2
EXIT_NOT_FOUND = 4
EXIT_UPSTREAM = 5
EXIT_API_CHANGED = 7


class CorreosError(Exception):
    error_type = "internal"
    exit_code = EXIT_INTERNAL
    default_message = "error interno"

    def __init__(
        self,
        message: str | None = None,
        *,
        http_status: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)
        self.http_status = http_status
        self.extra = extra or {}

    def to_payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {
            "type": self.error_type,
            "message": self.message,
            "exit_code": self.exit_code,
        }
        if self.http_status is not None:
            error["http_status"] = self.http_status
        error.update(self.extra)
        return {"error": error}


class UsageError(CorreosError):
    error_type = "usage"
    exit_code = EXIT_USAGE
    default_message = "argumentos inválidos"


class NotFoundError(CorreosError):
    error_type = "not_found"
    exit_code = EXIT_NOT_FOUND
    default_message = "sin resultados"


class UpstreamError(CorreosError):
    error_type = "upstream_unavailable"
    exit_code = EXIT_UPSTREAM
    default_message = "Correos no responde o ha devuelto un error; inténtalo más tarde"


class BlockedError(UpstreamError):
    error_type = "blocked"
    default_message = (
        "Correos ha rechazado la petición (límite de uso o ahora exige credenciales); "
        "espera un poco. correos-cli no usa ni usará claves de la web."
    )


class ApiChangedError(CorreosError):
    error_type = "api_changed"
    exit_code = EXIT_API_CHANGED
    default_message = "Correos ha devuelto un formato inesperado; la API puede haber cambiado"


class InternalError(CorreosError):
    pass
