"""
Calibrate the speed-profile factor of the fuel estimator and save its config.

The only fitted quantity is k_profile per vessel type: the median (and
quartiles) of profile_ratio = fuel(method on actual AIS speed profile) /
fuel(method at constant average speed), over the 2017-18 reference voyages.
No measured fuel is involved; nothing here is an ML model of fuel.

Output: app/ml/models/fuel_v1/fuel_estimator_config.json

Run from the project root (after build_fuel_reference_dataset.py):
    .venv\\Scripts\\python.exe app\\ml\\fuel\\calibrate_fuel_estimator.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.fuel import fuel_method as fm  # noqa: E402

REFERENCE = ROOT / "app" / "ml" / "data" / "fuel_reference_voyages_v1.csv"
OUT = ROOT / "app" / "ml" / "models" / "fuel_v1" / "fuel_estimator_config.json"
ETA_EVAL = ROOT / "app" / "ml" / "reports" / "eta_model_evaluation.json"
ETA_META = ROOT / "app" / "ml" / "models" / "eta_v1" / "metadata.json"
METHOD_VERSION = "fuel-eng-v1.0.0"
AIS_TO_API = {"CONT": "container", "T": "oil_tanker", "GC": "general_cargo", "PAS": "passenger", "RORO": "ro_ro"}


def factor(s: pd.Series) -> dict:
    return {"median": float(s.median()), "p25": float(s.quantile(.25)), "p75": float(s.quantile(.75)),
            "n_voyages": int(s.size)}


def calibration_frame() -> pd.DataFrame:
    ref = pd.read_csv(REFERENCE)
    return ref[(ref.dataset == "training_2017_2018") & ref.usable].reset_index(drop=True)


def main() -> int:
    tr = calibration_frame()
    profile = {AIS_TO_API[t]: factor(g.profile_ratio) for t, g in tr.groupby("vessel_type")}
    profile["_all"] = factor(tr.profile_ratio)

    # Typical relative ETA error (median absolute % error, vessel-grouped CV)
    # by ETA source, copied read-only from the ETA evaluation results.
    eta_eval = json.loads(ETA_EVAL.read_text(encoding="utf-8"))
    eta_meta = json.loads(ETA_META.read_text(encoding="utf-8"))
    cv = eta_eval["cv"]
    eta_error = {
        "ml_full": cv[f"ML full ({eta_meta['models']['full']['kind']})"]["mdape_pct"] / 100,
        "ml_basic": cv[f"ML basic ({eta_meta['models']['basic']['kind']})"]["mdape_pct"] / 100,
        "calibrated_baseline": cv["calibrated baseline"]["mdape_pct"] / 100,
        "default_speed_baseline": eta_eval["cv_existing_default_formula_cont_t"]["existing API default speeds"]["mdape_pct"] / 100,
        "source": "app/ml/reports/eta_model_evaluation.json (vessel-grouped CV, MdAPE)",
    }
    config = {
        "method_version": METHOD_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kind": "engineering_estimate (not a trained ML model)",
        "source": "Olmer et al. (2017), ICCT, Greenhouse gas emissions from global shipping 2013-2015: "
                  "Detailed methodology; following the Third IMO GHG Study 2014",
        "profile_factor": profile,
        "eta_relative_error": eta_error,
        "calibration_region_bbox": eta_meta["training_data"]["region_bbox"],
        "calibration_data": {"file": REFERENCE.name, "voyages": int(len(tr)), "vessels": int(tr.mmsi.nunique()),
                             "period": [tr.atd.min(), tr.atd.max()], "region": "Baltic Sea"},
        "calibration_ranges": {"power_kw": [float(tr.power_kw.min()), float(tr.power_kw.max())],
                               "vessel_max_speed_knots": [float(tr.vessel_max_speed_knots.min()),
                                                          float(tr.vessel_max_speed_knots.max())]},
        "constants": {"sfoc_base_g_per_kwh": {f"{e}/{f}": v for (e, f), v in fm.SFOC_BASE.items()},
                      "sfoc_curve": fm.SFOC_CURVE, "ae_sfc_g_per_kwh": fm.AE_SFC, "hull_fouling": fm.HFF,
                      "weather": fm.WEATHER, "draught_adjustment": fm.DAF, "load_cap": fm.LF_CAP,
                      "me_off_below_knots": fm.ME_OFF_BELOW_KNOTS},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(json.dumps(profile, indent=1))
    print("calibration ranges", config["calibration_ranges"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
