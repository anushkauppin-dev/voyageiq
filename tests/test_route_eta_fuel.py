"""
/route/eta fuel integration tests with the real routing engine
(Trelleborg -> Rostock). Open-Meteo is replaced by the fake from
test_route_weather so results do not depend on the network.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta import dynamic_eta_pipeline
from app.ml.eta import route_weather as rw
from tests.test_route_weather import RESET, FakeOpenMeteo

client = TestClient(app)
BASE = {"origin": {"lon": 13.0506, "lat": 55.2687}, "destination": {"lon": 12.0979, "lat": 54.1490},
        "departure_time": "2026-07-01T08:00:00Z"}
RORO = {"vessel_type": "ro_ro", "power_kw": 20000, "vessel_max_speed_knots": 20.0}


@pytest.fixture
def weather(monkeypatch):
    def install(**plan):
        monkeypatch.setattr(edb, "urlopen", FakeOpenMeteo(**plan))
        monkeypatch.setattr(rw.time, "sleep", lambda s: None)
    install()
    return install


def post(**payload):
    r = client.post("/route/eta", json={**BASE, **payload})
    assert r.status_code == 200, r.text
    return r.json()


def test_fuel_estimate_with_vessel_data(weather):
    d = post(**RORO, gross_tonnage=25000, engine_type="medium_speed", fuel_type="distillate")
    assert d["route_found"] is True and d["prediction_source"] == "ml"
    assert d["fuel_prediction_available"] is True
    assert d["fuel_prediction_source"] == "engineering_estimate"
    assert d["fuel_model_version"] == "fuel-eng-v1.0.0"
    assert d["fuel_scope"] == "main_and_auxiliary_engines"
    assert d["fuel_duration_hours_used"] == d["eta_hours"]
    assert d["fuel_average_speed_knots_used"] == pytest.approx(d["total_distance_km"] / 1.852 / d["eta_hours"], abs=0.01)
    lo, hi = d["fuel_uncertainty"]["assumption_range_tonnes"]
    assert lo <= d["fuel_consumption_tonnes"] <= hi
    assert d["weather_used_in_fuel"] is False and d["weather_used_in_eta"] is False


def test_fuel_does_not_change_eta(weather):
    with_fuel = post(**RORO, gross_tonnage=25000)
    without = post(vessel_type="ro_ro", power_kw=20000, vessel_max_speed_knots=20.0)
    plain = post(vessel_type="ro_ro")
    assert with_fuel["eta_hours"] == without["eta_hours"]
    assert plain["fuel_prediction_available"] is False
    assert plain["fuel_unavailable_reason"] == "missing_vessel_characteristics"
    assert plain["eta_hours"] > 0 and plain["fuel_consumption_tonnes"] is None


def test_old_request_format_still_works(weather):
    d = post(vessel_type="container", speed_knots=18)
    assert d["eta_hours"] == round(d["total_distance_km"] / (18 * 1.852), 2)
    assert d["fuel_prediction_available"] is False


def test_fuel_with_weather_unavailable(weather):
    weather(marine=[RESET], wind=[RESET])
    d = post(**RORO)
    assert d["weather_status"] == "unavailable"
    assert d["fuel_prediction_available"] is True and d["fuel_scope"] == "main_engine_only"


def test_fuel_failure_does_not_break_route_or_eta(weather, monkeypatch):
    import app.ml.fuel.fuel_estimator as fe

    def boom(**kwargs):
        raise RuntimeError("simulated fuel failure")
    monkeypatch.setattr(fe, "estimate_fuel", boom)
    d = post(**RORO)
    assert d["eta_hours"] > 0 and d["route_found"] is True
    assert d["fuel_prediction_available"] is False
    assert d["fuel_unavailable_reason"] == "fuel_estimation_error"


def test_invalid_fuel_inputs_rejected(weather):
    r = client.post("/route/eta", json={**BASE, **RORO, "engine_type": "steam"})
    assert r.status_code == 422
    r = client.post("/route/eta", json={**BASE, **RORO, "gross_tonnage": -5})
    assert r.status_code == 422


def test_route_and_debug_unchanged():
    payload = {"origin": BASE["origin"], "destination": BASE["destination"], "refinement_level": 1}
    for path in ("/route", "/route/debug"):
        r = client.post(path, json=payload)
        assert r.status_code == 200
        assert r.json()["route_found"] is True
        assert not any(k.startswith("fuel_") for k in r.json())


def test_pipeline_signature_backward_compatible():
    import inspect
    params = inspect.signature(dynamic_eta_pipeline.predict_dynamic_route_eta).parameters
    assert params["fuel_inputs"].default is None
