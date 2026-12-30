"""
Train, tune and save the VoyageIQ ETA model (version 1).

Steps
  1. Load app/ml/data/eta_training_dataset_v1.csv (included voyages only).
  2. Development set = voyages before the chronological holdout.
  3. For two feature sets (basic, full) tune each model family with random
     hyperparameter search, scored by out-of-fold MAE in hours from the
     dataset's vessel-grouped folds (a vessel is never in train and test).
  4. Select per feature set: lowest CV MAE; a scikit-learn model is preferred
     over LightGBM, and a smaller model over a larger one, when within 2%.
  5. Confirm on the chronological holdout (train on development, test on
     holdout) against the calibrated speed baseline.
  6. Refit the selected models on all included voyages and save artifacts to
     app/ml/models/eta_v1/.

Run from the project root (takes several minutes):
    .venv\\Scripts\\python.exe app\\ml\\eta\\train_eta_model.py
"""

from __future__ import annotations

import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.model_selection import ParameterSampler

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.eta import eta_features as ef  # noqa: E402
from app.ml.eta import eta_modeling as em  # noqa: E402

DATASET = ROOT / "app" / "ml" / "data" / "eta_training_dataset_v1.csv"
MODEL_DIR = ROOT / "app" / "ml" / "models" / "eta_v1"
MODEL_VERSION = "eta-v1.0.0"
SELECTION_TOLERANCE = 0.02

SEARCH = {
    "hgb": ({"learning_rate": [0.03, 0.06, 0.1], "max_iter": [200, 400, 700],
             "max_leaf_nodes": [15, 31, 63], "min_samples_leaf": [20, 50, 100],
             "l2_regularization": [0.0, 1.0, 5.0], "loss": ["squared_error", "absolute_error"]}, 14),
    "lgbm": ({"learning_rate": [0.03, 0.06], "n_estimators": [300, 600],
              "num_leaves": [15, 31, 63], "min_child_samples": [20, 50, 100],
              "reg_lambda": [0.0, 1.0, 5.0], "subsample": [0.8, 1.0], "subsample_freq": [1],
              "colsample_bytree": [0.8, 1.0]}, 10),
    "rf": ({"n_estimators": [300], "max_depth": [None, 20, 12], "min_samples_leaf": [1, 5, 20],
            "max_features": [1.0, 0.6, 0.33]}, 6),
    "gbr": ({"n_estimators": [200, 400], "learning_rate": [0.05, 0.1], "max_depth": [3, 5],
             "subsample": [0.8, 1.0], "min_samples_leaf": [10, 50]}, 6),
}
FEATURE_SETS = {"basic": ef.BASIC_FEATURES, "full": ef.FULL_FEATURES}
PREFERENCE = ["hgb", "gbr", "rf", "lgbm"]   # tie-break order (simplest/lightest first)


def score(kind, params, features, target, dev):
    pred, invalid = em.grouped_cv_hours(kind, params, features, target, dev)
    m = em.metrics(dev["actual_duration_hours"], pred)
    m["invalid_predictions"] = invalid
    return m


def main() -> int:
    t0 = time.time()
    data = pd.read_csv(DATASET)
    inc = data[data.include_in_training].reset_index(drop=True)
    dev = inc[~inc.chronological_holdout].reset_index(drop=True)
    hold = inc[inc.chronological_holdout].reset_index(drop=True)
    print(f"included {len(inc):,}  development {len(dev):,}  holdout {len(hold):,}", flush=True)

    results = []
    for fs_name, feats in FEATURE_SETS.items():
        for kind in ["dummy", "calibrated"]:
            m = score(kind, {}, feats, "effective_speed", dev)
            results.append({"feature_set": fs_name, "kind": kind, "target": "effective_speed", "params": {}, **m})
        for kind, (grid, n_iter) in SEARCH.items():
            for params in ParameterSampler(grid, n_iter=n_iter, random_state=em.SEED):
                params = {k: (None if v is None else v) for k, v in params.items()}
                m = score(kind, params, feats, "effective_speed", dev)
                results.append({"feature_set": fs_name, "kind": kind, "target": "effective_speed",
                                "params": params, **m})
                print(f"[{time.time()-t0:5.0f}s] {fs_name:5s} {kind:5s} MAE {m['mae_h']:.3f} h "
                      f"MdAPE {m['mdape_pct']:.1f}%  {params}", flush=True)

    res = pd.DataFrame(results)

    def best_of(fs, kind, target="effective_speed"):
        r = res[(res.feature_set == fs) & (res.kind == kind) & (res.target == target)]
        return r.loc[r.mae_h.idxmin()]

    selected = {}
    for fs_name, feats in FEATURE_SETS.items():
        bests = {k: best_of(fs_name, k) for k in SEARCH}
        best_mae = min(b.mae_h for b in bests.values())
        choice = next(k for k in PREFERENCE if bests[k].mae_h <= best_mae * (1 + SELECTION_TOLERANCE))
        selected[fs_name] = {"kind": choice, "params": bests[choice].params, "features": feats,
                             "cv_dev": {k: bests[choice][k] for k in ["mae_h", "rmse_h", "mape_pct", "mdape_pct", "r2", "median_bias_pct"]},
                             "best_per_kind_cv_mae_h": {k: float(b.mae_h) for k, b in bests.items()}}
        # Direct-duration comparison with the same model and parameters.
        m = score(choice, bests[choice].params, feats, "log_duration", dev)
        results.append({"feature_set": fs_name, "kind": choice, "target": "log_duration",
                        "params": bests[choice].params, **m})
        print(f"{fs_name}: selected {choice} (CV MAE {bests[choice].mae_h:.3f} h); "
              f"direct log-duration MAE {m['mae_h']:.3f} h", flush=True)

    # Chronological holdout confirmation.
    holdout = {}
    for fs_name, sel in selected.items():
        h, inv, _ = em.fit_predict_hours(sel["kind"], sel["params"], sel["features"], "effective_speed", dev, hold)
        hb, _, _ = em.fit_predict_hours("calibrated", {}, sel["features"], "effective_speed", dev, hold)
        holdout[fs_name] = {"model": em.metrics(hold.actual_duration_hours, h),
                            "calibrated_baseline": em.metrics(hold.actual_duration_hours, hb),
                            "invalid_predictions": inv}
        print(f"holdout {fs_name}: model MAE {holdout[fs_name]['model']['mae_h']:.3f} h vs "
              f"baseline {holdout[fs_name]['calibrated_baseline']['mae_h']:.3f} h", flush=True)

    # Decide whether ML is used in production at all.
    cv_base = res[(res.kind == "calibrated") & (res.feature_set == "basic")].iloc[0].mae_h
    ml_enabled = {fs: bool(selected[fs]["cv_dev"]["mae_h"] < cv_base
                           and holdout[fs]["model"]["mae_h"] < holdout[fs]["calibrated_baseline"]["mae_h"])
                  for fs in selected}

    # Final fit on all included voyages and save.
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    files = {}
    for fs_name, sel in selected.items():
        model = em.make_model(sel["kind"], sel["params"], sel["features"])
        model.fit(ef.prepare_model_frame(inc, sel["features"]), inc["effective_speed_knots"].to_numpy(float))
        path = MODEL_DIR / f"eta_{fs_name}.joblib"
        joblib.dump(model, path, compress=3)
        files[fs_name] = path.name

    numeric_ranges = {c: [float(inc[c].min()), float(inc[c].max())]
                      for c in ["straight_line_km"] + [c for _, c, _, _ in ef.CHARACTERISTICS]}
    metadata = {
        "model_version": MODEL_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "target": "effective_speed_knots = straight_line_km / 1.852 / actual_duration_hours",
        "eta_formula": "eta_hours = straight_line_km / 1.852 / predicted_effective_speed_knots",
        "distance_basis": "straight-line WGS-84 geodesic between first and last route/voyage positions",
        "weather_used": False,
        "training_data": {"dataset": DATASET.name, "voyages": len(inc), "vessels": int(inc.mmsi.nunique()),
                          "period": [inc.atd.min(), inc.atd.max()], "quality_rule": "C",
                          "months_present": sorted(int(m) for m in pd.to_datetime(inc.atd).dt.month.unique()),
                          "region_bbox": {"lat": [float(min(inc.start_lat.min(), inc.end_lat.min())),
                                                  float(max(inc.start_lat.max(), inc.end_lat.max()))],
                                          "lon": [float(min(inc.start_lon.min(), inc.end_lon.min())),
                                                  float(max(inc.start_lon.max(), inc.end_lon.max()))]}},
        "models": {fs: {"file": files[fs], "kind": sel["kind"], "params": sel["params"],
                        "features": sel["features"], "enabled": ml_enabled[fs],
                        "cv_development": sel["cv_dev"], "holdout": holdout[fs],
                        "best_per_kind_cv_mae_h": sel["best_per_kind_cv_mae_h"]}
                   for fs, sel in selected.items()},
        "full_model_required_inputs": [n for n, _, _, _ in ef.CHARACTERISTICS],
        "supported_ais_types": ef.AIS_TYPES,
        "api_to_ais_type": ef.API_TO_AIS_TYPE,
        "input_ranges": numeric_ranges,
        "calibrated_speed_knots": {k: float(v) for k, v in
                                   inc.groupby("vessel_type").effective_speed_knots.median().items()},
        "calibrated_baseline_cv_mae_h": float(cv_base),
        "min_valid_predicted_speed_knots": em.MIN_SPEED_KNOTS,
        "environment": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                        "numpy": np.__version__, "pandas": pd.__version__},
        "training_config": {"search": {k: {"grid": g, "n_iter": n} for k, (g, n) in SEARCH.items()},
                            "selection_tolerance": SELECTION_TOLERANCE, "preference": PREFERENCE,
                            "seed": em.SEED},
    }
    (MODEL_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2, default=str), encoding="utf-8")
    pd.DataFrame(results).to_json(MODEL_DIR / "tuning_results.json", orient="records", indent=1, default_handler=str)
    print(f"Saved models to {MODEL_DIR} in {time.time()-t0:.0f}s; ML enabled: {ml_enabled}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
