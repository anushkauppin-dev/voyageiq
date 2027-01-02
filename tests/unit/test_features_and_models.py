"""Segmentation, feature preparation, ETA inference and fuel input handling."""
import json
import math
import threading

import pytest

from app.geo.geometry import geodesic_distance_km, route_total_distance_km
from app.ml.eta import eta_model
from app.ml.eta.eta_model import predict_eta
from app.ml.features.environmental_feature_engineer import engineer_features
from app.ml.features.feature_extractor import extract_route_features
from app.ml.features.observations import safe_float, valid_observation
from app.ml.features.route_relative_features import engineer_route_relative_features
from app.ml.features.route_segmenter import segment_route
from app.ml.fuel import fuel_estimator as fe

ROUTE = [(13.0506, 55.2687), (12.0979, 54.1490)]
CHARS = {"power_kw": 10000, "vessel_max_speed_knots": 20}


# ------------------------------------------------------------ segmentation

@pytest.mark.parametrize("route", [
    ROUTE, [(0, 0), (0.1, 0.1)], [(0, 0), (60, 20), (100, 0)], [(0, 0), (0, 0), (1, 1), (1, 1)],
    [(179.5, 10), (-179.5, 10)], [(0, 89), (180, 89)],
], ids=["baltic", "short", "long", "duplicates", "antimeridian", "pole"])
def test_segments_are_ordered_contiguous_and_complete(route):
    segments = segment_route(route, max_segment_km=50)
    assert [s["segment_id"] for s in segments] == list(range(1, len(segments) + 1))
    assert segments[0]["start"] == route[0] and segments[-1]["end"] == route[-1]
    assert all(a["end"] == b["start"] for a, b in zip(segments, segments[1:]))
    assert all(0 < s["distance_km"] <= 50.001 for s in segments)
    assert all(s["distance_km"] == round(geodesic_distance_km(s["start"], s["end"]), 3) for s in segments)
    assert sum(s["distance_km"] for s in segments) == pytest.approx(route_total_distance_km(route), abs=0.1)


@pytest.mark.parametrize("bad", [[], [(0, 0)], [(0, 0), (math.nan, 1)], [(0, 0), (1, math.inf)]])
def test_invalid_routes_are_rejected(bad):
    with pytest.raises(ValueError):
        segment_route(bad)


def test_midpoint_across_the_antimeridian():
    def midpoint(a, b):
        return extract_route_features([{"segment_id": 1, "start": a, "end": b, "distance_km": 1}])[0]["midpoint_lon"]
    assert midpoint((179.8, 0), (-179.8, 0)) == 180
    assert midpoint((179.9, 0), (-179.7, 0)) == pytest.approx(-179.9)
    assert midpoint((-179.7, 0), (179.9, 0)) == pytest.approx(-179.9)
    assert midpoint((179.6, 0), (-179.8, 0)) == pytest.approx(179.9)
    assert midpoint((10, 0), (20, 0)) == 15


# ------------------------------------------------------------ observations

@pytest.mark.parametrize("value", [None, "", "none", "null", " ", "n/a", "nan", "inf", float("nan"), [], {}, True, 10 ** 400])
def test_unusable_numbers_are_missing(value):
    assert safe_float(value) is None


def test_usable_numbers_and_ranges():
    assert safe_float("1.5") == 1.5 and safe_float(0) == 0.0
    assert valid_observation("wave_height", 0) == 0.0             # a real zero stays zero
    assert valid_observation("wave_height", -0.1) is None
    assert valid_observation("sea_surface_temperature", -1.5) == -1.5
    assert valid_observation("wind_direction_10m", 361) is None


def record(**kw):
    return {"start_lon": 0, "start_lat": 0, "end_lon": 0, "end_lat": 1, "wind_speed_10m": 10, "wind_direction_10m": 180,
            "ocean_current_velocity": 1, "ocean_current_direction": 180, "wave_height": 2, "wave_period": 5,
            "sea_surface_temperature": 8, **kw}


def test_wind_is_from_and_current_is_towards():
    r = engineer_route_relative_features(record())                # heading north
    assert r["wind_along_route_ms"] == 10 and r["current_along_route_ms"] == -1


def test_invalid_observations_become_missing_features():
    r = engineer_route_relative_features(record(wind_speed_10m="nan", ocean_current_direction="bad"))
    assert r["wind_along_route_ms"] is None and r["current_along_route_ms"] is None
    e = engineer_features(record(wave_height="nan"))
    assert e["wave_height_missing"] == 1 and e["wave_period_missing"] == 0


# ------------------------------------------------------------ ETA model

class CountingModel:
    def __init__(self):
        self.calls = 0

    def predict(self, frame):
        self.calls += 1
        return [10.0]


@pytest.fixture
def counting(monkeypatch):
    art = eta_model.load_artifacts()
    meta = json.loads(json.dumps(art["metadata"]))
    for info in meta["models"].values():
        info["enabled"] = True
    model = CountingModel()
    monkeypatch.setattr(eta_model, "load_artifacts",
                        lambda *_: {"metadata": meta, "models": {"basic": model, "full": model}})
    return model


def test_route_options_with_the_same_ends_share_one_prediction(counting):
    results = [predict_eta(ROUTE, km, "passenger") for km in (134.3, 150.0, 170.0)]
    assert counting.calls == 1
    assert len({r["eta_hours"] for r in results}) == 1            # same straight line, same model output
    assert len({r["speed_knots"] for r in results}) == 3          # but each route keeps its own figures


def test_different_inputs_are_predicted_separately(counting):
    predict_eta(ROUTE, 134.3, "passenger")
    predict_eta(ROUTE, 134.3, "container")
    predict_eta(ROUTE[::-1][:1] + [(12.5, 54.5)], 134.3, "container")
    assert counting.calls == 3


def test_models_are_read_once_by_concurrent_requests(monkeypatch):
    eta_model._read_artifacts.cache_clear()
    reads, real = [], eta_model.joblib.load
    monkeypatch.setattr(eta_model.joblib, "load", lambda p: reads.append(p) or real(p))
    threads = [threading.Thread(target=eta_model.load_artifacts) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(reads) == 2                                        # basic and full, once each


def test_warm_up_reports_unusable_models(monkeypatch):
    assert eta_model.warm_up() is True

    def unavailable(*_):
        raise eta_model.ModelUnavailable("gone")
    monkeypatch.setattr(eta_model, "load_artifacts", unavailable)
    assert eta_model.warm_up() is False


@pytest.mark.parametrize("kw", [{"route_distance_km": math.nan}, {"route_distance_km": math.inf},
                                {"speed_knots": math.nan}, {"speed_knots": math.inf}])
def test_non_finite_eta_inputs_are_rejected(kw):
    with pytest.raises(ValueError):
        predict_eta(**{"route_coordinates": ROUTE, "route_distance_km": 134.3, "vessel_type": "container", **kw})


# ------------------------------------------------------------ fuel

def fuel(**kw):
    return fe.estimate_fuel(**{"route_distance_km": 1852.0, "eta_hours": 70, "vessel_type": "container",
                               "vessel_characteristics": CHARS, **kw})


@pytest.mark.parametrize("kw", [{"route_distance_km": "far"}, {"eta_hours": None}, {"eta_hours": math.nan},
                                {"route_distance_km": -1}])
def test_invalid_route_or_eta_gives_no_estimate(kw):
    r = fuel(**kw)
    assert r["fuel_unavailable_reason"] == "invalid_route_or_eta" and r["fuel_consumption_tonnes"] is None


@pytest.mark.parametrize("teu", ["many", math.nan, math.inf, -1, 0])
def test_invalid_capacity_leaves_out_auxiliary_fuel(teu):
    r = fuel(teu_capacity=teu)
    assert r["fuel_prediction_available"] and r["fuel_scope"] == "main_engine_only"


@pytest.mark.parametrize("error", [1.0, 1.5])
def test_eta_error_of_100_percent_gives_no_error_range(error):
    r = fuel(eta_relative_error=error)
    assert r["fuel_prediction_available"]
    assert r["fuel_uncertainty"]["range_including_eta_error_tonnes"] is None
    assert any("100%" in w for w in r["fuel_warnings"])


@pytest.mark.parametrize("vessel", ["container", "bulk_cargo", "oil_tanker", "general_cargo", "passenger", "ro_ro"])
def test_every_vessel_type_gives_a_consistent_estimate(vessel):
    r = fuel(vessel_type=vessel)
    low, high = r["fuel_uncertainty"]["assumption_range_tonnes"]
    assert 0 < low <= r["fuel_consumption_tonnes"] <= high


@pytest.mark.parametrize("change", [lambda c: c.pop("profile_factor"), lambda c: c.pop("method_version"),
                                    lambda c: c["calibration_ranges"].pop("power_kw"),
                                    lambda c: c["profile_factor"]["_all"].update(median=0)])
def test_incomplete_calibration_file_is_reported(tmp_path, change):
    config = json.loads(fe.CONFIG_PATH.read_text())
    change(config)
    path = tmp_path / "c.json"
    path.write_text(json.dumps(config))
    assert fuel(config_path=str(path))["fuel_unavailable_reason"] == "fuel_config_unavailable"
