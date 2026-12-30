"""
Evaluate the VoyageIQ ETA model (version 1) against baselines.

Uses the configurations selected by train_eta_model.py (metadata.json) and
writes app/ml/reports/eta_model_evaluation.md and eta_model_evaluation.json.

Evaluations
  A. Vessel-grouped 5-fold cross-validation on all included voyages
     (every test vessel is unseen by its model), with breakdowns by vessel
     type, distance band, season, and seen/unseen port pair.
  B. Chronological holdout: train on voyages before 2018-09-01, test after;
     split into previously seen / unseen vessels and port pairs.
  C. External 2019 validation voyages with the saved production models;
     split into seen / unseen vessels and routes (routes matched by location
     because that file uses different port IDs).

All errors are in hours of voyage duration. No model is saved here.

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\eta\\evaluate_eta_model.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.eta import eta_features as ef  # noqa: E402
from app.ml.eta import eta_modeling as em  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
MODEL_DIR = ROOT / "app" / "ml" / "models" / "eta_v1"
REPORTS = ROOT / "app" / "ml" / "reports"
API_DEFAULT = {"CONT": 18.0, "T": 13.0}   # eta_baseline defaults for container / oil_tanker


def default_formula_hours(frame):
    """Existing API default speeds on the straight-line distance (CONT and T only)."""
    sp = frame.vessel_type.map(API_DEFAULT)
    return em.speed_to_hours(sp, frame.straight_line_km)


def run_methods(train, test, sel, include_direct=True):
    """Return {method: hours predictions for test}."""
    out = {}
    out["dummy (median speed)"], _, _ = em.fit_predict_hours("dummy", {}, ef.BASIC_FEATURES, "effective_speed", train, test)
    out["calibrated baseline"], _, _ = em.fit_predict_hours("calibrated", {}, ef.BASIC_FEATURES, "effective_speed", train, test)
    for fs in ("basic", "full"):
        s = sel[fs]
        out[f"ML {fs} ({s['kind']})"], _, _ = em.fit_predict_hours(s["kind"], s["params"], s["features"], "effective_speed", train, test)
    if include_direct:
        s = sel["full"]
        out[f"ML full direct log-duration ({s['kind']})"], _, _ = em.fit_predict_hours(
            s["kind"], s["params"], s["features"], "log_duration", train, test)
    return out


def oof(data, sel):
    preds = {}
    for fold in sorted(data.cv_fold.unique()):
        te = data.cv_fold.to_numpy() == fold
        for k, v in run_methods(data[~te], data[te], sel).items():
            preds.setdefault(k, np.full(len(data), np.nan))[te] = v
    return preds


def table(rows: dict, cols=("n", "mae_h", "rmse_h", "mape_pct", "mdape_pct", "r2", "median_bias_pct")) -> str:
    head = "| Method | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols) + "\n"
    body = ""
    for name, m in rows.items():
        body += f"| {name} | " + " | ".join(
            (f"{m[c]:,}" if isinstance(m[c], int) else f"{m[c]:.3f}" if c == "r2" else f"{m[c]:.2f}")
            for c in cols) + " |\n"
    return head + body


def group_table(frame, preds, by, methods) -> str:
    keys = [k for k in frame.groupby(by, observed=True).indices]
    s = "| Group | n | " + " | ".join(f"{m} MAE h" for m in methods) + " | " + \
        " | ".join(f"{m} MdAPE %" for m in methods) + " |\n"
    s += "|---|---|" + "---|" * (2 * len(methods)) + "\n"
    for key, idx in frame.groupby(by, observed=True).indices.items():
        a = frame.actual_duration_hours.to_numpy()[idx]
        ms = [em.metrics(a, preds[m][idx]) for m in methods]
        s += f"| {key} | {len(idx):,} | " + " | ".join(f"{x['mae_h']:.2f}" for x in ms) + " | " + \
             " | ".join(f"{x['mdape_pct']:.1f}" for x in ms) + " |\n"
    return s


def main() -> int:
    meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))
    sel = {fs: {"kind": m["kind"], "params": m["params"], "features": m["features"]} for fs, m in meta["models"].items()}
    data = pd.read_csv(DATA / "eta_training_dataset_v1.csv")
    inc = data[data.include_in_training].reset_index(drop=True)
    inc["route"] = inc.start_port.astype(str) + "->" + inc.end_port.astype(str)
    inc["season"] = np.where(inc.winter == 1, "winter (Nov-Apr)", "summer (May-Oct)")
    inc["band"] = em.distance_band(inc.straight_line_km)
    res = {"model_version": meta["model_version"]}
    md = []
    w = md.append

    # ---------------- A. vessel-grouped CV ----------------
    preds = oof(inc, sel)
    a = inc.actual_duration_hours
    res["cv"] = {k: em.metrics(a, v) for k, v in preds.items()}
    ml_full = f"ML full ({sel['full']['kind']})"
    ml_basic = f"ML basic ({sel['basic']['kind']})"
    focus = ["calibrated baseline", ml_basic, ml_full]
    # unseen port pair within CV: route absent from the training folds
    unseen_route = np.zeros(len(inc), bool)
    for fold in sorted(inc.cv_fold.unique()):
        te = inc.cv_fold.to_numpy() == fold
        unseen_route[te] = ~inc.route[te].isin(set(inc.route[~te])).to_numpy()
    inc["port_pair"] = np.where(unseen_route, "unseen port pair", "seen port pair")
    per_fold = {k: [float(em.metrics(a[inc.cv_fold == f], preds[k][inc.cv_fold == f])["mae_h"])
                    for f in sorted(inc.cv_fold.unique())] for k in focus}
    res["cv_per_fold_mae_h"] = per_fold
    sub = inc.vessel_type.isin(API_DEFAULT)
    res["cv_existing_default_formula_cont_t"] = {
        "existing API default speeds": em.metrics(a[sub], default_formula_hours(inc[sub])),
        "calibrated baseline": em.metrics(a[sub], preds["calibrated baseline"][sub]),
        ml_full: em.metrics(a[sub], preds[ml_full][sub])}

    # ---------------- B. chronological holdout ----------------
    dev, hold = inc[~inc.chronological_holdout].reset_index(drop=True), inc[inc.chronological_holdout].reset_index(drop=True)
    hp = run_methods(dev, hold, sel)
    hold["vessel_seen"] = np.where(hold.mmsi.isin(set(dev.mmsi)), "previously seen vessel", "unseen vessel")
    hold["port_pair"] = np.where(hold.route.isin(set(dev.route)), "seen port pair", "unseen port pair")
    res["holdout"] = {k: em.metrics(hold.actual_duration_hours, v) for k, v in hp.items()}

    # ---------------- C. external 2019 validation ----------------
    val = pd.read_csv(DATA / "eta_validation_dataset_v1.csv")
    val = val[val.usable].reset_index(drop=True)
    models = {fs: joblib.load(MODEL_DIR / meta["models"][fs]["file"]) for fs in ("basic", "full")}
    req = meta["full_model_required_inputs"]
    full_ok = val[[c for _, c, _, _ in ef.CHARACTERISTICS]].notna().all(axis=1).to_numpy()
    sp_basic = models["basic"].predict(ef.prepare_model_frame(val, sel["basic"]["features"]))
    sp_full = models["full"].predict(ef.prepare_model_frame(val, sel["full"]["features"]))
    sp_api = np.where(full_ok, sp_full, sp_basic)          # what the API would do
    to_h = lambda sp: em.speed_to_hours(np.maximum(sp, em.MIN_SPEED_KNOTS), val.straight_line_km)
    cal = val.vessel_type.map(meta["calibrated_speed_knots"]).to_numpy(float)
    vp = {"calibrated baseline": to_h(cal), ml_basic: to_h(sp_basic), "ML as used by API (full if characteristics, else basic)": to_h(sp_api)}
    val["vessel_seen"] = np.where(val.seen_vessel, "previously seen vessel", "unseen vessel")
    val["route_seen"] = np.where(val.seen_route_geo, "seen route (20 km match)", "unseen route")
    res["validation"] = {k: em.metrics(val.actual_duration_hours, v) for k, v in vp.items()}
    res["validation_counts"] = {"voyages": len(val), "with_full_characteristics": int(full_ok.sum()),
                                "seen_vessels": int(val.seen_vessel.sum()), "seen_routes": int(val.seen_route_geo.sum())}

    # ---------------- report ----------------
    w(f"# ETA model evaluation ({meta['model_version']})\n")
    w("Generated by `app/ml/eta/evaluate_eta_model.py`. Errors are in **hours of voyage duration**. "
      "MAPE excludes voyages shorter than 1 h (division by small numbers); MdAPE is the median absolute "
      "percentage error over all voyages; median bias < 0 means predictions are too short.\n")
    w("Distance basis for every method: straight-line geodesic distance between voyage start and end. "
      "Weather is not an input.\n")
    w("## Selected models\n")
    for fs, m in meta["models"].items():
        w(f"- **{fs}**: `{m['kind']}`, features {m['features']}, params `{m['params']}`, "
          f"enabled in API: **{m['enabled']}**")
    w("\nBest tuned CV MAE (h) per model family on the development period:\n")
    for fs, m in meta["models"].items():
        w(f"- {fs}: " + ", ".join(f"{k} {v:.3f}" for k, v in sorted(m.get('best_per_kind_cv_mae_h', {}).items(), key=lambda x: x[1])))
    w("\n## A. Vessel-grouped 5-fold cross-validation (all 18,605 included voyages; every test vessel unseen)\n")
    w(table(res["cv"]))
    w("Per-fold MAE (h):\n")
    for k, v in per_fold.items():
        w(f"- {k}: " + ", ".join(f"{x:.2f}" for x in v))
    beats = sum(m < b for m, b in zip(per_fold[ml_full], per_fold["calibrated baseline"]))
    w(f"\n{ml_full} beats the calibrated baseline in {beats} of {len(per_fold[ml_full])} folds.\n")
    w("### By vessel type\n"); w(group_table(inc, preds, "vessel_type", focus))
    w("### By straight-line distance\n"); w(group_table(inc, preds, "band", focus))
    w("### By season\n"); w(group_table(inc, preds, "season", focus))
    w("### Seen vs unseen port pairs (relative to each fold's training data)\n"); w(group_table(inc, preds, "port_pair", focus))
    w("### Existing API default speeds (container 18 kn, oil tanker 13 kn) on CONT and T voyages\n")
    w(table(res["cv_existing_default_formula_cont_t"]))
    w(f"\n## B. Chronological holdout (train before 2018-09-01: {len(dev):,} voyages; test after: {len(hold):,})\n")
    w(table(res["holdout"]))
    w("### Previously seen vs unseen vessels\n"); w(group_table(hold, hp, "vessel_seen", focus))
    w("### Seen vs unseen port pairs\n"); w(group_table(hold, hp, "port_pair", focus))
    w("### By vessel type\n"); w(group_table(hold, hp, "vessel_type", focus))
    w(f"\n## C. External validation: May-June 2019 ({len(val)} voyages, saved production models)\n")
    w(f"{res['validation_counts']['seen_vessels']} voyages are from vessels in the training data (production models were "
      f"trained on all 2017-18 voyages, so those vessels are *seen*); {res['validation_counts']['with_full_characteristics']} "
      "have all vessel characteristics. This file's port IDs differ from the training port list, so routes are matched by "
      "location (start and end within 20 km). The file only covers summer 2019.\n")
    w(table(res["validation"]))
    vfocus = list(vp)
    w("### Previously seen vs unseen vessels\n"); w(group_table(val, vp, "vessel_seen", vfocus))
    w("### Seen vs unseen routes\n"); w(group_table(val, vp, "route_seen", vfocus))
    w("### By vessel type\n"); w(group_table(val, vp, "vessel_type", vfocus))

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "eta_model_evaluation_tables.md").write_text("\n".join(md), encoding="utf-8")
    (REPORTS / "eta_model_evaluation.json").write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
