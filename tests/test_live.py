"""Tests contra la API real. Opt-in: CORREOS_LIVE=1 pytest -m live"""

import os

import pytest

from correos import places, postal
from correos.http import Client

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(os.environ.get("CORREOS_LIVE") != "1", reason="CORREOS_LIVE=1"),
]


@pytest.fixture(scope="module")
def client():
    return Client()


def test_suggestions(client):
    assert postal.lookup(client, "Urzaiz 10 Vigo")["codigo_postal"] == "36201"


def test_offices_fields(client):
    result = places.search(client, "oficinas", lugar="36201", limit=1)
    office = result["resultados"][0]
    for key in ("id", "nombre", "direccion", "horario", "abierta_ahora", "distancia_m"):
        assert office[key] is not None


def test_polygon(client):
    assert postal.zone(client, "36201")["geometry"]["type"] in ("Polygon", "MultiPolygon")


def test_reverse_postal_code(client):
    result = postal.reverse(client, 40.4169, -3.7035)
    assert result["codigo_postal"] == "28013"
    assert result["verificado"] is True


def test_nearby(client):
    result = places.nearby(client, lugar="36201")
    assert {r["categoria"] for r in result["resultados"]} == {
        "oficina",
        "citypaq",
        "punto",
        "buzon",
    }


def test_check_address_skips_wrong_town(client):
    # La primera sugerencia de Correos para "Gran Via 1 Madrid" es de Arganda del Rey.
    result = postal.check_address(client, "Gran Via 1, 28004 Madrid")
    assert result["cp_correos"] == "28013"
    assert result["correcto"] is False
