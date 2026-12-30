"""
Build the ETA training dataset (version 1).

Inputs (read only)
    app/ml/data/ais_training_voyages.csv     18,902 extracted voyages
    app/ml/data/ais_voyages_flagged.csv      same voyages + quality flags
    C:/Users/Anushka/VoyageIQ_AIS_Data/training_set.csv   vessel characteristics

Output
    app/ml/data/eta_training_dataset_v1.csv  all 18,902 voyages, one row each

Every voyage is kept. `include_in_training` / `exclusion_reason` apply quality
rule C (exclude sparse AIS observations, severe overspeed and Klaipeda harbour
movements). Included voyages get a vessel-grouped cross-validation fold and a
chronological-holdout flag.

Column roles are listed in COLUMN_ROLES and written to
app/ml/data/eta_training_dataset_v1.columns.json.

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\data\\build_eta_training_dataset.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.eta import eta_features as ef  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
VOYAGES = DATA / "ais_training_voyages.csv"
FLAGGED = DATA / "ais_voyages_flagged.csv"
SOURCE = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data\training_set.csv")
OUTPUT = DATA / "eta_training_dataset_v1.csv"
COLUMNS_FILE = DATA / "eta_training_dataset_v1.columns.json"

N_FOLDS = 5
SEED = 42
HOLDOUT_START = "2018-09-01"     # last ~7 weeks of the data (to 2018-10-21)
RULE_C = ["sparse_ais_observations", "severe_overspeed", "klaipeda_harbour_movement"]

ORIGINAL = ["mmsi", "voyage_id", "vessel_type", "start_port", "end_port", "atd", "ata",
            "actual_duration_hours", "distance_km", "avg_speed_knots", "start_lat",
            "start_lon", "end_lat", "end_lon", "ais_observation_count"]

COLUMN_ROLES = {
    "identifier": ["mmsi", "voyage_id", "start_port", "end_port", "atd",
                   "start_lat", "start_lon", "end_lat", "end_lon"],
    "target": ["actual_duration_hours", "effective_speed_knots"],
    "feature": ef.FULL_FEATURES,
    "do_not_use_as_feature": ["ata", "sailed_distance_km", "avg_speed_knots",
                              "ais_observation_count", "track_ratio"],
    "vessel_raw": ["raw_vessel_max_speed", "raw_power", "raw_dwt", "raw_draft",
                   "raw_breadth", "raw_iceclass"],
    "data_quality": ["characteristic_invalid", "include_in_training", "exclusion_reason"]
                    + RULE_C + ["needs_review"],
    "evaluation": ["cv_fold", "chronological_holdout", "departure_month"],
}


def load_vessels() -> pd.DataFrame:
    src = pd.read_csv(SOURCE, usecols=["mmsi", "vessel_max_speed", "power", "dwt",
                                       "draft", "breadth", "iceclass"],
                      dtype={"iceclass": str})
    g = src.groupby("mmsi")
    # Characteristics are static per vessel; for the single vessel whose values
    # change, the maximum is used.
    return g.agg(raw_vessel_max_speed=("vessel_max_speed", "max"), raw_power=("power", "max"),
                 raw_dwt=("dwt", "max"), raw_draft=("draft", "max"),
                 raw_breadth=("breadth", "max"), raw_iceclass=("iceclass", "first"))


def main() -> int:
    voyages = pd.read_csv(VOYAGES)
    flagged = pd.read_csv(FLAGGED)
    if len(voyages) != 18902 or not flagged[ORIGINAL].equals(voyages[ORIGINAL]):
        raise SystemExit("ais_training_voyages.csv and ais_voyages_flagged.csv do not match.")

    df = voyages.rename(columns={"distance_km": "sailed_distance_km"}).copy()
    for c in RULE_C + ["needs_review"]:
        df[c] = flagged[c].astype(bool)

    # Vessel characteristics joined by MMSI.
    vessels = load_vessels()
    df = df.join(vessels, on="mmsi")
    raw_to_api = {"raw_dwt": "dwt", "raw_power": "power_kw", "raw_draft": "draft_m",
                  "raw_breadth": "breadth_m", "raw_vessel_max_speed": "vessel_max_speed_knots"}
    invalid = []
    for raw, name in raw_to_api.items():
        cleaned = df[raw].map(lambda x, n=name: ef.clean_characteristic(n, x))
        bad = df[raw].notna() & cleaned.isna()
        invalid.append(np.where(bad, name, ""))
        df[name] = cleaned
    df["characteristic_invalid"] = [";".join(x for x in parts if x) for parts in zip(*invalid)]
    df["ice_class_ordinal"] = df["raw_iceclass"].map(ef.ice_class_ordinal)

    # Distance basis and targets.
    df["straight_line_km"] = [ef.straight_line_km(a, b, c, d) for a, b, c, d in
                              zip(df.start_lon, df.start_lat, df.end_lon, df.end_lat)]
    df["effective_speed_knots"] = df.straight_line_km / ef.KM_PER_NAUTICAL_MILE / df.actual_duration_hours
    df["track_ratio"] = df.sailed_distance_km / df.straight_line_km.where(df.straight_line_km > 0)
    df = pd.concat([df, ef.time_features(df["atd"])], axis=1)
    df["departure_month"] = pd.to_datetime(df["atd"]).dt.month

    # Quality rule C.
    reasons = df[RULE_C].apply(lambda r: ";".join(c for c in RULE_C if r[c]), axis=1)
    df["exclusion_reason"] = reasons
    df["include_in_training"] = reasons == ""
    zero_dist = df.include_in_training & (df.straight_line_km <= 0)
    if zero_dist.any():
        df.loc[zero_dist, "exclusion_reason"] = "zero_straight_line_distance"
        df.loc[zero_dist, "include_in_training"] = False

    # Evaluation columns: vessel-grouped folds (stratified by vessel type) and
    # chronological holdout. A vessel's voyages are always in one fold only.
    df["cv_fold"] = -1
    inc = df.index[df.include_in_training]
    sgkf = StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED)
    for fold, (_, test_idx) in enumerate(sgkf.split(inc, df.loc[inc, "vessel_type"], df.loc[inc, "mmsi"])):
        df.loc[inc[test_idx], "cv_fold"] = fold
    df["chronological_holdout"] = df.include_in_training & (pd.to_datetime(df.atd) >= HOLDOUT_START)

    order = (ORIGINAL[:7] + ["actual_duration_hours", "effective_speed_knots"]
             + [c for c in ef.FULL_FEATURES if c not in ("vessel_type",)]
             + ["departure_month", "sailed_distance_km", "avg_speed_knots",
                "ais_observation_count", "track_ratio", "start_lat", "start_lon", "end_lat",
                "end_lon"] + COLUMN_ROLES["vessel_raw"]
             + ["characteristic_invalid"] + RULE_C + ["needs_review", "include_in_training",
                                                      "exclusion_reason", "cv_fold", "chronological_holdout"])
    out = df[order]

    tmp = OUTPUT.with_name(OUTPUT.name + ".tmp")
    out.to_csv(tmp, index=False)
    os.replace(tmp, OUTPUT)
    COLUMNS_FILE.write_text(json.dumps({
        "roles": COLUMN_ROLES, "holdout_start": HOLDOUT_START, "n_folds": N_FOLDS,
        "seed": SEED, "quality_rule": "C: exclude " + ", ".join(RULE_C),
        "distance_basis": "straight-line WGS-84 geodesic between voyage start and end positions",
    }, indent=2), encoding="utf-8")

    inc_df = out[out.include_in_training]
    fold_vessels = inc_df.groupby("cv_fold").mmsi.apply(set)
    shared = sum(len(fold_vessels[a] & fold_vessels[b]) for a in fold_vessels.index
                 for b in fold_vessels.index if a < b)
    print(f"Wrote {OUTPUT} ({len(out):,} rows, {out.shape[1]} columns)")
    print(f"Included: {int(out.include_in_training.sum()):,}   excluded: {int((~out.include_in_training).sum()):,}")
    print("Exclusion reasons:", out.loc[~out.include_in_training, "exclusion_reason"].value_counts().to_dict())
    print("Fold sizes (voyages):", inc_df.cv_fold.value_counts().sort_index().to_dict(),
          " vessels:", inc_df.groupby("cv_fold").mmsi.nunique().to_dict(), " vessels shared between folds:", shared)
    print(f"Chronological holdout (atd >= {HOLDOUT_START}): {int(out.chronological_holdout.sum()):,} voyages")
    print("Invalid characteristics -> missing:", out.characteristic_invalid.str.split(";").explode()
          .replace("", np.nan).dropna().value_counts().to_dict())
    print("Missing among included:", inc_df[ef.FULL_FEATURES].isna().sum()[lambda s: s > 0].to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
