"""
Build the fuel REFERENCE dataset (version 1).

IMPORTANT: these are not measured fuel consumptions. No measured fuel data
exists in the project. For each voyage this script applies the engineering
method in fuel_method.py twice, with identical central assumptions:

  fuel_profile_kg  ICCT bottom-up method integrated over the voyage's actual
                   AIS speed-over-ground profile (the method as published).
  fuel_avgspeed_kg the same method with one constant average speed
                   (sailed distance / duration), which is all the API can know
                   (route distance and predicted ETA).

profile_ratio = fuel_profile_kg / fuel_avgspeed_kg measures how much the
average-speed simplification under- or over-estimates the published method.
It is used to calibrate the API estimate (calibrate_fuel_estimator.py).

Inputs (read only): eta_training_dataset_v1.csv, eta_validation_dataset_v1.csv,
raw AIS training_set.csv and validation_set_summer.csv.
Outputs: app/ml/data/fuel_reference_voyages_v1.csv (+ .columns.json)

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\fuel\\build_fuel_reference_dataset.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.fuel import fuel_method as fm  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
RAW = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data")
OUTPUT = DATA / "fuel_reference_voyages_v1.csv"
KNOTS_PER_MS = 1.943844


def to_hours(values) -> np.ndarray:
    """Timestamps -> hours since 1970, independent of the datetime resolution (pandas 3 uses us)."""
    return ((pd.to_datetime(values) - pd.Timestamp("1970-01-01")) / pd.Timedelta(hours=1)).to_numpy(float)
CENTRAL_SFOC = float(np.mean(list(fm.SFOC_BASE.values())))   # 200 g/kWh, engine/fuel unknown


def central_daf(ais_type: str) -> float:
    return float(np.mean([fm.DAF[c] for c in fm.AIS_TO_CLASSES[ais_type]]))


def compute(voy: pd.DataFrame, profiles) -> pd.DataFrame:
    out = []
    for r, (t_h, sog) in zip(voy.itertuples(index=False), profiles):
        args = dict(power_kw=r.power_kw, vmax_kn=r.vessel_max_speed_knots, sfoc_base=CENTRAL_SFOC,
                    hff=fm.HFF["central"], weather=fm.WEATHER["central"], daf=central_daf(r.vessel_type))
        prof = fm.me_fuel_profile_kg(t_h, sog, **args) if t_h is not None else np.nan
        avg_kn = r.sailed_distance_km / fm.KM_PER_NM / r.actual_duration_hours
        avg = fm.me_fuel_average_speed_kg(r.actual_duration_hours, avg_kn, **args)
        lf_prof = fm.load_factor(sog, r.vessel_max_speed_knots, args["hff"], args["weather"], args["daf"]) \
            if t_h is not None else np.array([np.nan])
        out.append({
            "avg_speed_knots_sailed": avg_kn,
            "profile_points": 0 if t_h is None else len(t_h),
            "profile_hours": np.nan if t_h is None else float(t_h[-1] - t_h[0]),
            "profile_max_sog_knots": np.nan if t_h is None else float(np.nanmax(sog)),
            "profile_share_lf_capped": float(np.mean(lf_prof >= fm.LF_CAP)),
            "avg_speed_over_vmax": avg_kn / r.vessel_max_speed_knots,
            "fuel_profile_kg": prof, "fuel_avgspeed_kg": avg,
        })
    res = pd.concat([voy.reset_index(drop=True), pd.DataFrame(out)], axis=1)
    res["profile_ratio"] = res.fuel_profile_kg / res.fuel_avgspeed_kg.where(res.fuel_avgspeed_kg > 0)
    return res


def training_profiles(voy: pd.DataFrame):
    t0 = time.time()
    raw = pd.read_csv(RAW / "training_set.csv", usecols=["timestamp", "mmsi", "speed"])
    raw["t"] = to_hours(raw.timestamp)
    raw = raw.sort_values(["mmsi", "t"], kind="stable")
    mmsi = raw.mmsi.to_numpy(); t = raw.t.to_numpy(); sog = raw.speed.to_numpy() * KNOTS_PER_MS
    starts = {m: (a, b) for m, a, b in zip(*np.unique(mmsi, return_index=True),
                                           np.r_[np.unique(mmsi, return_index=True)[1][1:], len(mmsi)])}
    print(f"raw AIS loaded in {time.time()-t0:.0f}s", flush=True)
    atd = to_hours(voy.atd)
    ata = to_hours(voy.ata)
    for m, a_t, b_t in zip(voy.mmsi, atd, ata):
        a, b = starts.get(m, (0, 0))
        lo = a + np.searchsorted(t[a:b], a_t - 1e-9, "left")
        hi = a + np.searchsorted(t[a:b], b_t + 1e-9, "right")
        yield (t[lo:hi], sog[lo:hi]) if hi - lo >= 2 else (None, None)


def validation_profiles(voy: pd.DataFrame):
    raw = pd.read_csv(RAW / "validation_set_summer.csv", usecols=["timestamp", "mmsi", "voyage", "speed"])
    raw["t"] = to_hours(raw.timestamp)
    groups = {k: g.sort_values("t") for k, g in raw.groupby(["mmsi", "voyage"])}
    for m, v in zip(voy.mmsi, voy.voyage):
        g = groups.get((m, v))
        yield (None, None) if g is None or len(g) < 2 else (g.t.to_numpy(), g.speed.to_numpy() * KNOTS_PER_MS)


def main() -> int:
    keep = ["mmsi", "vessel_type", "atd", "ata", "actual_duration_hours", "sailed_distance_km",
            "straight_line_km", "power_kw", "vessel_max_speed_knots", "dwt", "draft_m"]
    tr = pd.read_csv(DATA / "eta_training_dataset_v1.csv")
    tr = tr[tr.include_in_training & tr.power_kw.notna() & tr.vessel_max_speed_knots.notna()]
    tr = tr[keep + ["voyage_id", "cv_fold", "chronological_holdout"]].reset_index(drop=True)
    va = pd.read_csv(DATA / "eta_validation_dataset_v1.csv")
    va = va[va.usable & va.power_kw.notna() & va.vessel_max_speed_knots.notna()]
    va = va[keep + ["voyage", "seen_vessel"]].reset_index(drop=True)

    tr_res = compute(tr, list(training_profiles(tr)))
    tr_res["dataset"] = "training_2017_2018"
    va_res = compute(va, list(validation_profiles(va)))
    va_res["dataset"] = "validation_2019"
    res = pd.concat([tr_res, va_res], ignore_index=True)
    res["usable"] = (res.profile_points >= 2) & res.profile_ratio.notna() & np.isfinite(res.profile_ratio)

    tmp = OUTPUT.with_name(OUTPUT.name + ".tmp")
    res.to_csv(tmp, index=False)
    os.replace(tmp, OUTPUT)
    OUTPUT.with_suffix(".columns.json").write_text(json.dumps({
        "warning": "fuel_* columns are ENGINEERING ESTIMATES from fuel_method.py, not measured fuel consumption",
        "central_assumptions": {"sfoc_base_g_per_kwh": CENTRAL_SFOC, "hull_fouling": fm.HFF["central"],
                                "weather": fm.WEATHER["central"], "draught_adjustment": "ICCT class mean"},
        "avg_speed_knots_sailed": "sailed track distance / duration (proxy for route distance / ETA)",
        "profile_ratio": "fuel_profile_kg / fuel_avgspeed_kg",
    }, indent=2), encoding="utf-8")

    u = res[res.usable]
    print(f"wrote {OUTPUT}: {len(res):,} voyages, usable {len(u):,}")
    print(u.groupby(["dataset", "vessel_type"]).profile_ratio.describe(percentiles=[.1, .25, .5, .75, .9]).round(3).to_string())
    print("share of points LF-capped (median by type):", u.groupby("vessel_type").profile_share_lf_capped.median().round(3).to_dict())
    print("ME fuel per voyage (t, profile) by type:", (u.groupby("vessel_type").fuel_profile_kg.median() / 1000).round(2).to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
