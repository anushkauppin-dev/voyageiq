"""
Independently verify ais_voyages_flagged.csv (read only).

This script does not import flag_ais_voyages.py. It recomputes every measure
and flag with separately written plain-Python code and checks that:
  1. the flagged file has exactly as many rows as the extracted voyages
  2. the 15 original columns are identical text, in the same row order
  3. every flag column contains only True / False
  4. every flag matches an independent recalculation
  5. every count in ais_quality_summary.json matches a recount

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\data\\verify_ais_flagged.py
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent
RAW = DATA / "ais_training_voyages_fast.csv"
FLAGGED = DATA / "ais_voyages_flagged.csv"
SUMMARY = DATA.parent / "reports" / "ais_quality_summary.json"
SOURCE = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data\training_set.csv")

FLAGS = ["overspeed", "severe_overspeed", "excessive_track_distance", "unusual_duration",
         "sparse_ais_observations", "low_average_speed", "speed_distance_mismatch",
         "distance_under_1km", "klaipeda_harbour_movement", "needs_review"]

failures: list[str] = []


def check(ok: bool, message: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + message)
    if not ok:
        failures.append(message)


def read_rows(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return reader.fieldnames, list(reader)


def great_circle_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def main() -> int:
    raw_cols, raw = read_rows(RAW)
    flag_cols, flagged = read_rows(FLAGGED)

    # 1-2. rows and original columns
    check(len(flagged) == len(raw) == 18902, f"row count: flagged {len(flagged):,}, extracted {len(raw):,} (expected 18,902)")
    check(flag_cols[:len(raw_cols)] == raw_cols, "the first 15 columns have the original names and order")
    changed = sum(1 for a, b in zip(raw, flagged) for c in raw_cols if a[c] != b[c])
    check(changed == 0, f"original values identical as text in the same row order ({changed} differing cells)")
    check(all(f in flag_cols for f in FLAGS), "all 10 flag columns present")

    # 3. Boolean values
    bad = sum(1 for r in flagged for f in FLAGS if r[f] not in ("True", "False"))
    check(bad == 0, f"flag cells are only True/False ({bad} invalid)")
    fl = [{f: r[f] == "True" for f in FLAGS} for r in flagged]

    # 4. independent recalculation
    vmax: dict[int, float] = {}
    for chunk in pd.read_csv(SOURCE, usecols=["mmsi", "vessel_max_speed"], chunksize=1_000_000):
        for m, s in chunk.dropna(subset=["vessel_max_speed"]).groupby("mmsi")["vessel_max_speed"].max().items():
            vmax[int(m)] = max(s, vmax.get(int(m), -math.inf))

    routes = defaultdict(list)
    for i, r in enumerate(raw):
        routes[(r["start_port"], r["end_port"])].append(i)
    robust_z = [None] * len(raw)
    for idx in routes.values():
        if len(idx) < 10:
            continue
        logs = [math.log(float(raw[i]["actual_duration_hours"])) for i in idx]
        med = statistics.median(logs)
        mad = statistics.median(abs(x - med) for x in logs) * 1.4826
        if mad > 0:
            for i, x in zip(idx, logs):
                robust_z[i] = (x - med) / mad

    mismatches = defaultdict(int)
    for i, r in enumerate(raw):
        dist = float(r["distance_km"]); dur = float(r["actual_duration_hours"])
        ais = float(r["avg_speed_knots"]); obs = int(r["ais_observation_count"])
        implied = dist / 1.852 / dur
        vm = vmax.get(int(r["mmsi"]))
        straight = great_circle_km(float(r["start_lat"]), float(r["start_lon"]),
                                   float(r["end_lat"]), float(r["end_lon"]))
        exp = {
            "overspeed": vm is not None and implied > vm,
            "severe_overspeed": vm is not None and implied > 1.2 * vm,
            "excessive_track_distance": straight > 0 and dist / straight > 3.0,
            "unusual_duration": robust_z[i] is not None and abs(robust_z[i]) > 5.0,
            "sparse_ais_observations": obs <= 3,
            "low_average_speed": implied < 3.0,
            "speed_distance_mismatch": abs(implied - ais) > 0.5 * ais,
            "distance_under_1km": dist < 1.0,
            "klaipeda_harbour_movement": {r["start_port"], r["end_port"]} == {"8728", "8176"},
        }
        exp["needs_review"] = any(exp.values())
        for f in FLAGS:
            if exp[f] != fl[i][f]:
                mismatches[f] += 1
        # stored measures agree with the recalculation
        if abs(float(flagged[i]["qc_implied_speed_knots"]) - implied) > 1e-9 * max(1, implied):
            mismatches["qc_implied_speed_knots"] += 1
        if abs(float(flagged[i]["qc_straight_line_km"]) - straight) > 1e-6:
            mismatches["qc_straight_line_km"] += 1
    for f in FLAGS + ["qc_implied_speed_knots", "qc_straight_line_km"]:
        check(mismatches[f] == 0, f"{f}: independent recalculation agrees ({mismatches[f]} differences)")

    # 5. report counts
    s = json.loads(SUMMARY.read_text(encoding="utf-8"))
    counts = {f: sum(x[f] for x in fl) for f in FLAGS}
    check(s["flag_counts"] == counts, f"summary flag counts match recount {counts}")
    check(s["voyages"] == len(raw), "summary voyage total matches")
    check(s["unique_vessels"] == len({r['mmsi'] for r in raw}), "summary unique vessels matches")
    check(s["clean"] == len(raw) - counts["needs_review"], "summary clean count matches")
    vt = defaultdict(int)
    for r in raw:
        vt[r["vessel_type"]] += 1
    check({k: v["voyages"] for k, v in s["vessel_types"].items()} == dict(vt), f"vessel type counts match {dict(vt)}")

    def kept(excl):
        return sum(1 for x in fl if not excl(x))
    base = lambda x: x["sparse_ais_observations"] or x["severe_overspeed"] or x["klaipeda_harbour_movement"]
    rules = {
        "A. Keep everything": lambda x: False,
        "B. Exclude Klaipeda harbour movements": lambda x: x["klaipeda_harbour_movement"],
        "C. Exclude sparse + severe overspeed + Klaipeda": base,
        "D. C + distance < 1 km + speed/distance mismatch":
            lambda x: base(x) or x["distance_under_1km"] or x["speed_distance_mismatch"],
        "E. D + excessive track distance":
            lambda x: base(x) or x["distance_under_1km"] or x["speed_distance_mismatch"] or x["excessive_track_distance"],
        "F. Clean only (exclude any flag)": lambda x: x["needs_review"],
    }
    for name, rule in rules.items():
        check(s["filter_scenarios"][name]["kept"] == kept(rule), f"filter '{name}' kept = {kept(rule):,}")

    print("\nRESULT:", "ALL CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
