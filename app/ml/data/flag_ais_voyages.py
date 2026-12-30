"""
Add quality flags to the extracted AIS voyages (no voyage is removed or changed).

Input : app/ml/data/ais_training_voyages_fast.csv   (read only)
        C:/Users/Anushka/VoyageIQ_AIS_Data/training_set.csv (read only; for
        each vessel's listed maximum speed, `vessel_max_speed`)
Output: app/ml/data/ais_voyages_flagged.csv
        app/ml/reports/ais_quality_report.md
        app/ml/reports/ais_quality_summary.json

The output keeps the 15 original columns as the exact original text, in the
original row order, then adds:

  qc_* columns  - the measured values each flag is based on (for review)
  flag columns  - True/False

Flag definitions (thresholds are in THRESHOLDS below and in the report):

  overspeed                 implied speed > the vessel's listed max speed
  severe_overspeed          implied speed > 1.2 x listed max speed
  excessive_track_distance  sailed distance > 3 x straight-line distance
  unusual_duration          |robust z| > 5 of log(duration) within the same
                            directed port pair, only for pairs with >= 10 voyages
  sparse_ais_observations   <= 3 AIS observations in the voyage
  low_average_speed         implied speed < 3 knots
  speed_distance_mismatch   implied speed and mean AIS speed differ by > 50%
                            of the mean AIS speed
  distance_under_1km        sailed distance < 1 km
  klaipeda_harbour_movement start/end ports are 8728 and 8176 (either way)
  needs_review              any of the flags above

"Implied speed" = distance_km / 1.852 / actual_duration_hours (knots).

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\data\\flag_ais_voyages.py
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent
REPORT_DIR = DATA_DIR.parent / "reports"
INPUT_FILE = DATA_DIR / "ais_training_voyages_fast.csv"
SOURCE_FILE = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data\training_set.csv")
OUTPUT_FILE = DATA_DIR / "ais_voyages_flagged.csv"
REPORT_FILE = REPORT_DIR / "ais_quality_report.md"
SUMMARY_FILE = REPORT_DIR / "ais_quality_summary.json"

KM_PER_NAUTICAL_MILE = 1.852
EARTH_RADIUS_KM = 6371.0          # same radius as the extractor's Haversine
MAD_TO_SIGMA = 1.4826              # makes MAD comparable to a standard deviation

THRESHOLDS = {
    "severe_overspeed_factor": 1.2,
    "excessive_track_ratio": 3.0,
    "unusual_duration_robust_z": 5.0,
    "unusual_duration_min_route_voyages": 10,
    "sparse_max_observations": 3,
    "low_average_speed_knots": 3.0,
    "speed_mismatch_fraction": 0.5,
    "short_distance_km": 1.0,
    "klaipeda_port_ids": ["8728", "8176"],
}

FLAG_COLUMNS = [
    "overspeed",
    "severe_overspeed",
    "excessive_track_distance",
    "unusual_duration",
    "sparse_ais_observations",
    "low_average_speed",
    "speed_distance_mismatch",
    "distance_under_1km",
    "klaipeda_harbour_movement",
    "needs_review",
]


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return EARTH_RADIUS_KM * 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))


def load_vessel_max_speed() -> pd.Series:
    """Listed maximum speed (knots) per vessel = max of its non-missing values."""
    src = pd.read_csv(SOURCE_FILE, usecols=["mmsi", "vessel_max_speed"])
    return src.groupby("mmsi")["vessel_max_speed"].max()


def compute(raw: pd.DataFrame, max_speed: pd.Series) -> pd.DataFrame:
    """Return the qc_* measures and flags for the voyages in `raw` (text frame)."""
    mmsi = raw["mmsi"].astype("int64")
    duration = raw["actual_duration_hours"].astype(float)
    distance = raw["distance_km"].astype(float)
    avg_ais = raw["avg_speed_knots"].astype(float)
    obs = raw["ais_observation_count"].astype("int64")
    start_port = raw["start_port"].astype(str)
    end_port = raw["end_port"].astype(str)
    t = THRESHOLDS

    q = pd.DataFrame(index=raw.index)
    q["qc_implied_speed_knots"] = distance / KM_PER_NAUTICAL_MILE / duration
    q["qc_vessel_max_speed_knots"] = mmsi.map(max_speed)
    q["qc_straight_line_km"] = haversine_km(
        raw["start_lat"].astype(float), raw["start_lon"].astype(float),
        raw["end_lat"].astype(float), raw["end_lon"].astype(float))
    q["qc_track_ratio"] = distance / q["qc_straight_line_km"].where(q["qc_straight_line_km"] > 0)

    route = start_port + "->" + end_port
    q["qc_route_voyage_count"] = route.map(route.value_counts())
    log_d = np.log(duration)
    median = log_d.groupby(route).transform("median")
    mad = (log_d - median).abs().groupby(route).transform("median") * MAD_TO_SIGMA
    q["qc_route_duration_robust_z"] = (log_d - median) / mad.where(mad > 0)

    implied = q["qc_implied_speed_knots"]
    vmax = q["qc_vessel_max_speed_knots"]
    # Comparisons with a missing value (NaN) are False: such voyages are not
    # flagged for that check, and the report counts them as "not evaluable".
    f = pd.DataFrame(index=raw.index)
    f["overspeed"] = implied > vmax
    f["severe_overspeed"] = implied > t["severe_overspeed_factor"] * vmax
    f["excessive_track_distance"] = q["qc_track_ratio"] > t["excessive_track_ratio"]
    f["unusual_duration"] = (
        (q["qc_route_voyage_count"] >= t["unusual_duration_min_route_voyages"])
        & (q["qc_route_duration_robust_z"].abs() > t["unusual_duration_robust_z"])
    )
    f["sparse_ais_observations"] = obs <= t["sparse_max_observations"]
    f["low_average_speed"] = implied < t["low_average_speed_knots"]
    f["speed_distance_mismatch"] = (implied - avg_ais).abs() > t["speed_mismatch_fraction"] * avg_ais
    f["distance_under_1km"] = distance < t["short_distance_km"]
    k = set(t["klaipeda_port_ids"])
    f["klaipeda_harbour_movement"] = start_port.isin(k) & end_port.isin(k) & (start_port != end_port)
    f["needs_review"] = f[FLAG_COLUMNS[:-1]].any(axis=1)
    return pd.concat([q, f.astype(bool)], axis=1)


def write_atomic_csv(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_name(path.name + ".tmp")
    df.to_csv(tmp, index=False, lineterminator="\r\n")
    os.replace(tmp, path)


def build_report(out: pd.DataFrame, summary: dict) -> str:
    n = len(out)
    lines = []
    w = lines.append
    w("# AIS voyage quality report")
    w("")
    w(f"Generated {summary['generated_utc']} by `app/ml/data/flag_ais_voyages.py`.")
    w("Input `app/ml/data/ais_training_voyages_fast.csv`; output `app/ml/data/ais_voyages_flagged.csv`.")
    w("No voyage was removed or changed; flags only mark voyages for review.")
    w("")
    w("## Totals")
    w(f"- Voyages: **{n:,}**")
    w(f"- Unique vessels: **{summary['unique_vessels']:,}**")
    w(f"- Period: {summary['period'][0]} to {summary['period'][1]}")
    w(f"- Voyages needing review (any flag): **{summary['needs_review']:,}** ({100*summary['needs_review']/n:.1f}%)")
    w(f"- Clean voyages (no flag): **{summary['clean']:,}** ({100*summary['clean']/n:.1f}%)")
    w("")
    w("## Vessel types")
    w("| AIS type | Meaning | Voyages | % | Vessels | Clean voyages | Median duration (h) | Median distance (km) |")
    w("|---|---|---|---|---|---|---|---|")
    meaning = {"PAS": "Passenger / ferry", "GC": "General cargo", "T": "Tanker",
               "RORO": "Roll-on/roll-off", "CONT": "Container"}
    for vt, r in summary["vessel_types"].items():
        w(f"| {vt} | {meaning.get(vt, '?')} | {r['voyages']:,} | {r['pct']:.1f} | {r['vessels']} | "
          f"{r['clean']:,} | {r['median_duration_h']:.1f} | {r['median_distance_km']:.0f} |")
    w("")
    w("## Flags")
    w("| Flag | Exact rule | Voyages | % |")
    w("|---|---|---|---|")
    t = THRESHOLDS
    rules = {
        "overspeed": "implied speed > vessel's listed `vessel_max_speed`",
        "severe_overspeed": f"implied speed > {t['severe_overspeed_factor']} x listed max speed",
        "excessive_track_distance": f"distance_km / straight-line km > {t['excessive_track_ratio']}",
        "unusual_duration": f"|robust z| of log(duration) > {t['unusual_duration_robust_z']} within the same directed port pair (pairs with >= {t['unusual_duration_min_route_voyages']} voyages)",
        "sparse_ais_observations": f"ais_observation_count <= {t['sparse_max_observations']}",
        "low_average_speed": f"implied speed < {t['low_average_speed_knots']} kn",
        "speed_distance_mismatch": f"abs(implied speed - avg_speed_knots) > {t['speed_mismatch_fraction']} x avg_speed_knots",
        "distance_under_1km": f"distance_km < {t['short_distance_km']}",
        "klaipeda_harbour_movement": "start/end ports are 8728 and 8176, either direction",
        "needs_review": "any of the flags above",
    }
    for flag in FLAG_COLUMNS:
        c = summary["flag_counts"][flag]
        w(f"| `{flag}` | {rules[flag]} | {c:,} | {100*c/n:.1f} |")
    w("")
    w("Implied speed = `distance_km / 1.852 / actual_duration_hours` (knots). "
      "Robust z = (log duration - route median) / (1.4826 x median absolute deviation).")
    w("")
    w("### Voyages that some checks could not evaluate")
    for k, v in summary["not_evaluable"].items():
        w(f"- {k}: {v:,}")
    w("")
    w("### How many flags each voyage has")
    w("| Flags | Voyages |")
    w("|---|---|")
    for k, v in summary["flags_per_voyage"].items():
        w(f"| {k} | {v:,} |")
    w("")
    w("## Possible filtering rules (counts remaining, nothing is deleted)")
    w("| Rule | Voyages kept | Vessels kept | Voyages excluded |")
    w("|---|---|---|---|")
    for name, r in summary["filter_scenarios"].items():
        w(f"| {name} | {r['kept']:,} | {r['vessels']:,} | {r['excluded']:,} |")
    w("")
    w("Voyages kept per vessel type under each rule:")
    w("")
    types = list(summary["vessel_types"].keys())
    w("| Rule | " + " | ".join(types) + " |")
    w("|---|" + "---|" * len(types))
    for name, r in summary["filter_scenarios"].items():
        w(f"| {name} | " + " | ".join(f"{r['by_type'].get(x, 0):,}" for x in types) + " |")
    w("")
    w("## Notable anomalies")
    for line in summary["anomalies"]:
        w(f"- {line}")
    w("")
    w("## Threshold justification")
    for line in summary["justification"]:
        w(f"- {line}")
    w("")
    w("## Limitations")
    for line in summary["limitations"]:
        w(f"- {line}")
    w("")
    return "\n".join(lines)


def main() -> int:
    if OUTPUT_FILE.resolve() == INPUT_FILE.resolve():
        raise SystemExit("Output must not be the input file.")
    raw = pd.read_csv(INPUT_FILE, dtype=str, keep_default_na=False)
    n = len(raw)
    max_speed = load_vessel_max_speed()
    qc = compute(raw, max_speed)
    out = pd.concat([raw, qc], axis=1)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    write_atomic_csv(out, OUTPUT_FILE)

    # ---------------- summary numbers ----------------
    f = qc[FLAG_COLUMNS]
    vt = raw["vessel_type"]
    clean = ~f["needs_review"]
    mmsi = raw["mmsi"]
    dur = raw["actual_duration_hours"].astype(float)
    dist = raw["distance_km"].astype(float)

    vessel_types = {}
    for t_ in vt.value_counts().index:
        m = vt == t_
        vessel_types[t_] = {
            "voyages": int(m.sum()), "pct": 100 * m.sum() / n,
            "vessels": int(mmsi[m].nunique()), "clean": int((m & clean).sum()),
            "median_duration_h": float(dur[m].median()),
            "median_distance_km": float(dist[m].median()),
        }

    def scenario(excluded_mask):
        keep = ~excluded_mask
        return {"kept": int(keep.sum()), "vessels": int(mmsi[keep].nunique()),
                "excluded": int(excluded_mask.sum()),
                "by_type": {k: int(v) for k, v in vt[keep].value_counts().items()}}

    base = f["sparse_ais_observations"] | f["severe_overspeed"] | f["klaipeda_harbour_movement"]
    scenarios = {
        "A. Keep everything": scenario(pd.Series(False, index=raw.index)),
        "B. Exclude Klaipeda harbour movements": scenario(f["klaipeda_harbour_movement"]),
        "C. Exclude sparse + severe overspeed + Klaipeda": scenario(base),
        "D. C + distance < 1 km + speed/distance mismatch": scenario(
            base | f["distance_under_1km"] | f["speed_distance_mismatch"]),
        "E. D + excessive track distance": scenario(
            base | f["distance_under_1km"] | f["speed_distance_mismatch"] | f["excessive_track_distance"]),
        "F. Clean only (exclude any flag)": scenario(f["needs_review"]),
    }

    imp = qc["qc_implied_speed_knots"]
    top = out.loc[imp.idxmax()]
    longest = out.loc[dur.idxmax()]
    kl = f["klaipeda_harbour_movement"]
    unreliable_vmax = (raw.assign(v=qc["qc_vessel_max_speed_knots"])
                       .groupby("mmsi").apply(lambda d: d["v"].iloc[0] < d["avg_speed_knots"].astype(float).median(),
                                              include_groups=False))
    unreliable_vmax = set(unreliable_vmax[unreliable_vmax].index)
    over_from_unreliable = int((f["overspeed"] & mmsi.isin(unreliable_vmax)).sum())
    other_short = raw.loc[f["distance_under_1km"] & ~kl].groupby(["start_port", "end_port"]).size()

    summary = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "voyages": n,
        "unique_vessels": int(mmsi.nunique()),
        "period": [raw["atd"].min(), raw["ata"].max()],
        "vessel_types": vessel_types,
        "flag_counts": {c: int(f[c].sum()) for c in FLAG_COLUMNS},
        "needs_review": int(f["needs_review"].sum()),
        "clean": int(clean.sum()),
        "flags_per_voyage": {str(k): int(v) for k, v in
                             f[FLAG_COLUMNS[:-1]].sum(axis=1).value_counts().sort_index().items()},
        "not_evaluable": {
            "overspeed checks (vessel has no listed max speed)": int(qc["qc_vessel_max_speed_knots"].isna().sum()),
            "unusual_duration (port pair has < 10 voyages)": int((qc["qc_route_voyage_count"] < 10).sum()),
            "unusual_duration (route has zero spread, MAD = 0)": int(((qc["qc_route_voyage_count"] >= 10) & qc["qc_route_duration_robust_z"].isna()).sum()),
        },
        "filter_scenarios": scenarios,
        "thresholds": THRESHOLDS,
        "anomalies": [
            f"Fastest implied speed: {imp.max():.0f} kn (MMSI {top['mmsi']}, voyage {top['voyage_id']}, "
            f"{float(top['distance_km']):.0f} km in {float(top['actual_duration_hours']):.2f} h from only "
            f"{top['ais_observation_count']} observations). This is an AIS position jump, not a real voyage.",
            f"Longest voyage: {float(longest['actual_duration_hours']):.0f} h, {float(longest['distance_km']):.0f} km "
            f"sailed between ports {float(qc.loc[dur.idxmax(), 'qc_straight_line_km']):.0f} km apart "
            f"(MMSI {longest['mmsi']}, voyage {longest['voyage_id']}). No AIS gap over 2 h, so the extraction "
            f"rules accepted it; it is probably several legs or long waiting.",
            f"Klaipeda ports 8728/8176: {int(kl.sum())} voyages, median {dist[kl].median():.2f} km and "
            f"{dur[kl].median():.2f} h. These are moves inside one harbour, not port-to-port voyages.",
            "Other port pairs with voyages under 1 km: "
            + (", ".join(f"{a}->{b} ({c})" for (a, b), c in other_short.items()) or "none") + ".",
            f"{len(unreliable_vmax)} vessels have a listed max speed below their own median voyage speed, so "
            f"their listing is probably wrong; {over_from_unreliable} of the {int(f['overspeed'].sum())} "
            f"overspeed flags come from these vessels.",
        ],
        "justification": [
            "Overspeed uses each vessel's own listed top speed from the source data instead of a guessed "
            "fixed limit. A ship cannot average faster than its top speed over a whole voyage; small "
            "excesses can come from favourable currents or an inaccurate listing.",
            "Severe overspeed allows a 20% margin above the listed top speed. Baltic surface currents are "
            "weak compared with ship speeds, so going more than 20% faster than the listed maximum is "
            "very unlikely to be real and points to position jumps or a wrong listing. 1.2 is a judgement "
            "call, documented so it can be changed.",
            "Excessive track distance: a ship rarely sails more than 3 times the straight-line distance "
            "between two ports. In this data the median ratio is 1.11 and the 99th percentile is about "
            "2.7, so > 3 picks out the most extreme ~1% (waiting areas, loitering, chained legs).",
            "Unusual duration compares a voyage only with other voyages on the same directed port pair, "
            "because a normal duration depends on the route. A log scale is used because durations are "
            "skewed; median and MAD are used because they are not distorted by the outliers being "
            "searched for. |z| > 5 is far outside normal variation, so only extreme cases are flagged.",
            "Sparse observations: with 3 or fewer AIS positions the track is at most two straight lines, "
            "so the sailed distance cannot be trusted.",
            "Low average speed: merchant ships and ferries normally transit at about 10-20 kn (median "
            "here 11.8 kn). Under 3 kn for a whole voyage means the ship was mostly stopped or manoeuvring, "
            "which is about the slowest 1% of voyages.",
            "Speed/distance mismatch compares two independent measurements of the same thing: speed "
            "from distance and time, and the ships' own reported speeds. A disagreement of more than half "
            "suggests position jumps or bad speed readings.",
            "Distance under 1 km cannot be a voyage between two different ports.",
            "Klaipeda harbour movement uses the two port IDs identified during validation (neighbouring "
            "grid cells at about 55.65 N, 21.15 E). The IDs are kept unchanged.",
        ],
        "limitations": [
            "Thresholds are documented judgement calls, not industry standards. The qc_* columns allow "
            "them to be changed without re-running the extraction.",
            "vessel_max_speed is a static listing per vessel. It is missing for some vessels, and for a "
            "few it is clearly wrong (for example 1.0 kn for a container ship).",
            "Unusual duration is only checked on port pairs with at least 10 voyages.",
            "Distance is the AIS track from the first position outside the departure port to the first "
            "slow position inside the arrival port. It is not a berth-to-berth distance.",
            "These flags only find bad data. A voyage with no flags can still include waiting time, "
            "weather delays or ice, which are real and should not be removed automatically.",
        ],
    }
    SUMMARY_FILE.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    REPORT_FILE.write_text(build_report(out, summary), encoding="utf-8")

    print(f"Wrote {OUTPUT_FILE} ({n:,} rows, {out.shape[1]} columns)")
    print(f"Wrote {REPORT_FILE}")
    print(f"Wrote {SUMMARY_FILE}")
    print(f"Needs review: {summary['needs_review']:,}   clean: {summary['clean']:,}")
    for c in FLAG_COLUMNS:
        print(f"  {c:28s} {summary['flag_counts'][c]:>6,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
