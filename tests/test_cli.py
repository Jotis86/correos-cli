import json
import runpy
import sys

import httpx
import pytest
from typer.testing import CliRunner

from correos import cli
from correos.http import Client

from .support import CODE, correos_handler

runner = CliRunner()


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    def factory(**kwargs):
        return Client(transport=httpx.MockTransport(correos_handler()), pacing=0, retries=0)

    monkeypatch.setattr(cli, "Client", factory)
    monkeypatch.setenv("CORREOS_STATE_DIR", str(tmp_path / "state"))


def run(*args):
    return runner.invoke(cli.app, list(args))


def test_version_and_help():
    assert run("--version").exit_code == 0
    assert "seguir" in run("--help").output


def test_python_m_correos(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["correos", "--version"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("correos", run_name="__main__")
    assert exit_info.value.code == 0


def test_seguir_single_and_table():
    result = run("seguir", CODE)
    assert result.exit_code == 0
    assert json.loads(result.stdout)["entregado"] is True
    table = run("--format", "table", "seguir", CODE)
    assert "ENTREGADO" in table.stdout and "Admitido." in table.stdout


def test_seguir_errors():
    missing = run("seguir", "PQ0000000000000000000000X")
    assert missing.exit_code == 4
    assert json.loads(missing.stderr)["error"]["type"] == "not_found"
    assert run("seguir", CODE, "--idioma", "fr").exit_code == 2
    assert run("seguir", "PQ0000000000000000000000X", "PQ0000000000000000000000Y").exit_code == 4


def test_seguir_many():
    result = run("--format", "table", "seguir", CODE, "PQ0000000000000000000000X")
    assert result.exit_code == 0
    assert "ENTREGADO" in result.stdout


def test_validar():
    assert run("validar", "RR123456785ES").exit_code == 0
    bad = run("validar", "RR123456785ES", "XX")
    assert bad.exit_code == 2
    assert len(json.loads(bad.stdout)["resultados"]) == 2


def test_cp_and_detail():
    result = run("cp", "Urzaiz 10 Vigo", "--detalle")
    assert result.exit_code == 0
    assert json.loads(result.stdout)["codigo_postal"] == "36201"
    card = run("--format", "table", "cp", "36201")
    assert "VIGO" in card.stdout
    plain = run("--format", "table", "--fields", "codigo_postal,municipio", "cp", "Urzaiz 10 Vigo")
    assert "Vigo" in plain.stdout


def test_zona():
    result = run("zona", "36201", "--punto", "42.2357,-8.7198")
    assert result.exit_code == 0
    assert json.loads(result.stdout)["properties"]["dentro"] is True
    outside = run("zona", "36201", "--punto", "42.2254,-8.7537")
    assert outside.exit_code == 0
    assert run("zona", "36201", "--punto", "nope").exit_code == 2
    assert run("zona", "36201", "--punto", "1,2", "--direccion", "x").exit_code == 2
    assert "codigo_postal" in run("--format", "table", "zona", "36201").stdout


@pytest.mark.parametrize(
    "args",
    [
        ("oficinas", "36201", "--abierta-ahora"),
        ("oficinas", "--cp", "36201", "--cita-previa", "--sabado"),
        ("puntos", "36201", "--sabado", "--radio", "2000"),
        ("citypaq", "36201", "--incluir-privados"),
        ("buzones", "--lat", "42.2358", "--lon", "-8.7197"),
    ],
)
def test_places_commands(args):
    result = run(*args)
    assert result.exit_code == 0, result.output
    assert "resultados" in json.loads(result.stdout)
    assert run("--format", "table", *args).exit_code == 0


def test_places_usage_errors():
    assert run("oficinas").exit_code == 2
    assert run("oficinas", "36201", "--cp", "36201").exit_code == 2
    assert run("oficinas", "--cp", "999").exit_code == 2
    assert run("buzones", "zzqxqzzqx").exit_code == 4


def test_format_rejected():
    assert run("--format", "xml", "validar", CODE).exit_code == 2


def test_watch_once_and_loop():
    first = run("watch", CODE, "--once")
    assert first.exit_code == 0
    assert json.loads(first.stdout)["cambio"] is True
    assert json.loads(run("watch", CODE, "--once").stdout)["cambio"] is False
    loop = run("watch", CODE, "--intervalo", "5m")
    assert loop.exit_code == 0
    assert json.loads(loop.stdout)["entregado"] is True
    assert run("watch", CODE, "--intervalo", "1m").exit_code == 2
    assert run("watch", CODE, "--webhook", "nope").exit_code == 2


def test_internal_error_is_json(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secreto")

    monkeypatch.setattr(cli.tracking, "fetch", boom)
    result = run("seguir", CODE)
    assert result.exit_code == 1
    assert "secreto" not in result.stderr
    assert json.loads(result.stderr)["error"]["type"] == "internal"


# --- v0.2 -------------------------------------------------------------------------------------


def test_seguir_file_and_stdin(tmp_path):
    path = tmp_path / "c.txt"
    path.write_text(f"{CODE},zapas\n")
    result = run("seguir", "--file", str(path))
    assert result.exit_code == 0
    assert json.loads(result.stdout)["count"] == 1
    piped = runner.invoke(
        cli.app, ["seguir", "-f", "-"], input=f"{CODE}\nPQ0000000000000000000000X\n"
    )
    assert json.loads(piped.stdout)["count"] == 2
    assert run("seguir").exit_code == 2
    assert run("seguir", "--file", str(tmp_path / "nada")).exit_code == 2


def test_mis_envios_flow():
    assert (
        json.loads(run("mis-envios", "add", CODE, "-n", "zapatillas").stdout)["accion"] == "anadido"
    )
    run("mis-envios", "add", "RR123456785ES")
    local = json.loads(run("mis-envios", "--local").stdout)
    assert local["count"] == 2
    table = run("--format", "table", "mis-envios")
    assert "zapatillas" in table.stdout and "NO ENCONTRADO" in table.stdout
    assert run("mis-envios", "add", "XX").exit_code == 2
    assert run("mis-envios", "rm", "nada").exit_code == 4
    watched = run("watch", "--todos", "--once")
    assert watched.exit_code == 0
    assert json.loads(watched.stdout.splitlines()[0])["nombre"] == "zapatillas"
    assert "not_found" in watched.stderr
    cleaned = json.loads(run("mis-envios", "limpiar").stdout)
    assert cleaned["count"] == 1
    assert run("mis-envios", "rm", "RR123456785ES").exit_code == 0
    assert run("watch", "--todos").exit_code == 2  # lista vacía
    assert run("mis-envios", "--idioma", "fr").exit_code == 2


def test_watch_argument_rules():
    assert run("watch").exit_code == 2
    assert run("watch", CODE, "--todos").exit_code == 2
    assert run("watch", CODE, "--once", "--ntfy", "tema raro!").exit_code == 2
    assert run("watch", CODE, "--once", "--telegram").exit_code == 2
    assert run("watch", "PQ0000000000000000000000X", "--once").exit_code == 4


def test_cp_reverse_and_errors():
    result = run("cp", "--lat", "42.235754", "--lon", "-8.71979")
    assert json.loads(result.stdout)["verificado"] is True
    assert run("cp").exit_code == 2
    assert run("cp", "--lat", "1").exit_code == 2
    assert run("cp", "x", "--lat", "1", "--lon", "2").exit_code == 2


def test_cerca_and_time_filters():
    table = run("--format", "table", "cerca", "36201")
    assert table.exit_code == 0 and "lo más cercano" in table.stdout
    assert run("cerca", "36201", "--abierta-ahora").exit_code == 0
    filtered = run("--format", "table", "oficinas", "36201", "--abierta-a", "sábado 10:00")
    assert filtered.exit_code == 0 and "abiertas el" in filtered.stdout
    assert run("puntos", "36201", "--cierra-despues", "19:00").exit_code == 0
    assert run("oficinas", "36201", "--abierta-a", "luna 9").exit_code == 2


def test_geojson_format():
    result = run("--format", "geojson", "buzones", "36201")
    assert json.loads(result.stdout)["type"] == "FeatureCollection"
    assert run("--format", "geojson", "seguir", CODE).exit_code == 2
    zone = run("--format", "geojson", "zona", "36201")
    assert json.loads(zone.stdout)["type"] == "Feature"


def test_comprobar_and_destino():
    wrong = run("comprobar", "Rua Urzaiz 10, 36205 Vigo")
    assert wrong.exit_code == 0
    assert json.loads(wrong.stdout)["correcto"] is False
    assert run("comprobar", "Rua Urzaiz 7, 36201 Vigo").exit_code == 4
    canarias = run("destino", "35001")
    assert json.loads(canarias.stdout)["aduana_mercancias"] is True
    assert "destino.territorio: Canarias" in run("--format", "table", "destino", "35001").stdout
    assert run("destino", "35001", "--desde", "x").exit_code == 2


# --- v0.4 -------------------------------------------------------------------------------------


def test_umbral_horas():
    result = run("seguir", CODE, "--umbral-horas", "10")
    assert json.loads(result.stdout)["umbral_parado_horas"] == 10
    assert run("seguir", CODE, "--umbral-horas", "0").exit_code == 2
    assert run("mis-envios", "--umbral-horas", "0").exit_code == 2
    assert run("watch", CODE, "--once", "--umbral-horas", "0").exit_code == 2
    run("mis-envios", "add", CODE)
    listed = json.loads(run("mis-envios", "--umbral-horas", "72").stdout)
    assert listed["mis_envios"][0]["umbral_parado_horas"] == 72


def test_watch_phase_and_quiet_options():
    ok = run("watch", CODE, "--once", "--solo-fases", "3,4", "--silencio", "23:00-08:00")
    assert ok.exit_code == 0
    assert json.loads(ok.stdout)["entregado"] is True
    assert run("watch", CODE, "--once", "--solo-fases", "9").exit_code == 2
    assert run("watch", CODE, "--once", "--silencio", "noche").exit_code == 2


def test_completion():
    result = run("completion", "zsh")
    assert result.exit_code == 0
    assert "compdef" in result.stdout and "_CORREOS_COMPLETE" in result.stdout
    assert run("completion", "tcsh").exit_code == 2
