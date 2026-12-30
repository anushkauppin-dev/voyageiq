"""ETA source / speed validation / notes, fuel arithmetic, and route-validation defaults."""
import pytest
from pydantic import ValidationError

from app.api.schemas import RouteETARequest
from app.geo.geometry import geodesic_distance_km
from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta.route_weather import fetch_route_weather
from app.ml.data.environmental_dataset_builder import make_environmental_record
from app.ml.eta.eta_model import predict_eta
from app.ml.fuel.fuel_estimator import estimate_fuel, estimate_fuel_for_voyage
from app.services.alternative_routes import _primary_validation

BALTIC = [(13.157, 55.375), (12.099, 54.187)]          # Trelleborg - Rostock area
FAR = [(72.8, 18.9), (55.05, 25.0)]                    # Mumbai - Dubai: beyond the trained distance


def _request(**kw):
    return RouteETARequest(origin={"lon": 0, "lat": 0}, destination={"lon": 1, "lat": 1},
                           vessel_type="container", **kw)


def test_speed_is_optional():
    assert _request().speed_knots is None


@pytest.mark.parametrize("speed", [0, -3, float("inf"), float("nan"), "fast"])
def test_invalid_speed_is_rejected(speed):
    with pytest.raises(ValidationError):
        _request(speed_knots=speed)


def test_entered_speed_uses_knot_conversion_and_is_not_ml():
    r = predict_eta(BALTIC, 185.2, "container", speed_knots=10)
    assert (r["prediction_source"], r["speed_source"], r["fallback_reason"]) == ("baseline", "user_provided", "user_provided_speed")
    assert r["eta_hours"] == 10.0                      # 185.2 km = 100 nm at 10 kn
    assert r["eta_days"] == round(10 / 24, 2)
    assert not any("default speed" in n for n in r["eta_notes"])


def test_eligible_baltic_route_is_ml():
    r = predict_eta(BALTIC, 140.0, "container")
    assert (r["prediction_source"], r["speed_source"]) == ("ml", "ml_predicted")
    assert r["model_version"] == "eta-v1.0.0" and r["fallback_reason"] is None


@pytest.mark.parametrize("coords", [FAR, [(12.0, 55.0), (12.0, 55.004)]], ids=["above range", "below range"])
def test_outside_distance_range_falls_back(coords):
    km = geodesic_distance_km(*coords)
    r = predict_eta(coords, km, "container")
    assert r["prediction_source"] == "baseline" and r["outside_training_range"]
    assert r["fallback_reason"] == "input_outside_training_range"


@pytest.mark.parametrize("vessel,speed", [("container", 18), ("oil_tanker", 13), ("bulk_cargo", 12)])
def test_default_speed_estimate_says_so(vessel, speed):
    r = predict_eta(FAR, 2000.0, vessel)
    assert r["speed_source"] == "estimated" and r["speed_knots"] == speed
    assert r["eta_hours"] == round(2000.0 / (speed * 1.852), 2)
    assert any("fixed default speed" in n for n in r["eta_notes"])


def test_missing_model_uses_labelled_baseline(tmp_path):
    r = predict_eta(BALTIC, 140.0, "container", model_dir=str(tmp_path))
    assert (r["prediction_source"], r["fallback_reason"]) == ("baseline", "model_unavailable")
    with pytest.raises(ValueError, match="provide speed_knots"):
        predict_eta(BALTIC, 140.0, "ro_ro", model_dir=str(tmp_path))


def test_large_detour_is_flagged_on_an_ml_eta():
    straight = geodesic_distance_km(*BALTIC)
    note = "model estimates the time from the straight line"
    assert any(note in n for n in predict_eta(BALTIC, straight * 2, "container")["eta_notes"])
    assert not any(note in n for n in predict_eta(BALTIC, straight * 1.2, "container")["eta_notes"])


def test_each_route_gets_its_own_eta_at_an_entered_speed():
    a, b = (predict_eta(FAR, km, "container", speed_knots=15) for km in (2000.0, 3000.0))
    assert b["eta_hours"] == pytest.approx(a["eta_hours"] * 1.5, abs=0.02)


# ---- fuel: independent hand calculation of the documented formula ---------------------
def _me_kg(hours, knots, power, vmax, daf, k):
    lf = min((knots / vmax) ** 3 * 1.07 * 1.125 * daf, 0.98)      # hull fouling, weather, draught
    sfoc = 200.0 * (0.455 * lf ** 2 - 0.710 * lf + 1.280)          # 200 = mean of 185/195/205/215
    return k * power * lf * sfoc / 1000.0 * hours


@pytest.mark.parametrize("vessel,daf,k,aux_capacity,aux_kw", [
    ("container", 0.8689, 1.1038642918066885, {"teu_capacity": 5000}, 1420),
    ("oil_tanker", 0.8226, 1.1038814044369083, {}, 750),           # capacity from dwt 50,000 t
    ("bulk_cargo", 0.7982, 1.0975934340002564, {}, 260),           # no bulk data: all-type factor
])
@pytest.mark.parametrize("km,knots", [(185.2, 10.0), (9260.0, 14.0)], ids=["short", "long"])
def test_fuel_matches_hand_calculation(vessel, daf, k, aux_capacity, aux_kw, km, knots):
    hours = km / 1.852 / knots
    chars = {"power_kw": 10000, "vessel_max_speed_knots": 20, "dwt": 50000}
    r = estimate_fuel(km, hours, vessel, chars, **aux_capacity)
    main_t = _me_kg(hours, knots, 10000, 20, daf, k) / 1000
    aux_t = aux_kw * (696.0 / 3.206 + 707.0 / 3.114) / 2 * hours / 1e6
    assert r["fuel_main_engine_tonnes"] == pytest.approx(main_t, rel=0.006)      # 3 significant figures
    assert r["fuel_auxiliary_tonnes"] == pytest.approx(aux_t, rel=0.006)
    assert r["fuel_consumption_tonnes"] == pytest.approx(main_t + aux_t, rel=0.006)
    assert r["fuel_duration_hours_used"] == round(hours, 2)
    assert r["weather_used_in_fuel"] is False


def test_faster_voyage_burns_more_fuel():
    chars = {"power_kw": 10000, "vessel_max_speed_knots": 20}
    slow, fast = (estimate_fuel(1852.0, 1000 / v, "container", chars) for v in (10, 16))
    assert fast["fuel_consumption_tonnes"] > slow["fuel_consumption_tonnes"]
    assert fast["fuel_duration_hours_used"] < slow["fuel_duration_hours_used"]


def test_no_fuel_from_a_default_speed_or_without_engine_data():
    default = predict_eta(FAR, 2000.0, "container")
    chars = {"power_kw": 10000, "vessel_max_speed_knots": 20}
    assert estimate_fuel_for_voyage(2000.0, default, "container", chars)["fuel_unavailable_reason"] == "eta_from_default_speed"
    entered = predict_eta(FAR, 2000.0, "container", speed_knots=14)
    r = estimate_fuel_for_voyage(2000.0, entered, "container", {})
    assert r["fuel_unavailable_reason"] == "missing_vessel_characteristics" and r["fuel_consumption_tonnes"] is None


# ---- route validation is never assumed -------------------------------------------------
@pytest.mark.parametrize("debug,expected", [
    ({"validation_report": {"is_valid": True}}, "passed"),
    ({"validation_report": {"is_valid": False}}, "flagged"),
    ({"validation_report": {}}, "unverified"),
    ({}, "unverified"),
    ({"direct_line_of_sight": True}, "passed"),
])
def test_primary_validation_needs_evidence(debug, expected):
    assert _primary_validation(debug) == expected


# ---- ocean current units -----------------------------------------------------------------
def test_current_in_kmh_is_converted_to_ms():
    segment = {"midpoint_lat": 1.0, "midpoint_lon": 2.0}
    marine = {"current_units": {"ocean_current_velocity": "km/h"}, "current": {"ocean_current_velocity": 3.6}}
    assert make_environmental_record(segment, marine, None)["ocean_current_velocity"] == pytest.approx(1.0)
    marine["current_units"]["ocean_current_velocity"] = "m/s"
    assert make_environmental_record(segment, marine, None)["ocean_current_velocity"] == 3.6
    assert make_environmental_record(segment, None, None)["ocean_current_velocity"] is None


def test_cached_observation_keeps_the_provider_time(monkeypatch):
    calls = []

    def fake(url, segments, timeout=60):
        calls.append(url)
        return [{"current": {"time": f"2026-01-01T00:{len(calls):02d}"}} for _ in segments]

    monkeypatch.setattr(edb, "fetch_multiple_locations", fake)
    features = [{"midpoint_lat": 10.0, "midpoint_lon": 20.0}]
    first, _ = fetch_route_weather(features)
    again, _ = fetch_route_weather(features)
    assert len(calls) == 2                                            # one marine, one wind, then cached
    assert (again[0]["marine_time"], again[0]["wind_time"]) == (first[0]["marine_time"], first[0]["wind_time"])
