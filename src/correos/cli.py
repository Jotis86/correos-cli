"""`correos` CLI. JSON en stdout; errores como {"error": {...}} en stderr.

Códigos de salida: 0 éxito, 1 interno, 2 uso, 4 no encontrado, 5 Correos no disponible,
7 API cambiada.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, NoReturn

import typer

from . import config, package_version, places, postal, tracking, views
from . import watch as watch_mod
from .errors import CorreosError, InternalError, NotFoundError, UsageError
from .http import Client

app = typer.Typer(
    name="correos",
    help="Correos sin cuenta: seguimiento de envíos, códigos postales, oficinas, Citypaq y "
    "buzones. Salida JSON.",
    no_args_is_help=True,
    add_completion=True,
    pretty_exceptions_enable=False,
)


@dataclass
class State:
    timeout: float = config.TIMEOUT_SECONDS
    output_format: str = "json"
    fields: str | None = None
    _client: Client | None = field(default=None, repr=False)

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = Client(timeout=self.timeout)
        return self._client


def fail(error: CorreosError) -> NoReturn:
    typer.echo(views.render_line(error.to_payload()), err=True)
    raise typer.Exit(error.exit_code)


def emit(state: State, produce: Callable[[], Any]) -> Any:
    try:
        payload = produce()
        text = views.render(payload, state.output_format, state.fields)
    except (typer.Exit, typer.Abort):
        raise
    except CorreosError as error:
        fail(error)
    except Exception as exc:  # noqa: BLE001 - no filtrar datos de la respuesta
        fail(InternalError(f"error interno inesperado: {type(exc).__name__}"))
    typer.echo(text)
    return payload


def _version(value: bool) -> None:
    if value:
        typer.echo(package_version() or "dev")
        raise typer.Exit()


@app.callback()
def _root(
    ctx: typer.Context,
    output_format: Annotated[
        str, typer.Option("--format", help="json (defecto) o table.")
    ] = "json",
    fields: Annotated[
        str | None, typer.Option("--fields", help="Columnas para --format table, por comas.")
    ] = None,
    timeout: Annotated[
        float, typer.Option("--timeout", help="Timeout HTTP en segundos.")
    ] = config.TIMEOUT_SECONDS,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version, is_eager=True, help="Muestra la versión."),
    ] = False,
) -> None:
    if output_format not in ("json", "table"):
        fail(UsageError("--format debe ser json o table"))
    ctx.obj = State(timeout=timeout, output_format=output_format, fields=fields)


# --- Envíos ----------------------------------------------------------------------------------


@app.command()
def seguir(
    ctx: typer.Context,
    codigos: Annotated[list[str], typer.Argument(help="Uno o varios códigos de envío.")],
    idioma: Annotated[str, typer.Option("--idioma", help="ES o EN.")] = "ES",
) -> None:
    """Estado y eventos de uno o varios envíos."""
    state: State = ctx.obj
    if idioma.upper() not in ("ES", "EN"):
        fail(UsageError("--idioma debe ser ES o EN"))
    if len(codigos) == 1:
        emit(state, lambda: tracking.fetch(state.client, codigos[0], idioma))
        return
    payload = emit(state, lambda: tracking.fetch_many(state.client, codigos, idioma))
    if payload["encontrados"] == 0:
        raise typer.Exit(NotFoundError.exit_code)


@app.command()
def validar(
    ctx: typer.Context,
    codigos: Annotated[list[str], typer.Argument(help="Códigos a comprobar.")],
) -> None:
    """Comprueba el formato de los códigos sin llamar a Correos."""
    state: State = ctx.obj
    results = [tracking.validate(c) for c in codigos]
    payload: Any = results[0] if len(results) == 1 else {"resultados": results}
    emit(state, lambda: payload)
    if not all(r["valido"] for r in results):
        raise typer.Exit(UsageError.exit_code)


@app.command()
def watch(
    ctx: typer.Context,
    codigo: Annotated[str, typer.Argument(help="Código de envío.")],
    intervalo: Annotated[
        str, typer.Option("--intervalo", help="Cada cuánto consultar: 900, 15m, 1h. Mínimo 5m.")
    ] = "15m",
    webhook: Annotated[
        str | None, typer.Option("--webhook", help="URL a la que hacer POST con cada cambio.")
    ] = None,
    once: Annotated[
        bool, typer.Option("--once", help="Una sola comprobación (para cron). Sale siempre.")
    ] = False,
    tras_entrega: Annotated[
        bool, typer.Option("--seguir-tras-entrega", help="No parar cuando se entregue.")
    ] = False,
    idioma: Annotated[str, typer.Option("--idioma", help="ES o EN.")] = "ES",
) -> None:
    """Vigila un envío y escribe una línea JSON cada vez que cambia."""
    state: State = ctx.obj
    store = watch_mod.StateStore(config.default_state_dir())
    try:
        url = watch_mod.check_webhook(webhook)
        if once:
            event = watch_mod.check_once(state.client, codigo, store, webhook=url, language=idioma)
            typer.echo(views.render_line(event))
            return
        seconds = watch_mod.parse_interval(intervalo)
        watch_mod.run(
            state.client,
            codigo,
            store,
            interval=seconds,
            webhook=url,
            language=idioma,
            stop_when_delivered=not tras_entrega,
            emit=lambda e: typer.echo(views.render_line(e)),
            on_error=lambda e: typer.echo(views.render_line(e.to_payload()), err=True),
        )
    except CorreosError as error:
        fail(error)
    except KeyboardInterrupt:
        raise typer.Exit(130) from None


# --- Códigos postales -------------------------------------------------------------------------


@app.command()
def cp(
    ctx: typer.Context,
    consulta: Annotated[str, typer.Argument(help="Una dirección, o un CP para ver su ficha.")],
    limit: Annotated[int, typer.Option("--limit", help="Máximo de sugerencias.")] = 5,
    detalle: Annotated[
        bool, typer.Option("--detalle", help="Añade municipio y núcleos de población.")
    ] = False,
) -> None:
    """Código postal de una dirección, o ficha de un código postal."""
    state: State = ctx.obj
    emit(state, lambda: postal.lookup(state.client, consulta, limit=limit, detail=detalle))


def _parse_point(text: str | None) -> tuple[float, float] | None:
    if text is None:
        return None
    try:
        lat, lon = (float(v) for v in text.split(","))
    except ValueError:
        fail(UsageError("--punto debe ser 'lat,lon', por ejemplo 42.2357,-8.7198"))
    return lat, lon


@app.command()
def zona(
    ctx: typer.Context,
    codigo_postal: Annotated[str, typer.Argument(help="Código postal.")],
    punto: Annotated[
        str | None, typer.Option("--punto", help="'lat,lon': dice si cae dentro del CP.")
    ] = None,
    direccion: Annotated[
        str | None, typer.Option("--direccion", help="Dirección: dice si cae dentro del CP.")
    ] = None,
) -> None:
    """Contorno del código postal en GeoJSON."""
    state: State = ctx.obj
    if punto and direccion:
        fail(UsageError("usa --punto o --direccion, no los dos"))
    point = _parse_point(punto)
    # "dentro": false es una respuesta válida: sale con 0, como cualquier otra.
    emit(state, lambda: postal.zone(state.client, codigo_postal, point=point, address=direccion))


# --- Puntos de atención -----------------------------------------------------------------------

Lugar = Annotated[str | None, typer.Argument(help="Código postal o dirección.", show_default=False)]
CpOpt = Annotated[str | None, typer.Option("--cp", help="Código postal.")]
LatOpt = Annotated[float | None, typer.Option("--lat", help="Latitud.")]
LonOpt = Annotated[float | None, typer.Option("--lon", help="Longitud.")]
LimitOpt = Annotated[int, typer.Option("--limit", help="Máximo de resultados.")]
RadioOpt = Annotated[int | None, typer.Option("--radio", help="Distancia máxima en metros.")]
OpenOpt = Annotated[bool, typer.Option("--abierta-ahora", help="Solo abiertas ahora.")]
SatOpt = Annotated[bool, typer.Option("--sabado", help="Solo las que abren el sábado.")]


def _where(lugar: str | None, cp_value: str | None) -> str | None:
    if lugar and cp_value:
        fail(UsageError("usa el lugar o --cp, no los dos"))
    if cp_value:
        try:
            return postal.require_postal_code(cp_value)
        except UsageError as error:
            fail(error)
    return lugar


def _places(ctx: typer.Context, kind: str, lugar: str | None, **kwargs: Any) -> None:
    state: State = ctx.obj
    lat, lon = kwargs.pop("lat"), kwargs.pop("lon")
    emit(
        state,
        lambda: places.search(state.client, kind, lugar=lugar, lat=lat, lon=lon, **kwargs),
    )


@app.command()
def oficinas(
    ctx: typer.Context,
    lugar: Lugar = None,
    cp_value: CpOpt = None,
    lat: LatOpt = None,
    lon: LonOpt = None,
    abierta_ahora: OpenOpt = False,
    sabado: SatOpt = False,
    cita_previa: Annotated[
        bool, typer.Option("--cita-previa", help="Solo las que dan cita previa.")
    ] = False,
    radio: RadioOpt = None,
    limit: LimitOpt = 10,
) -> None:
    """Oficinas de Correos cercanas, con horario, teléfono y si están abiertas."""
    _places(
        ctx,
        "oficinas",
        _where(lugar, cp_value),
        lat=lat,
        lon=lon,
        open_now=abierta_ahora,
        saturday=sabado,
        appointment=cita_previa,
        radius_m=radio,
        limit=limit,
    )


@app.command()
def puntos(
    ctx: typer.Context,
    lugar: Lugar = None,
    cp_value: CpOpt = None,
    lat: LatOpt = None,
    lon: LonOpt = None,
    abierta_ahora: OpenOpt = False,
    sabado: SatOpt = False,
    radio: RadioOpt = None,
    limit: LimitOpt = 10,
) -> None:
    """Puntos de conveniencia: comercios donde dejar o recoger paquetes."""
    _places(
        ctx,
        "puntos",
        _where(lugar, cp_value),
        lat=lat,
        lon=lon,
        open_now=abierta_ahora,
        saturday=sabado,
        radius_m=radio,
        limit=limit,
    )


@app.command()
def citypaq(
    ctx: typer.Context,
    lugar: Lugar = None,
    cp_value: CpOpt = None,
    lat: LatOpt = None,
    lon: LonOpt = None,
    abierta_ahora: OpenOpt = False,
    sabado: SatOpt = False,
    incluir_privados: Annotated[
        bool,
        typer.Option(
            "--incluir-privados", help="Incluye taquillas en centros de trabajo (no públicas)."
        ),
    ] = False,
    radio: RadioOpt = None,
    limit: LimitOpt = 10,
) -> None:
    """Taquillas Citypaq cercanas."""
    _places(
        ctx,
        "citypaq",
        _where(lugar, cp_value),
        lat=lat,
        lon=lon,
        open_now=abierta_ahora,
        saturday=sabado,
        include_private=incluir_privados,
        radius_m=radio,
        limit=limit,
    )


@app.command()
def buzones(
    ctx: typer.Context,
    lugar: Lugar = None,
    cp_value: CpOpt = None,
    lat: LatOpt = None,
    lon: LonOpt = None,
    radio: RadioOpt = None,
    limit: LimitOpt = 5,
) -> None:
    """Buzones de Correos más cercanos."""
    _places(
        ctx,
        "buzones",
        _where(lugar, cp_value),
        lat=lat,
        lon=lon,
        radius_m=radio,
        limit=limit,
    )


@app.command()
def mcp() -> None:
    """Servidor MCP por stdio para agentes (requiere el extra [mcp])."""
    from . import mcp as mcp_mod

    mcp_mod.main()


def main() -> None:
    app()
