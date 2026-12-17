import pytest

from correos import shipments
from correos.errors import NotFoundError, UsageError

from .support import CODE, make_client

OTHER = "RR123456785ES"


def test_add_update_remove(tmp_path):
    store = shipments.ShipmentList(tmp_path)
    assert store.load() == []
    added = store.add(CODE.lower(), "zapatillas")
    assert added["accion"] == "anadido" and added["codigo"] == CODE
    assert store.add(CODE)["accion"] == "ya_estaba"
    assert store.add(CODE, "zapas")["accion"] == "actualizado"
    assert store.names() == {CODE: "zapas"}
    store.add(OTHER)
    assert store.remove("ZAPAS")["codigo"] == CODE
    assert [i["codigo"] for i in store.load()] == [OTHER]
    with pytest.raises(NotFoundError):
        store.remove("nada")
    with pytest.raises(UsageError):
        store.add("XX")


def test_load_tolerates_garbage(tmp_path):
    store = shipments.ShipmentList(tmp_path)
    store.path.write_text("no es json")
    assert store.load() == []
    store.path.write_text('{"envios": "x"}')
    assert store.load() == []


def test_status_and_clean_up(tmp_path):
    store = shipments.ShipmentList(tmp_path)
    store.add(CODE, "zapatillas")
    store.add(OTHER, "regalo")
    result = shipments.status(make_client(), store)
    assert result["count"] == 2
    assert result["entregados"] == 1
    assert result["no_encontrados"] == 1
    row = result["mis_envios"][0]
    assert row["nombre"] == "zapatillas" and row["estado"] == "ENTREGADO"

    cleaned = shipments.clean_up(make_client(), store)
    assert [r["codigo"] for r in cleaned["quitados"]] == [CODE]
    assert cleaned["quedan"] == 1
    cleaned = shipments.clean_up(make_client(), store, not_found=True)
    assert cleaned["quedan"] == 0
