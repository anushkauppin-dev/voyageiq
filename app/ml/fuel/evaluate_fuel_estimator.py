"""
Evaluate the fuel estimator (engineering method, version 1).

THERE IS NO MEASURED FUEL DATA, so real-world accuracy cannot be measured.
"Error" below is always relative to the REFERENCE: the same ICCT/IMO method
applied to each voyage's actual AIS speed profile. This checks the API's
simplification (one average speed from route distance and ETA), not whether
the method itself matches real fuel burn.

  A. 2017-18 voyages, vessel-grouped 5-fold CV (profile factor fitted on the
     other folds): calibrated estimate vs uncalibrated estimate vs a simple
     baseline (per-type median fuel per nautical mile x distance).
  B. 2019 voyages (never used): same comparison with the saved factor, plus
     end-to-end with the duration predicted by the saved ETA model.
  C. Sensitivity of the estimate to each assumption (median voyage per type).
  D. Implied fuel per hour / per nautical mile by type (plausibility only).

Outputs: app/ml/reports/fuel_model_evaluation.json, fuel_model_evaluation_tables.md

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\fuel\\evaluate_fuel_estimator.py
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
from app.ml.fuel import fuel_method as fm  # noqa: E402
from app.ml.fuel.build_fuel_reference_dataset import CENTRAL_SFOC, central_daf  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
REPORTS = ROOT / "app" / "ml" / "reports"
CONFIG = ROOT / "app" / "ml" / "models" / "fuel_v1" / "fuel_estimator_config.json"
ETA_DIR = ROOT / "app" / "ml" / "models" / "eta_v1"
AIS_TO_API = {"CONT": "container", "T": "oil_tanker", "GC": "general_cargo", "PAS": "passenger", "RORO": "ro_ro"}


def metrics(ref_kg, est_kg) -> dict:
    a, p = np.asarray(ref_kg, float) / 1000, np.asarray(est_kg, float) / 1000
    ape = np.abs(p - a) / a
    ss = ((a - a.mean()) ** 2).sum()
    return {"n": int(len(a)), "mae_t": float(np.mean(np.abs(p - a))), "rmse_t": float(np.sqrt(np.mean((p - a) ** 2))),
            "r2": float(1 - ((a - p) ** 2).sum() / ss) if ss > 0 else float("nan"),
            "mdape_pct": float(100 * np.median(ape)), "p90_ape_pct": float(100 * np.quantile(ape, .9)),
            "median_bias_pct": float(100 * np.median((p - a) / a))}


def table(rows: dict) -> str:
    cols = ["n", "mae_t", "rmse_t", "r2", "mdape_pct", "p90_ape_pct", "median_bias_pct"]
    s = "| Method | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols) + "\n"
    for k, m in rows.items():
        s += f"| {k} | " + " | ".join(f"{m[c]:,}" if c == "n" else f"{m[c]:.3f}" if c in ("r2", "mae_t", "rmse_t")
                                      else f"{m[c]:.1f}" for c in cols) + " |\n"
    return s


def group_table(frame, est: dict, by) -> str:
    names = list(est)
    s = "| Group | n | " + " | ".join(f"{n} MdAPE %" for n in names) + " | " + \
        " | ".join(f"{n} bias %" for n in names) + " |\n|---|---|" + "---|" * (2 * len(names)) + "\n"
    for key, idx in frame.groupby(by, observed=True).indices.items():
        ms = [metrics(frame.fuel_profile_kg.to_numpy()[idx], est[n][idx]) for n in names]
        s += f"| {key} | {len(idx):,} | " + " | ".join(f"{m['mdape_pct']:.1f}" for m in ms) + " | " + \
             " | ".join(f"{m['median_bias_pct']:+.1f}" for m in ms) + " |\n"
    return s


def bands(f: pd.DataFrame) -> pd.DataFrame:
    f = f.copy()
    f["distance_band"] = pd.cut(f.straight_line_km, [0, 50, 150, 300, 600, np.inf],
                                labels=["<50 km", "50-150 km", "150-300 km", "300-600 km", ">600 km"])
    f["size_band"] = pd.cut(f.dwt, [0, 3000, 10000, 30000, np.inf],
                            labels=["dwt <3k", "dwt 3-10k", "dwt 10-30k", "dwt >30k"])
    f.loc[f.dwt.isna(), "size_band"] = np.nan
    return f


def eta_predicted_hours(val: pd.DataFrame) -> np.ndarray:
    meta = json.loads((ETA_DIR / "metadata.json").read_text(encoding="utf-8"))
    models = {fs: joblib.load(ETA_DIR / meta["models"][fs]["file"]) for fs in ("basic", "full")}
    feats = val.merge(pd.read_csv(DATA / "eta_validation_dataset_v1.csv")[
        ["mmsi", "voyage", "month_sin", "month_cos", "winter", "breadth_m", "ice_class_ordinal"]],
        on=["mmsi", "voyage"], how="left")
    assert len(feats) == len(val)
    full_ok = feats[[c for _, c, _, _ in ef.CHARACTERISTICS]].notna().all(axis=1).to_numpy()
    sp = np.where(full_ok,
                  models["full"].predict(ef.prepare_model_frame(feats, meta["models"]["full"]["features"])),
                  models["basic"].predict(ef.prepare_model_frame(feats, meta["models"]["basic"]["features"])))
    return feats.straight_line_km.to_numpy() / fm.KM_PER_NM / np.maximum(sp, 0.5)


def main() -> int:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    ref = pd.read_csv(DATA / "fuel_reference_voyages_v1.csv")
    ref = ref[ref.usable & (ref.fuel_profile_kg > 0)]
    tr = bands(ref[ref.dataset == "training_2017_2018"].reset_index(drop=True))
    va = bands(ref[ref.dataset == "validation_2019"].reset_index(drop=True))
    res, md = {"method_version": cfg["method_version"]}, []
    w = md.append

    # ---------------- A. grouped CV ----------------
    est = {"uncalibrated (k=1)": tr.fuel_avgspeed_kg.to_numpy(),
           "calibrated (k by type)": np.full(len(tr), np.nan),
           "baseline: median kg/nm x distance": np.full(len(tr), np.nan)}
    nm = tr.sailed_distance_km.to_numpy() / fm.KM_PER_NM
    for fold in sorted(tr.cv_fold.unique()):
        te = tr.cv_fold.to_numpy() == fold
        train = tr[~te]
        k = train.groupby("vessel_type").profile_ratio.median()
        est["calibrated (k by type)"][te] = tr.fuel_avgspeed_kg[te] * tr.vessel_type[te].map(k).to_numpy()
        per_nm = (train.fuel_profile_kg / (train.sailed_distance_km / fm.KM_PER_NM)).groupby(train.vessel_type).median()
        est["baseline: median kg/nm x distance"][te] = tr.vessel_type[te].map(per_nm).to_numpy() * nm[te]
    res["cv"] = {k: metrics(tr.fuel_profile_kg, v) for k, v in est.items()}

    # ---------------- B. 2019 ----------------
    k_all = {t: cfg["profile_factor"][AIS_TO_API[t]]["median"] for t in AIS_TO_API}
    va_k = va.vessel_type.map(k_all).to_numpy()
    eta_h = eta_predicted_hours(va)
    va_nm = va.sailed_distance_km.to_numpy() / fm.KM_PER_NM
    e2e = np.array([kk * fm.me_fuel_average_speed_kg(h, n / h, p, v, CENTRAL_SFOC, fm.HFF["central"],
                                                     fm.WEATHER["central"], central_daf(t))
                    for kk, h, n, p, v, t in zip(va_k, eta_h, va_nm, va.power_kw, va.vessel_max_speed_knots,
                                                 va.vessel_type)])
    vest = {"uncalibrated (k=1)": va.fuel_avgspeed_kg.to_numpy(),
            "calibrated (k by type)": va.fuel_avgspeed_kg.to_numpy() * va_k,
            "calibrated + ETA-model duration (end-to-end)": e2e}
    res["validation_2019"] = {k: metrics(va.fuel_profile_kg, v) for k, v in vest.items()}
    res["validation_2019_eta_duration_mdape_pct"] = float(100 * np.median(np.abs(eta_h - va.actual_duration_hours) / va.actual_duration_hours))

    # ---------------- C. sensitivity ----------------
    sens = {}
    for t, g in tr.groupby("vessel_type"):
        r = g.iloc[(g.fuel_profile_kg - g.fuel_profile_kg.median()).abs().argsort().iloc[0]]
        base = dict(sfoc_base=CENTRAL_SFOC, hff=fm.HFF["central"], weather=fm.WEATHER["central"], daf=central_daf(t))
        avg = r.sailed_distance_km / fm.KM_PER_NM / r.actual_duration_hours

        def run(**chg):
            p = {**base, **chg}
            return fm.me_fuel_average_speed_kg(r.actual_duration_hours, avg, r.power_kw, r.vessel_max_speed_knots, **p)
        c0 = run()
        cases = {"SFOC 185 g/kWh": run(sfoc_base=185), "SFOC 215 g/kWh": run(sfoc_base=215),
                 "hull fouling 1.02": run(hff=1.02), "hull fouling 1.11": run(hff=1.11),
                 "weather 1.10": run(weather=1.10), "weather 1.15": run(weather=1.15),
                 "SFOC curve coefficient 0.405 (as printed)": None}
        fm.SFOC_CURVE, saved = (0.405, -0.710, 1.280), fm.SFOC_CURVE
        cases["SFOC curve coefficient 0.405 (as printed)"] = run()
        fm.SFOC_CURVE = saved
        q = cfg["eta_relative_error"]["ml_full"]
        for lab, f in (("ETA -" + f"{q:.0%}", 1 - q), ("ETA +" + f"{q:.0%}", 1 + q)):
            h = r.actual_duration_hours * f
            cases[lab] = fm.me_fuel_average_speed_kg(h, r.sailed_distance_km / fm.KM_PER_NM / h, r.power_kw,
                                                     r.vessel_max_speed_knots, **base)
        sens[t] = {"voyage": {"power_kw": r.power_kw, "vmax_kn": r.vessel_max_speed_knots, "avg_speed_kn": avg,
                              "hours": r.actual_duration_hours, "central_me_t": c0 / 1000},
                   "change_pct": {k: 100 * (v / c0 - 1) for k, v in cases.items()}}
    res["sensitivity"] = sens

    # ---------------- D. plausibility ----------------
    tr["kg_per_h"] = tr.fuel_profile_kg / tr.actual_duration_hours
    tr["kg_per_nm"] = tr.fuel_profile_kg / (tr.sailed_distance_km / fm.KM_PER_NM)
    res["implied_rates"] = json.loads(tr.groupby("vessel_type")[["kg_per_h", "kg_per_nm", "fuel_profile_kg"]]
                                      .median().round(1).to_json(orient="index"))

    # ---------------- report ----------------
    w(f"# Fuel estimator evaluation tables ({cfg['method_version']})\n")
    w("Generated by `app/ml/fuel/evaluate_fuel_estimator.py`. **All errors are relative to the engineering "
      "reference (the ICCT/IMO method on each voyage's actual AIS speed profile), not to measured fuel, which does "
      "not exist in this project.** Main-engine fuel only, central assumptions. Tonnes per voyage.\n")
    w("## A. 2017-18 voyages, vessel-grouped 5-fold CV\n"); w(table(res["cv"]))
    w("### By vessel type (MdAPE % and median bias %)\n"); w(group_table(tr, est, "vessel_type"))
    w("### By straight-line distance\n"); w(group_table(tr, est, "distance_band"))
    w("### By vessel size\n"); w(group_table(tr.dropna(subset=["size_band"]),
                                             {k: v[tr.size_band.notna().to_numpy()] for k, v in est.items()}, "size_band"))
    w(f"\n## B. May-June 2019 voyages ({len(va)} with power and max speed; never used for calibration)\n")
    w(table(res["validation_2019"]))
    w(f"ETA model duration error on these voyages: MdAPE {res['validation_2019_eta_duration_mdape_pct']:.1f}%.\n")
    w("### By vessel type\n"); w(group_table(va, vest, "vessel_type"))
    w("\n## C. Sensitivity (main-engine fuel change vs central, median voyage per type)\n")
    keys = list(next(iter(sens.values()))["change_pct"])
    w("| Type | central ME t | " + " | ".join(keys) + " |\n|---|---|" + "---|" * len(keys))
    for t, s in sens.items():
        w(f"| {t} | {s['voyage']['central_me_t']:.2f} | " + " | ".join(f"{s['change_pct'][k]:+.1f}%" for k in keys) + " |")
    w("\n## D. Implied main-engine fuel rates by type (reference, median; plausibility only)\n")
    w("| Type | kg/h | kg/nm | t per voyage |\n|---|---|---|---|")
    for t, r in res["implied_rates"].items():
        w(f"| {t} | {r['kg_per_h']:.0f} | {r['kg_per_nm']:.1f} | {r['fuel_profile_kg']/1000:.2f} |")

    (REPORTS / "fuel_model_evaluation_tables.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (REPORTS / "fuel_model_evaluation.json").write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
