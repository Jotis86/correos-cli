"""`correos` CLI. JSON en stdout; errores como {"error": {...}} en stderr.

Códigos de salida: 0 éxito, 1 interno, 2 uso, 4 no encontrado, 5 Correos no disponible,
7 API cambiada.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from . import (
    config,
    notify,
    package_version,
    places,
    postal,
    shipments,
    tracking,
    views,
)
from . import destino as destino_mod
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
        str, typer.Option("--format", help="json (defecto), table o geojson.")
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
    if output_format not in views.FORMATS:
        fail(UsageError("--format debe ser json, table o geojson"))
    ctx.obj = State(timeout=timeout, output_format=output_format, fields=fields)


# --- Envíos ----------------------------------------------------------------------------------


def _check_language(idioma: str) -> None:
    if idioma.upper() not in ("ES", "EN"):
        fail(UsageError("--idioma debe ser ES o EN"))


def _check_threshold(umbral: int | None) -> None:
    try:
        tracking.check_threshold(umbral)
    except UsageError as error:
        fail(error)


UmbralOpt = Annotated[
    int | None,
    typer.Option(
        "--umbral-horas",
        help="Horas laborables sin eventos para marcar `parado` (por defecto 48, y 120 si "
        "viene del extranjero).",
        show_default=False,
    ),
]


@app.command()
def seguir(
    ctx: typer.Context,
    codigos: Annotated[
        list[str] | None, typer.Argument(help="Uno o varios códigos de envío.")
    ] = None,
    file: Annotated[
        Path | None,
        typer.Option(
            "--file", "-f", help="Fichero con un código por línea ('-' para stdin). Máximo 50."
        ),
    ] = None,
    idioma: Annotated[str, typer.Option("--idioma", help="ES o EN.")] = "ES",
    umbral_horas: UmbralOpt = None,
) -> None:
    """Estado y eventos de uno o varios envíos."""
    state: State = ctx.obj
    _check_language(idioma)
    _check_threshold(umbral_horas)
    try:
        from_file = (
            tracking.read_codes(None, sys.stdin.read())
            if file is not None and str(file) == "-"
            else tracking.read_codes(file)
        )
    except UsageError as error:
        fail(error)
    codigos = list(dict.fromkeys([*(codigos or []), *from_file]))
    if not codigos:
        fail(UsageError("indica al menos un código, o --file"))
    if len(codigos) == 1 and file is None:
        emit(state, lambda: tracking.fetch(state.client, codigos[0], idioma, umbral_horas))
        return
    payload = emit(
        state, lambda: tracking.fetch_many(state.client, codigos, idioma, umbral_horas)
    )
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
    codigo: Annotated[
        str | None, typer.Argument(help="Código de envío (o --todos).", show_default=False)
    ] = None,
    todos: Annotated[
        bool, typer.Option("--todos", help="Vigila todos los envíos de `mis-envios`.")
    ] = False,
    intervalo: Annotated[
        str, typer.Option("--intervalo", help="Cada cuánto consultar: 900, 15m, 1h. Mínimo 5m.")
    ] = "15m",
    webhook: Annotated[
        str | None,
        typer.Option("--webhook", help="URL a la que hacer POST (JSON) con cada cambio."),
    ] = None,
    ntfy: Annotated[
        str | None, typer.Option("--ntfy", help="Tema de ntfy.sh, o URL completa de tu servidor.")
    ] = None,
    telegram: Annotated[
        bool,
        typer.Option(
            "--telegram",
            help=f"Aviso por Telegram (usa {notify.TELEGRAM_TOKEN_ENV} y {notify.TELEGRAM_CHAT_ENV}).",
        ),
    ] = False,
    notificar: Annotated[
        bool, typer.Option("--notificar", help="Notificación de escritorio (macOS o notify-send).")
    ] = False,
    once: Annotated[
        bool, typer.Option("--once", help="Una sola comprobación (para cron). Sale siempre.")
    ] = False,
    tras_entrega: Annotated[
        bool, typer.Option("--seguir-tras-entrega", help="Sigue consultando los ya entregados.")
    ] = False,
    solo_fases: Annotated[
        str | None,
        typer.Option(
            "--solo-fases",
            help="Avisa solo en esas fases: '3,4' = en entrega y entregado. Parado se avisa siempre.",
        ),
    ] = None,
    silencio: Annotated[
        str | None,
        typer.Option(
            "--silencio",
            help="Sin avisos en ese tramo, p. ej. '23:00-08:00'; se envían al acabar.",
        ),
    ] = None,
    idioma: Annotated[str, typer.Option("--idioma", help="ES o EN.")] = "ES",
    umbral_horas: UmbralOpt = None,
) -> None:
    """Vigila envíos y escribe una línea JSON (y avisa) cada vez que cambian.

    Con un código, para cuando se entrega. Con --todos no para: relee tu lista en cada vuelta.
    """
    state: State = ctx.obj
    _check_language(idioma)
    _check_threshold(umbral_horas)
    if bool(codigo) == todos:
        fail(UsageError("indica un código o --todos (uno de los dos)"))
    directory = config.default_state_dir()
    store = watch_mod.StateStore(directory)
    my_list = shipments.ShipmentList(directory)

    def targets() -> list[watch_mod.Target]:
        if todos:
            return [(i["codigo"], i.get("nombre")) for i in my_list.load()]
        code = tracking.clean(codigo or "")
        return [(code, my_list.names().get(code))]

    def report(error: CorreosError) -> None:
        typer.echo(views.render_line(error.to_payload()), err=True)

    try:
        notifiers = notify.configure(
            webhook=webhook, ntfy=ntfy, telegram=telegram, desktop=notificar
        )
        seconds = None if once else watch_mod.parse_interval(intervalo)
        policy = watch_mod.Policy(
            phases=watch_mod.parse_phases(solo_fases) if solo_fases is not None else None,
            quiet=watch_mod.parse_quiet(silencio) if silencio is not None else None,
        )
        if todos and not targets():
            raise UsageError("tu lista está vacía; añade envíos con: correos mis-envios add CÓDIGO")
        watch_mod.run(
            state.client,
            targets,
            store,
            interval=seconds or 0,
            notifiers=notifiers,
            language=idioma,
            stuck_hours=umbral_horas,
            policy=policy,
            stop_when_all_delivered=not todos and not tras_entrega,
            skip_delivered=not tras_entrega,
            tolerate_not_found=todos,
            max_rounds=1 if once else None,
            # En --once se escriben todas las comprobaciones, cambien o no.
            emit=lambda e: typer.echo(views.render_line(e)),
            on_error=report,
        )
    except CorreosError as error:
        fail(error)
    except KeyboardInterrupt:
        raise typer.Exit(130) from None


# --- Mis envíos -------------------------------------------------------------------------------

mis_envios_app = typer.Typer(
    help="Tu lista local de envíos, con nombre. Sin subcomando: estado de todos.",
    invoke_without_command=True,
    no_args_is_help=False,
)
app.add_typer(mis_envios_app, name="mis-envios")


def _my_list() -> shipments.ShipmentList:
    return shipments.ShipmentList(config.default_state_dir())


@mis_envios_app.callback()
def mis_envios(
    ctx: typer.Context,
    local: Annotated[
        bool, typer.Option("--local", help="Solo la lista guardada, sin consultar a Correos.")
    ] = False,
    idioma: Annotated[str, typer.Option("--idioma", help="ES o EN.")] = "ES",
    umbral_horas: UmbralOpt = None,
) -> None:
    if ctx.invoked_subcommand is not None:
        return
    state: State = ctx.obj
    _check_language(idioma)
    _check_threshold(umbral_horas)
    store = _my_list()
    if local:
        items = store.load()
        emit(state, lambda: {"mis_envios": items, "count": len(items)})
        return
    emit(state, lambda: shipments.status(state.client, store, idioma, umbral_horas))


@mis_envios_app.command("add")
def mis_envios_add(
    ctx: typer.Context,
    codigo: Annotated[str, typer.Argument(help="Código de envío.")],
    nombre: Annotated[
        str | None, typer.Option("--nombre", "-n", help="Nombre para reconocerlo.")
    ] = None,
) -> None:
    """Añade un envío (o le cambia el nombre si ya estaba)."""
    emit(ctx.obj, lambda: _my_list().add(codigo, nombre))


@mis_envios_app.command("rm")
def mis_envios_rm(
    ctx: typer.Context,
    codigo: Annotated[str, typer.Argument(help="Código o nombre del envío.")],
) -> None:
    """Quita un envío de la lista."""
    emit(ctx.obj, lambda: _my_list().remove(codigo))


@mis_envios_app.command("limpiar")
def mis_envios_limpiar(
    ctx: typer.Context,
    no_encontrados: Annotated[
        bool,
        typer.Option("--no-encontrados", help="Quita también los que Correos ya no conoce."),
    ] = False,
) -> None:
    """Quita de la lista los envíos entregados."""
    state: State = ctx.obj
    emit(state, lambda: shipments.clean_up(state.client, _my_list(), not_found=no_encontrados))


# --- Códigos postales -------------------------------------------------------------------------


@app.command()
def cp(
    ctx: typer.Context,
    consulta: Annotated[
        str | None,
        typer.Argument(help="Una dirección, o un CP para ver su ficha.", show_default=False),
    ] = None,
    lat: Annotated[float | None, typer.Option("--lat", help="Latitud: CP de ese punto.")] = None,
    lon: Annotated[float | None, typer.Option("--lon", help="Longitud.")] = None,
    limit: Annotated[int, typer.Option("--limit", help="Máximo de sugerencias.")] = 5,
    detalle: Annotated[
        bool, typer.Option("--detalle", help="Añade municipio y núcleos de población.")
    ] = False,
) -> None:
    """Código postal de una dirección o de unas coordenadas, o ficha de un código postal."""
    state: State = ctx.obj
    if (lat is None) != (lon is None):
        fail(UsageError("--lat y --lon van juntos"))
    if lat is not None and lon is not None:
        if consulta:
            fail(UsageError("usa una consulta o --lat/--lon, no los dos"))
        emit(state, lambda: postal.reverse(state.client, lat, lon))
        return
    if not consulta:
        fail(UsageError("indica una dirección, un CP o --lat/--lon"))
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


@app.command()
def comprobar(
    ctx: typer.Context,
    direccion: Annotated[
        str, typer.Argument(help="Dirección completa con CP: 'Calle Mayor 5, 26001 Logroño'.")
    ],
) -> None:
    """Comprueba si el código postal de una dirección es el correcto antes de enviar."""
    state: State = ctx.obj
    # "correcto": false es una respuesta válida: sale con 0.
    emit(state, lambda: postal.check_address(state.client, direccion))


@app.command()
def destino(
    ctx: typer.Context,
    codigo_postal: Annotated[str, typer.Argument(help="CP de destino.")],
    desde: Annotated[
        str | None, typer.Option("--desde", help="CP de origen (por defecto, Península).")
    ] = None,
) -> None:
    """Qué implica enviar a ese CP: territorio, impuesto y si hay aduana. Sin red."""
    emit(ctx.obj, lambda: destino_mod.describe(codigo_postal, desde))


# --- Puntos de atención -----------------------------------------------------------------------

Lugar = Annotated[str | None, typer.Argument(help="Código postal o dirección.", show_default=False)]
CpOpt = Annotated[str | None, typer.Option("--cp", help="Código postal.")]
LatOpt = Annotated[float | None, typer.Option("--lat", help="Latitud.")]
LonOpt = Annotated[float | None, typer.Option("--lon", help="Longitud.")]
LimitOpt = Annotated[int, typer.Option("--limit", help="Máximo de resultados.")]
RadioOpt = Annotated[int | None, typer.Option("--radio", help="Distancia máxima en metros.")]
OpenOpt = Annotated[bool, typer.Option("--abierta-ahora", help="Solo abiertas ahora.")]
SatOpt = Annotated[bool, typer.Option("--sabado", help="Solo las que abren el sábado.")]
AtOpt = Annotated[
    str | None,
    typer.Option("--abierta-a", help="Abiertas en ese momento: 'sábado 11:00', 'mañana 9:30'."),
]
CloseOpt = Annotated[
    str | None,
    typer.Option("--cierra-despues", help="Que sigan abiertas después de esa hora: '20:00'."),
]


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
    abierta_a: AtOpt = None,
    cierra_despues: CloseOpt = None,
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
        abierta_a=abierta_a,
        cierra_despues=cierra_despues,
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
    abierta_a: AtOpt = None,
    cierra_despues: CloseOpt = None,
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
        abierta_a=abierta_a,
        cierra_despues=cierra_despues,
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
    abierta_a: AtOpt = None,
    cierra_despues: CloseOpt = None,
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
        abierta_a=abierta_a,
        cierra_despues=cierra_despues,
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
def cerca(
    ctx: typer.Context,
    lugar: Lugar = None,
    cp_value: CpOpt = None,
    lat: LatOpt = None,
    lon: LonOpt = None,
    abierta_ahora: OpenOpt = False,
) -> None:
    """Lo más cercano de cada tipo: oficina, Citypaq, punto y buzón (una sola consulta)."""
    state: State = ctx.obj
    where = _where(lugar, cp_value)
    emit(
        state,
        lambda: places.nearby(state.client, lugar=where, lat=lat, lon=lon, open_now=abierta_ahora),
    )


COMPLETION_SHELLS = ("bash", "zsh", "fish")


@app.command()
def completion(
    shell: Annotated[str, typer.Argument(help="bash, zsh o fish.")],
) -> None:
    """Script de autocompletado. Ej.: correos completion zsh > ~/.zfunc/_correos"""
    if shell not in COMPLETION_SHELLS:
        fail(UsageError("el shell debe ser bash, zsh o fish"))
    from typer._completion_shared import get_completion_script

    typer.echo(
        get_completion_script(prog_name="correos", complete_var="_CORREOS_COMPLETE", shell=shell)
    )


@app.command()
def mcp() -> None:
    """Servidor MCP por stdio para agentes (requiere el extra [mcp])."""
    from . import mcp as mcp_mod

    mcp_mod.main()


def main() -> None:
    app()
