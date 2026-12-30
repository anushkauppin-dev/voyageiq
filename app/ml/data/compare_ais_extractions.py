"""
Compare two AIS voyage extraction outputs field by field (read-only).

Voyages are matched on (mmsi, atd, ata): a vessel cannot depart and arrive at
the same two instants twice, and this key does not depend on how voyage_id
was numbered. Every field is first compared as the exact text in the CSV;
numeric differences are reported only for fields whose text differs.

Usage (from the project root):
    .venv\\Scripts\\python.exe app\\ml\\data\\compare_ais_extractions.py
    .venv\\Scripts\\python.exe app\\ml\\data\\compare_ais_extractions.py --max-mmsi 230352000
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent
KEY = ["mmsi", "atd", "ata"]
NUMERIC = [
    "actual_duration_hours", "distance_km", "avg_speed_knots",
    "start_lat", "start_lon", "end_lat", "end_lon", "ais_observation_count",
]
TEXT = ["vessel_type", "start_port", "end_port"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--original", type=Path, default=DATA / "ais_training_voyages.csv")
    parser.add_argument("--new", type=Path, default=DATA / "ais_training_voyages_fast.csv")
    parser.add_argument("--max-mmsi", type=int, default=None,
                        help="Only compare vessels up to this MMSI. Default: the "
                             "original checkpoint's last_mmsi.")
    args = parser.parse_args()

    max_mmsi = args.max_mmsi
    if max_mmsi is None:
        ckpt = args.original.with_suffix(".checkpoint.json")
        max_mmsi = json.loads(ckpt.read_text(encoding="utf-8"))["last_mmsi"]

    orig = pd.read_csv(args.original, dtype=str, keep_default_na=False)
    new = pd.read_csv(args.new, dtype=str, keep_default_na=False)
    orig = orig[orig["mmsi"].astype("int64") <= max_mmsi].reset_index(drop=True)
    new = new[new["mmsi"].astype("int64") <= max_mmsi].reset_index(drop=True)

    print(f"Comparing vessels with MMSI <= {max_mmsi}")
    print(f"  original voyages: {len(orig):,}   new voyages: {len(new):,}")
    print(f"  original vessels: {orig['mmsi'].nunique()}   new vessels: {new['mmsi'].nunique()}")
    for name, df in (("original", orig), ("new", new)):
        dups = int(df.duplicated(KEY).sum())
        print(f"  duplicate (mmsi, atd, ata) in {name}: {dups}")

    merged = orig.merge(new, on=KEY, how="outer", suffixes=("_orig", "_new"), indicator=True)
    only_orig = merged[merged["_merge"] == "left_only"]
    only_new = merged[merged["_merge"] == "right_only"]
    both = merged[merged["_merge"] == "both"].copy()
    print(f"\nMatched: {len(both):,}   only in original: {len(only_orig)}   only in new: {len(only_new)}")
    for label, part in (("only in original", only_orig), ("only in new", only_new)):
        if len(part):
            print(f"  first rows {label}:")
            print(part[KEY].head(10).to_string(index=False))

    print("\nField-by-field (matched voyages):")
    all_identical = len(only_orig) == 0 and len(only_new) == 0
    for col in TEXT + NUMERIC:
        a, b = both[f"{col}_orig"], both[f"{col}_new"]
        differ = a != b
        line = f"  {col:24s} identical text: {int((~differ).sum()):>6,} / {len(both):,}"
        if differ.any():
            all_identical = False
            if col in NUMERIC:
                diff = (pd.to_numeric(a[differ]) - pd.to_numeric(b[differ])).abs()
                line += f"   differing: {int(differ.sum())}, max abs diff {diff.max():.3e}"
            else:
                line += f"   differing: {int(differ.sum())}"
        print(line)

    # voyage_id is a running counter; compare how it relates between files.
    vo = both["voyage_id_orig"].astype("int64")
    vn = both["voyage_id_new"].astype("int64")
    offset = (vn - vo)
    print("\nvoyage_id (new minus original) for matched voyages:")
    print(offset.value_counts().sort_index().to_string())
    same_id = int((offset == 0).sum())
    print(f"  identical voyage_id: {same_id:,} / {len(both):,}")
    print(f"  (mmsi, voyage_id) unique in new file: {not new.duplicated(['mmsi', 'voyage_id']).any()}")
    print(f"  voyage_id unique across new file:     {not new['voyage_id'].duplicated().any()}")

    same_order = (
        len(orig) == len(new)
        and (orig[KEY].to_numpy() == new[KEY].to_numpy()).all()
    )
    print(f"\nSame row order: {same_order}")
    print("\nRESULT:", "all compared fields identical" if all_identical
          else "differences found (see above)")
    return 0 if all_identical else 1


if __name__ == "__main__":
    raise SystemExit(main())
