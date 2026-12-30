"""Tests for the ETA dataset, model artifacts, prediction and fallback logic."""

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.ml.eta import eta_features as ef
from app.ml.eta import eta_model
from app.ml.eta.eta_model import MODEL_DIR, load_artifacts, predict_eta

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "app" / "ml" / "data" / "eta_training_dataset_v1.csv"

# Real route endpoints: median Trelleborg -> Rostock positions in the AIS data
# (route coordinates returned by the routing engine for this pair are the same
# two points, because it is a < 400 km direct line).
ROUTE = [(13.0506, 55.2687), (12.0979, 54.1490)]
ROUTE_KM = 134.32
FULL_CHARS = {"dwt": 6000, "power_kw": 20000, "draft_m": 6.0, "breadth_m": 28.0,
              "vessel_max_speed_knots": 20.0}
DEPART = datetime(2018, 6, 15, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def dataset():
    return pd.read_csv(DATASET)


# ---------------------------------------------------------------- dataset

def test_dataset_rule_c_counts(dataset):
    assert len(dataset) == 18902
    assert int(dataset.include_in_training.sum()) == 18605
    excl = dataset[~dataset.include_in_training]
    assert (excl.exclusion_reason != "").all() and excl.exclusion_reason.notna().all()
    inc = dataset[dataset.include_in_training]
    for flag in ["sparse_ais_observations", "severe_overspeed", "klaipeda_harbour_movement"]:
        assert not inc[flag].any()


def test_dataset_no_vessel_leakage_between_folds(dataset):
    inc = dataset[dataset.include_in_training]
    assert set(inc.cv_fold) == {0, 1, 2, 3, 4}
    assert (inc.groupby("mmsi").cv_fold.nunique() == 1).all()
    assert (dataset.loc[~dataset.include_in_training, "cv_fold"] == -1).all()


def test_dataset_targets_consistent(dataset):
    inc = dataset[dataset.include_in_training]
    assert (inc.straight_line_km > 0).all() and (inc.actual_duration_hours > 0).all()
    recon = inc.straight_line_km / 1.852 / inc.effective_speed_knots
    assert np.allclose(recon, inc.actual_duration_hours, rtol=1e-9)
    assert set(inc.vessel_type) == set(ef.AIS_TYPES)


def test_features_exclude_leakage_columns():
    for c in ef.LEAKAGE_COLUMNS:
        assert c not in ef.FULL_FEATURES


def test_characteristic_cleaning():
    assert math.isnan(ef.clean_characteristic("dwt", 0))
    assert math.isnan(ef.clean_characteristic("vessel_max_speed_knots", 1.0))
    assert ef.clean_characteristic("vessel_max_speed_knots", 18) == 18.0
    assert math.isnan(ef.clean_characteristic("power_kw", None))


# ---------------------------------------------------------------- artifacts

def test_artifacts_load_without_retraining():
    art = load_artifacts(str(MODEL_DIR))
    meta = art["metadata"]
    assert meta["weather_used"] is False
    assert set(art["models"]) == {"basic", "full"}
    assert meta["model_version"].startswith("eta-v1")


@pytest.mark.parametrize("api_type", ["container", "oil_tanker", "general_cargo", "passenger", "ro_ro"])
@pytest.mark.parametrize("chars", [None, FULL_CHARS], ids=["basic", "full"])
def test_prediction_for_all_ais_types(api_type, chars):
    r = predict_eta(ROUTE, ROUTE_KM, api_type, vessel_characteristics=chars, departure_time=DEPART)
    meta = load_artifacts(str(MODEL_DIR))["metadata"]
    variant = "full" if chars else "basic"
    if meta["models"][variant]["enabled"]:
        assert r["prediction_source"] == "ml"
        assert r["model_variant"] == variant
        assert 0.5 <= r["predicted_effective_speed_knots"] <= 50
        assert r["eta_distance_basis"] == "straight_line"
        expected = r["eta_distance_km"] / 1.852 / r["predicted_effective_speed_knots"]
        assert abs(r["eta_hours"] - expected) < 0.02
    else:
        assert r["prediction_source"] == "baseline"
        assert r["fallback_reason"] == "model_did_not_beat_baseline"
    assert r["eta_hours"] > 0 and r["weather_used_in_eta"] is False


# ---------------------------------------------------------------- fallbacks

def test_user_speed_uses_baseline():
    r = predict_eta(ROUTE, ROUTE_KM, "container", speed_knots=15)
    assert r["prediction_source"] == "baseline" and r["fallback_reason"] == "user_provided_speed"
    assert r["eta_hours"] == round(ROUTE_KM / (15 * 1.852), 2)


def test_bulk_cargo_not_in_training_uses_baseline():
    r = predict_eta(ROUTE, ROUTE_KM, "bulk_cargo")
    assert r["prediction_source"] == "baseline"
    assert r["fallback_reason"] == "vessel_type_not_in_training_data"
    assert r["speed_knots"] == 12.0


def test_missing_features_use_basic_model_not_defaults():
    r = predict_eta(ROUTE, ROUTE_KM, "container", vessel_characteristics={"dwt": 9000},
                    departure_time=DEPART)
    assert r["model_variant"] in ("basic", None)
    assert any("missing" in n for n in r["eta_notes"]) or r["prediction_source"] == "baseline"


def test_out_of_range_distance_falls_back():
    long_route = [(72.85, 18.95), (55.20, 25.20)]   # Mumbai -> Dubai, far beyond training range
    r = predict_eta(long_route, 2000.0, "container")
    assert r["prediction_source"] == "baseline"
    assert r["outside_training_range"] is True
    assert r["fallback_reason"] == "input_outside_training_range"
    assert r["outside_training_region"] is True


def test_out_of_range_characteristic_falls_back():
    chars = dict(FULL_CHARS, dwt=5_000_000)
    r = predict_eta(ROUTE, ROUTE_KM, "container", vessel_characteristics=chars)
    assert r["prediction_source"] == "baseline" and r["outside_training_range"] is True


def test_invalid_prediction_falls_back(monkeypatch):
    art = load_artifacts(str(MODEL_DIR))

    class Bad:
        def predict(self, X):
            return np.array([float("nan")])

    meta = json.loads(json.dumps(art["metadata"]))
    for variant in ("basic", "full"):
        meta["models"][variant]["enabled"] = True
    patched = {"metadata": meta, "models": {"basic": Bad(), "full": Bad()}}
    monkeypatch.setattr(eta_model, "load_artifacts", lambda *_a, **_k: patched)
    r = predict_eta(ROUTE, ROUTE_KM, "passenger", departure_time=DEPART)
    assert r["prediction_source"] == "baseline"
    assert r["fallback_reason"] == "invalid_model_prediction"
    assert r["eta_distance_basis"] == "straight_line"   # calibrated AIS speed for passenger


def test_missing_artifacts_fall_back(tmp_path):
    r = predict_eta(ROUTE, ROUTE_KM, "container", model_dir=str(tmp_path))
    assert r["prediction_source"] == "baseline" and r["fallback_reason"] == "model_unavailable"
    with pytest.raises(ValueError):
        predict_eta(ROUTE, ROUTE_KM, "passenger", model_dir=str(tmp_path))
