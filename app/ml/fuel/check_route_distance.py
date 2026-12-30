"""
Read-only check: VoyageIQ router distance vs AIS sailed distance, and its effect
on the engineering fuel estimate.

Why: the fuel estimate uses average speed = route distance / ETA, and main-engine
fuel grows roughly with the cube of speed. The speed-profile factor was calibrated
with the AIS *sailed* distance, while /route/eta uses the *router* distance.

What it does (nothing in the project is modified; the router is only called):
  1. Takes all usable 2019 ETA validation voyages and a stratified sample of
     2017-18 training voyages (200 per vessel type, random_state=42).
  2. Routes each voyage's AIS start/end point with the existing routing service,
     exactly as /route/eta does (refinement_level=1).
  3. Records every failed route with the router's own reason (none is dropped).
  4. Compares router km, AIS sailed km and straight-line km by vessel type.
  5. For found routes with power and max speed: main-engine fuel with the central
     assumptions and calibrated k, at the real voyage duration, once with the
     sailed distance and once with the router distance, both compared with the
     AIS-speed-profile reference (fuel_reference_voyages_v1.csv).

The reference is the same engineering method applied to the real AIS speed
profile. It is NOT measured fuel: no measured fuel data exists in the project.
No correction factor is derived or applied here.

Outputs:
  app/ml/reports/fuel_route_distance_check.json   (summary + every failed route)
  app/ml/reports/fuel_route_distance_check_tables.md

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\fuel\\check_route_distance.py
"""

from __future__ import annotations

import json
import logging
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.fuel import fuel_method as fm  # noqa: E402
from app.ml.fuel.build_fuel_reference_dataset import CENTRAL_SFOC, central_daf  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
REPORTS = ROOT / "app" / "ml" / "reports"
CONFIG = ROOT / "app" / "ml" / "models" / "fuel_v1" / "fuel_estimator_config.json"
OUT_JSON = REPORTS / "fuel_route_distance_check.json"
OUT_MD = REPORTS / "fuel_route_distance_check_tables.md"
SAMPLE_PER_TYPE = 200
SEED = 42
REFINEMENT_LEVEL = 1          # the /route/eta default
AIS_TO_API = {"CONT": "container", "GC": "general_cargo", "PAS": "passenger", "RORO": "ro_ro", "T": "oil_tanker"}
COLS = ["dataset", "key", "mmsi", "vessel_type", "start_port", "end_port", "start_lat", "start_lon", "end_lat",
        "end_lon", "sailed_distance_km", "straight_line_km", "actual_duration_hours", "power_kw",
        "vessel_max_speed_knots"]


def haversine_km(lon1, lat1, lon2, lat2) -> float:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def voyages() -> pd.DataFrame:
    va = pd.read_csv(DATA / "eta_validation_dataset_v1.csv")
    va = va[va.usable]
    va = va.assign(dataset="validation_2019", key=va.mmsi.astype(str) + "_" + va.voyage.astype(str))
    tr = pd.read_csv(DATA / "eta_training_dataset_v1.csv")
    tr = tr[tr.include_in_training]
    tr = pd.concat([g.sample(n=min(SAMPLE_PER_TYPE, len(g)), random_state=SEED) for _, g in tr.groupby("vessel_type")])
    tr = tr.assign(dataset="training_2017_2018_sample", key=tr.voyage_id.astype(str))
    df = pd.concat([va[COLS], tr[COLS]], ignore_index=True)
    # Port ids are integers in one file and text in the other: unify so a port is counted once.
    df[["start_port", "end_port"]] = df[["start_port", "end_port"]].astype(str)
    return df


def route_all(df: pd.DataFrame) -> pd.DataFrame:
    from app.services.routing_service import routing_service   # read-only use of the existing router
    rows = []
    for i, r in enumerate(df.itertuples(index=False)):
        t = time.time()
        try:
            res = routing_service.calculate_route((r.start_lon, r.start_lat), (r.end_lon, r.end_lat),
                                                  refinement_level=REFINEMENT_LEVEL)
            c = res.get("coordinates") or []
            found = bool(res["route_found"])
            rows.append(dict(route_found=found, router_km=res["total_distance_km"] if found else None,
                             error_detail=res.get("error_detail"), router_warnings=" | ".join(res.get("warnings") or []),
                             n_points=len(c), snap_origin_km=haversine_km(r.start_lon, r.start_lat, *c[0]) if c else None,
                             snap_dest_km=haversine_km(r.end_lon, r.end_lat, *c[-1]) if c else None, exception=None,
                             seconds=time.time() - t))
        except Exception as exc:  # noqa: BLE001 - recorded, never dropped
            rows.append(dict(route_found=False, router_km=None, error_detail=None, router_warnings="", n_points=0,
                             snap_origin_km=None, snap_dest_km=None, exception=f"{type(exc).__name__}: {exc}",
                             seconds=time.time() - t))
        if i % 200 == 0:
            print(f"routed {i}/{len(df)}", flush=True)
    return pd.concat([df.reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def stats(s: pd.Series) -> dict:
    s = s.dropna()
    return {"n": int(len(s)), "median": float(s.median()), "mean": float(s.mean()), "p10": float(s.quantile(.1)),
            "p25": float(s.quantile(.25)), "p75": float(s.quantile(.75)), "p90": float(s.quantile(.9))}


def by_type(df: pd.DataFrame, col: str) -> dict:
    out = {t: stats(g[col]) for t, g in df.groupby("vessel_type")}
    out["ALL"] = stats(df[col])
    return out


def fuel_effect(ok: pd.DataFrame) -> pd.DataFrame:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    f = ok[ok.power_kw.notna() & ok.vessel_max_speed_knots.notna()].copy()

    def me(km, r):
        h = r.actual_duration_hours
        k = cfg["profile_factor"][AIS_TO_API[r.vessel_type]]["median"]
        return k * fm.me_fuel_average_speed_kg(h, km / fm.KM_PER_NM / h, r.power_kw, r.vessel_max_speed_knots,
                                               CENTRAL_SFOC, fm.HFF["central"], fm.WEATHER["central"],
                                               central_daf(r.vessel_type))

    f["fuel_sailed_kg"] = [me(r.sailed_distance_km, r) for r in f.itertuples()]
    f["fuel_router_kg"] = [me(r.router_km, r) for r in f.itertuples()]
    ref = pd.read_csv(DATA / "fuel_reference_voyages_v1.csv",
                      usecols=["dataset", "voyage_id", "mmsi", "voyage", "fuel_profile_kg", "usable"])
    ref["key"] = np.where(ref.dataset == "training_2017_2018", ref.voyage_id.astype("Int64").astype(str),
                          ref.mmsi.astype(str) + "_" + ref.voyage.astype("Int64").astype(str))
    f = f.merge(ref[ref.usable][["key", "fuel_profile_kg"]], on="key", how="left")
    f["err_sailed"] = f.fuel_sailed_kg / f.fuel_profile_kg - 1
    f["err_router"] = f.fuel_router_kg / f.fuel_profile_kg - 1
    f["shape"] = np.where(f.n_points == 2, "straight_2_point", "multi_segment")
    return f


def fuel_table(f: pd.DataFrame, by: str) -> dict:
    out = {}
    for name, g in list(f.groupby(by)) + [("ALL", f)]:
        m = g[g.fuel_profile_kg.notna()]
        out[str(name)] = {"n": int(len(g)), "n_matched_reference": int(len(m)),
                          "router_over_sailed_median": float((g.router_km / g.sailed_distance_km).median()),
                          "fuel_router_over_sailed_median": float((g.fuel_router_kg / g.fuel_sailed_kg).median()),
                          "bias_sailed_median": float(m.err_sailed.median()),
                          "bias_router_median": float(m.err_router.median()),
                          "mdape_sailed": float(m.err_sailed.abs().median()),
                          "mdape_router": float(m.err_router.abs().median())}
    return out


def failing_endpoints(d: pd.DataFrame, top: int = 12) -> list[dict]:
    fl = d[~d.route_found]
    origin = fl[fl.error_detail.str.startswith("Origin", na=False)][["start_port", "start_lat", "start_lon"]]
    dest = fl[fl.error_detail.str.startswith("Destination", na=False)][["end_port", "end_lat", "end_lon"]]
    side = pd.concat([origin.set_axis(["port", "lat", "lon"], axis=1), dest.set_axis(["port", "lat", "lon"], axis=1)])
    g = side.groupby("port").agg(failures=("lat", "size"), lat=("lat", "median"), lon=("lon", "median"))
    g = g.sort_values("failures", ascending=False).head(top).reset_index()
    return [{"port_id": str(r.port), "failures": int(r.failures), "lat": round(float(r.lat), 3),
             "lon": round(float(r.lon), 3)} for r in g.itertuples()]


def md_table(rows: dict, cols: list[tuple[str, str, str]], first: str) -> str:
    head = "| " + first + " | " + " | ".join(c[1] for c in cols) + " |"
    sep = "|" + "---|" * (len(cols) + 1)
    lines = [head, sep]
    for name, v in rows.items():
        lines.append(f"| {name} | " + " | ".join(format(v[c[0]], c[2]) for c in cols) + " |")
    return "\n".join(lines)


def main() -> int:
    logging.disable(logging.CRITICAL)
    df = voyages()
    print(f"voyages to route: {len(df)}", flush=True)
    d = route_all(df)
    ok = d[d.route_found].copy()
    ok["router_over_sailed"] = ok.router_km / ok.sailed_distance_km
    ok["router_over_straight"] = ok.router_km / ok.straight_line_km
    ok["sailed_over_straight"] = ok.sailed_distance_km / ok.straight_line_km
    f = fuel_effect(ok)

    reasons = d[~d.route_found].error_detail.fillna(d.exception).fillna("unknown").value_counts()
    failed = d[~d.route_found][["dataset", "key", "mmsi", "vessel_type", "start_port", "end_port", "start_lat",
                                "start_lon", "end_lat", "end_lon", "straight_line_km", "error_detail", "exception"]]
    success = {t: {"routed": int(len(g)), "found": int(g.route_found.sum()),
                   "pct_found": round(100 * float(g.route_found.mean()), 1)} for t, g in d.groupby("vessel_type")}
    success["ALL"] = {"routed": int(len(d)), "found": int(d.route_found.sum()),
                      "pct_found": round(100 * float(d.route_found.mean()), 1)}
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "purpose": "Read-only comparison of router distance with AIS sailed distance and its effect on the "
                   "engineering fuel estimate. No correction factor is derived or applied.",
        "reference_note": "Fuel errors are against the engineering method applied to real AIS speed profiles "
                          "(fuel_reference_voyages_v1.csv), not against measured fuel consumption.",
        "method": {"sample": f"all usable 2019 validation voyages + {SAMPLE_PER_TYPE} per vessel type from the "
                             f"2017-18 training set (random_state={SEED})",
                   "router": f"app.services.routing_service.calculate_route, refinement_level={REFINEMENT_LEVEL}",
                   "fuel": "main engine, central assumptions (SFOC 200 g/kWh, HFF 1.07, weather 1.125, ICCT DAF), "
                           "calibrated median k per type, real voyage duration; only the distance differs"},
        "counts": {"voyages_routed": int(len(d)), "by_dataset": {k: {"routed": int(len(g)), "found": int(g.route_found.sum())}
                                                                 for k, g in d.groupby("dataset")},
                   "routes_found": int(len(ok)), "found_with_power_and_max_speed": int(len(f)),
                   "matched_to_fuel_reference": int(f.fuel_profile_kg.notna().sum()),
                   "single_straight_segment_routes": int((ok.n_points == 2).sum()),
                   "router_seconds_total": round(float(d.seconds.sum()), 1)},
        "routing_success_by_type": success,
        "failure_reasons": {k: int(v) for k, v in reasons.items()},
        "most_frequent_failing_endpoints": failing_endpoints(d),
        "router_over_sailed_by_type": by_type(ok, "router_over_sailed"),
        "router_over_sailed_by_dataset": {k: stats(g.router_over_sailed) for k, g in ok.groupby("dataset")},
        "router_over_straight_by_type": by_type(ok, "router_over_straight"),
        "sailed_over_straight_by_type": by_type(ok, "sailed_over_straight"),
        "fuel_effect_by_type": fuel_table(f, "vessel_type"),
        "fuel_effect_by_route_shape": fuel_table(f, "shape"),
        "failed_routes": json.loads(failed.to_json(orient="records")),
    }
    OUT_JSON.write_text(json.dumps(result, indent=1), encoding="utf-8")

    pct = [("n", "n", "d"), ("median", "median", ".3f"), ("mean", "mean", ".3f"), ("p75", "p75", ".3f"),
           ("p90", "p90", ".3f")]
    fuel_cols = [("n_matched_reference", "n", "d"), ("router_over_sailed_median", "router/sailed km", ".3f"),
                 ("bias_sailed_median", "bias, sailed km", "+.1%"), ("bias_router_median", "bias, router km", "+.1%"),
                 ("mdape_sailed", "MdAPE, sailed km", ".1%"), ("mdape_router", "MdAPE, router km", ".1%")]
    md = [
        "# Router distance vs AIS sailed distance (generated by check_route_distance.py)",
        "",
        f"Generated {result['generated_at']}. Read-only: the router is only called. Fuel errors are against "
        "the engineering method on real AIS speed profiles, **not measured fuel**. No correction is applied.",
        "",
        f"Voyages routed: {len(d)}; found: {len(ok)}; with power and max speed: {len(f)}; matched to the fuel "
        f"reference: {result['counts']['matched_to_fuel_reference']}; single straight segment: "
        f"{result['counts']['single_straight_segment_routes']}.",
        "",
        "## Routing success",
        "",
        md_table(success, [("routed", "routed", "d"), ("found", "found", "d"), ("pct_found", "% found", ".1f")], "type"),
        "",
        "## Failure reasons (router's own message; every failed route is listed in the JSON)",
        "",
        "| reason | count |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in result["failure_reasons"].items()],
        "",
        "## Most frequent failing endpoints",
        "",
        "| port id | failures | lat | lon |", "|---|---|---|---|",
        *[f"| {e['port_id']} | {e['failures']} | {e['lat']} | {e['lon']} |" for e in result["most_frequent_failing_endpoints"]],
        "",
        "## Router km / AIS sailed km",
        "",
        md_table(result["router_over_sailed_by_type"], pct, "type"),
        "",
        md_table(result["router_over_sailed_by_dataset"], pct, "dataset"),
        "",
        "## Router km / straight-line km",
        "",
        md_table(result["router_over_straight_by_type"], pct, "type"),
        "",
        "## AIS sailed km / straight-line km (found routes)",
        "",
        md_table(result["sailed_over_straight_by_type"], pct, "type"),
        "",
        "## Fuel effect (median bias vs AIS-profile reference; same duration, only distance differs)",
        "",
        md_table(result["fuel_effect_by_type"], fuel_cols, "type"),
        "",
        md_table(result["fuel_effect_by_route_shape"], fuel_cols, "route shape"),
        "",
    ]
    OUT_MD.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {OUT_JSON.relative_to(ROOT)} and {OUT_MD.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
