"""
Measure how suitable the flagged AIS voyages are for VoyageIQ ETA modelling.

Read only: uses ais_voyages_flagged.csv, the source AIS file (vessel
attributes) and the routing engine as-is (routing_service.calculate_route).
No model is trained. Writes app/ml/reports/ais_eta_suitability_data.json.

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\data\\assess_ais_eta_suitability.py
"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "app" / "ml" / "data"
OUT = ROOT / "app" / "ml" / "reports" / "ais_eta_suitability_data.json"
SOURCE = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data\training_set.csv")
API_DEFAULT_SPEED = {"container": 18.0, "bulk_cargo": 12.0, "oil_tanker": 13.0}
ROUTE_SAMPLE = 300
SEED = 42


def pct(x):
    return round(100 * float(x), 1)


def main() -> int:
    v = pd.read_csv(DATA / "ais_voyages_flagged.csv")
    clean = v[~v["needs_review"]].copy()
    res: dict = {"voyages": len(v), "clean_voyages": len(clean)}

    # ---- 1. vessel types and attributes ---------------------------------
    src = pd.read_csv(SOURCE, usecols=["mmsi", "vessel_type", "dwt", "draft", "power",
                                       "breadth", "vessel_max_speed", "iceclass"],
                      dtype={"iceclass": str})
    per = src.groupby("mmsi").agg(vessel_type=("vessel_type", "first"), dwt=("dwt", "max"),
                                  draft=("draft", "max"), power=("power", "max"),
                                  breadth=("breadth", "max"), vmax=("vessel_max_speed", "max"),
                                  iceclass=("iceclass", "first"))
    per = per[per.index.isin(v["mmsi"])]
    res["vessel_attributes"] = {
        "missing_per_vessel": {k: int(x) for k, x in per.isna().sum().items()},
        "dwt_by_type": per.groupby("vessel_type")["dwt"].describe()[["count", "min", "50%", "max"]].round(0).to_dict("index"),
        "attributes_static_per_vessel": True,
    }

    # ---- 2. representativeness ------------------------------------------
    d = clean["distance_km"]
    s = clean["qc_straight_line_km"]
    res["distance_km_quantiles"] = d.quantile([.5, .9, .99, 1]).round(0).to_dict()
    res["share_distance_over"] = {str(k): pct((d > k).mean()) for k in (500, 1000, 2000, 5000)}
    res["share_straight_line_under_400km"] = pct((s < 400).mean())
    res["bounding_box"] = {"lat": [float(v[["start_lat", "end_lat"]].min().min()), float(v[["start_lat", "end_lat"]].max().max())],
                           "lon": [float(v[["start_lon", "end_lon"]].min().min()), float(v[["start_lon", "end_lon"]].max().max())]}
    month = pd.to_datetime(clean["atd"]).dt.month
    winter = month.isin([11, 12, 1, 2, 3, 4])
    res["season"] = {
        "winter_nov_apr_voyages": int(winter.sum()), "summer_may_oct_voyages": int((~winter).sum()),
        "median_implied_kn_winter": round(float(clean.loc[winter, "qc_implied_speed_knots"].median()), 2),
        "median_implied_kn_summer": round(float(clean.loc[~winter, "qc_implied_speed_knots"].median()), 2),
    }
    res["implied_speed_by_type_kn"] = clean.groupby("vessel_type")["qc_implied_speed_knots"].quantile([.1, .5, .9]).unstack().round(1).to_dict("index")

    # ---- 3. sailed vs planned distance (routing engine as-is) -------------
    logging.disable(logging.CRITICAL)
    from app.geo.data_loader import data_loader
    from app.geo.spatial_index import spatial_index
    from app.routing.global_graph import global_graph
    from app.services.routing_service import routing_service
    data_loader.load(); spatial_index.initialize(); global_graph.load_or_build()

    sample = clean.sample(n=ROUTE_SAMPLE, random_state=SEED)
    rows = []
    t0 = time.time()
    for _, r in sample.iterrows():
        o, dst = (float(r.start_lon), float(r.start_lat)), (float(r.end_lon), float(r.end_lat))
        try:
            out = routing_service.calculate_route(o, dst, refinement_level=1)
            found, km, n_pts = out["route_found"], out["total_distance_km"], len(out["coordinates"])
            err = out.get("error_detail")
        except Exception as e:  # report, do not hide
            found, km, n_pts, err = False, 0.0, 0, f"exception: {type(e).__name__}: {e}"
        rows.append({"distance_km": r.distance_km, "straight_km": r.qc_straight_line_km,
                     "found": found, "planned_km": km, "points": n_pts, "error": err})
    rt = pd.DataFrame(rows)
    ok = rt[rt.found]
    ratio = ok.distance_km / ok.planned_km
    res["routing_comparison"] = {
        "sample_size": ROUTE_SAMPLE, "seconds": round(time.time() - t0, 1),
        "route_found": int(rt.found.sum()), "route_found_pct": pct(rt.found.mean()),
        "failure_reasons": rt.loc[~rt.found, "error"].str.slice(0, 90).value_counts().to_dict(),
        "found_as_direct_two_point_line": int((ok.points == 2).sum()),
        "sailed_over_planned_ratio_quantiles": ratio.quantile([.1, .25, .5, .75, .9]).round(3).to_dict() if len(ok) else {},
        "found_pct_by_straight_line_km": {
            str(k): f"{100 * g.found.mean():.1f}% of {len(g)}"
            for k, g in rt.groupby(pd.cut(rt.straight_km, [0, 100, 200, 400, 800, 3000]), observed=True)
        },
    }

    # ---- 4. what the current baseline would give (no model) ---------------
    # Only types with an obvious API counterpart; this evaluates the existing
    # formula on AIS durations, it does not fit anything.
    m = {"CONT": "container", "T": "oil_tanker"}
    b = clean[clean.vessel_type.isin(m)].copy()
    b["baseline_h"] = b.distance_km / 1.852 / b.vessel_type.map(m).map(API_DEFAULT_SPEED)
    err = (b.baseline_h - b.actual_duration_hours) / b.actual_duration_hours
    res["baseline_formula_on_ais"] = {
        t_: {"voyages": int((b.vessel_type == t_).sum()),
             "median_pct_error": pct(err[b.vessel_type == t_].median()),
             "median_abs_pct_error": pct(err[b.vessel_type == t_].abs().median())}
        for t_ in m
    }

    # ---- 5. leakage --------------------------------------------------------
    rebuilt = clean.distance_km / 1.852 / clean.avg_speed_knots
    res["leakage_avg_speed"] = {
        "median_abs_pct_error_of_distance_over_avg_speed": pct(((rebuilt - clean.actual_duration_hours).abs() / clean.actual_duration_hours).median()),
        "share_within_10pct": pct((((rebuilt - clean.actual_duration_hours).abs() / clean.actual_duration_hours) < 0.10).mean()),
    }
    per_vessel = clean.groupby("mmsi").size().sort_values(ascending=False)
    res["vessel_concentration"] = {
        "vessels": int(per_vessel.size),
        "top10_share_pct": pct(per_vessel.head(10).sum() / len(clean)),
        "top50_share_pct": pct(per_vessel.head(50).sum() / len(clean)),
        "median_voyages_per_vessel": float(per_vessel.median()),
        "max_voyages_one_vessel": int(per_vessel.iloc[0]),
    }
    route = clean.start_port.astype(str) + "->" + clean.end_port.astype(str)
    rng = np.random.default_rng(SEED)
    vessels = clean.mmsi.unique()
    test_v = set(rng.choice(vessels, size=int(0.2 * len(vessels)), replace=False))
    is_test = clean.mmsi.isin(test_v)
    rand_test = pd.Series(rng.random(len(clean)) < 0.2, index=clean.index)
    res["split_illustration"] = {
        "random_voyage_split_test_voyages_whose_vessel_is_also_in_train_pct":
            pct(clean.loc[rand_test, "mmsi"].isin(set(clean.loc[~rand_test, "mmsi"])).mean()),
        "vessel_split_test_voyages_whose_vessel_is_in_train_pct":
            pct(clean.loc[is_test, "mmsi"].isin(set(clean.loc[~is_test, "mmsi"])).mean()),
        "vessel_split_test_voyages_whose_port_pair_is_in_train_pct":
            pct(route[is_test].isin(set(route[~is_test])).mean()),
        "vessel_split_test_share_pct": pct(is_test.mean()),
    }
    res["time_range"] = [clean.atd.min(), clean.ata.max()]

    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(json.dumps(res, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
