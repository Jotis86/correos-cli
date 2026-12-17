"""CLI en JSON para Correos: seguimiento, códigos postales y oficinas."""

from importlib.metadata import PackageNotFoundError, version


def package_version() -> str | None:
    try:
        return version("correos-cli")
    except PackageNotFoundError:
        return None
