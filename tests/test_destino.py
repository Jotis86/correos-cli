import pytest

from correos import destino
from correos.errors import UsageError


@pytest.mark.parametrize(
    ("cp", "zone", "tax"),
    [
        ("28013", "peninsula", "IVA"),
        ("07001", "baleares", "IVA"),
        ("35001", "canarias", "IGIC"),
        ("38001", "canarias", "IGIC"),
        ("51001", "ceuta", "IPSI"),
        ("52001", "melilla", "IPSI"),
    ],
)
def test_territories(cp, zone, tax):
    result = destino.describe(cp)
    assert result["destino"]["zona"] == zone
    assert result["destino"]["impuesto_indirecto"] == tax


def test_customs_from_peninsula():
    assert destino.describe("07001")["aduana_mercancias"] is False
    canarias = destino.describe("35001")
    assert canarias["aduana_mercancias"] is True
    assert canarias["aduana_documentos"] is False
    assert canarias["origen"]["supuesto"] is True
    assert "aviso_origen" in canarias
    assert canarias["mas_informacion"].startswith("https://www.correos.es/")
    assert "Canarias está fuera" in canarias["explicacion"]


def test_customs_with_origin():
    inside = destino.describe("38001", desde := "35001")
    assert desde and inside["aduana_mercancias"] is False
    assert "aviso_origen" not in inside
    both = destino.describe("52001", "35001")
    assert both["aduana_mercancias"] is True
    assert "Canarias y Melilla están fuera" in both["explicacion"]
    from_ceuta = destino.describe("28013", "51001")
    assert from_ceuta["origen"]["provincia"] == "Ceuta"
    assert "arancel_ue" in from_ceuta
    assert "arancel_ue" not in destino.describe("52001", "51001")


def test_invalid():
    with pytest.raises(UsageError):
        destino.describe("999")
    with pytest.raises(UsageError):
        destino.describe("28013", "abc")
