import pytest

from correos import views
from correos.errors import UsageError


def test_geojson_from_results_and_single_point():
    payload = {
        "lugar": {"texto": "x"},
        "resultados": [{"id": 1, "lat": 42.0, "lon": -8.0}, {"id": 2}],
    }
    collection = views.to_geojson(payload)
    assert collection["type"] == "FeatureCollection"
    assert len(collection["features"]) == 1
    feature = collection["features"][0]
    assert feature["geometry"]["coordinates"] == [-8.0, 42.0]
    assert "lat" not in feature["properties"]
    assert collection["lugar"] == {"texto": "x"}
    single = views.to_geojson({"codigo_postal": "36201", "lat": 1.0, "lon": 2.0})
    assert single["features"][0]["properties"] == {"codigo_postal": "36201"}
    feature_in = {"type": "Feature", "properties": {}, "geometry": None}
    assert views.to_geojson(feature_in) is feature_in


def test_geojson_rejects_without_coordinates():
    with pytest.raises(UsageError):
        views.to_geojson({"codigo": "X", "eventos": []})
    with pytest.raises(UsageError):
        views.to_geojson([1, 2])


def test_table_marks_not_found_and_non_dict():
    text = views.render_table({"mis_envios": [{"codigo": "X", "encontrado": False}]})
    assert "NO ENCONTRADO" in text
    assert views.render_table([1]) == "[\n  1\n]"
    assert "(sin resultados)" in views.render_table({"quitados": []})


def test_flat_key_value_table():
    text = views.render_table(
        {"a": {"b": 1, "c": None}, "ok": True, "lista": [{"x": 1}], "t": "x" * 80}
    )
    assert "a.b: 1" in text and "a.c: -" in text and "ok: sí" in text
    assert "lista" not in text
    assert "x" * 80 in text


def test_events_header_shows_stuck_or_days():
    stuck = views.render_table(
        {"codigo": "X", "eventos": [], "parado": True, "horas_sin_movimiento": 80}
    )
    assert "parado" in stuck
    moving = views.render_table({"codigo": "X", "eventos": [], "dias_en_transito": 2.5})
    assert "2.5 días" in moving
