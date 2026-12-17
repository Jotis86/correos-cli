import json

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
