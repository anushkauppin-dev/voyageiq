"""
Model definitions, baselines and metrics shared by train_eta_model.py and
evaluate_eta_model.py. The API does not import this module: the saved models
are plain scikit-learn objects, and the calibrated baseline speeds are stored
as numbers in the model metadata.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import (GradientBoostingRegressor, HistGradientBoostingRegressor,
                              RandomForestRegressor)
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from app.ml.eta import eta_features as ef

SEED = 42
MIN_SPEED_KNOTS = 0.5      # predictions below this are treated as invalid


class CalibratedSpeedBaseline(BaseEstimator, RegressorMixin):
    """Per-vessel-type median effective speed learned from the training rows."""

    def fit(self, X, y):
        s = pd.Series(np.asarray(y, float), index=X.index)
        self.speeds_ = s.groupby(X["vessel_type"].astype(str)).median().to_dict()
        self.global_ = float(s.median())
        return self

    def predict(self, X):
        return X["vessel_type"].astype(str).map(self.speeds_).fillna(self.global_).to_numpy(float)


def _tree_preprocessor(features: list[str]) -> ColumnTransformer:
    numeric = [c for c in features if c != "vessel_type"]
    return ColumnTransformer([
        ("type", OneHotEncoder(categories=[ef.AIS_TYPES], handle_unknown="ignore"), ["vessel_type"]),
        ("num", SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True), numeric),
    ])


def make_model(kind: str, params: dict, features: list[str]):
    params = dict(params)
    if kind == "dummy":
        return DummyRegressor(strategy="median")
    if kind == "calibrated":
        return CalibratedSpeedBaseline()
    if kind == "hgb":
        return HistGradientBoostingRegressor(categorical_features="from_dtype",
                                             random_state=SEED, **params)
    if kind == "lgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(random_state=SEED, verbose=-1, n_jobs=4, **params)
    if kind == "rf":
        return Pipeline([("prep", _tree_preprocessor(features)),
                         ("model", RandomForestRegressor(random_state=SEED, n_jobs=-1, **params))])
    if kind == "gbr":
        return Pipeline([("prep", _tree_preprocessor(features)),
                         ("model", GradientBoostingRegressor(random_state=SEED, **params))])
    raise ValueError(kind)


# ---------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------

def speed_to_hours(speed_knots, straight_km):
    speed = np.asarray(speed_knots, float)
    return np.asarray(straight_km, float) / ef.KM_PER_NAUTICAL_MILE / speed


TARGETS = {
    # name: (training target from frame, predictions -> hours)
    "effective_speed": (lambda d: d["effective_speed_knots"].to_numpy(float),
                        lambda p, d: speed_to_hours(np.maximum(p, MIN_SPEED_KNOTS), d["straight_line_km"])),
    "log_duration": (lambda d: np.log(d["actual_duration_hours"].to_numpy(float)),
                     lambda p, d: np.exp(p)),
}


# ---------------------------------------------------------------------------
# Metrics (all in hours)
# ---------------------------------------------------------------------------

def metrics(actual_h, pred_h, min_hours_for_mape: float = 1.0) -> dict:
    a = np.asarray(actual_h, float)
    p = np.asarray(pred_h, float)
    ape = np.abs(p - a) / a
    m = a >= min_hours_for_mape
    return {
        "n": int(len(a)),
        "mae_h": float(mean_absolute_error(a, p)),
        "rmse_h": float(math.sqrt(mean_squared_error(a, p))),
        "mape_pct": float(100 * ape[m].mean()) if m.any() else float("nan"),
        "mape_n": int(m.sum()),
        "mdape_pct": float(100 * np.median(ape)),
        "r2": float(r2_score(a, p)) if len(a) > 1 else float("nan"),
        "median_bias_pct": float(100 * np.median((p - a) / a)),
    }


def fit_predict_hours(kind, params, features, target, train: pd.DataFrame, test: pd.DataFrame):
    """Fit on train, return (hours predictions for test, number of invalid raw predictions)."""
    get_y, to_hours = TARGETS[target]
    model = make_model(kind, params, features)
    model.fit(ef.prepare_model_frame(train, features), get_y(train))
    raw = np.asarray(model.predict(ef.prepare_model_frame(test, features)), float)
    invalid = int((~np.isfinite(raw)).sum() + (raw < MIN_SPEED_KNOTS).sum()) if target == "effective_speed" else int((~np.isfinite(raw)).sum())
    return to_hours(raw, test), invalid, model


def grouped_cv_hours(kind, params, features, target, data: pd.DataFrame) -> tuple[np.ndarray, int]:
    """Out-of-fold hour predictions using the dataset's vessel-grouped cv_fold."""
    pred = np.full(len(data), np.nan)
    invalid = 0
    for fold in sorted(data["cv_fold"].unique()):
        test = data["cv_fold"].to_numpy() == fold
        h, inv, _ = fit_predict_hours(kind, params, features, target, data[~test], data[test])
        pred[test] = h
        invalid += inv
    return pred, invalid


def distance_band(km: pd.Series) -> pd.Series:
    return pd.cut(km, [0, 50, 150, 300, 600, np.inf],
                  labels=["<50 km", "50-150 km", "150-300 km", "300-600 km", ">600 km"])


def breakdown(frame: pd.DataFrame, pred_h: np.ndarray, by: pd.Series) -> dict:
    out = {}
    for key, idx in frame.groupby(by, observed=True).indices.items():
        out[str(key)] = metrics(frame["actual_duration_hours"].to_numpy()[idx], pred_h[idx])
    return out
