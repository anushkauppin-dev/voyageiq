"""
Fuel data audit (read only). Writes app/ml/reports/fuel_data_audit.json, the
numeric basis of fuel_data_analysis.md.

Checks every dataset in app/ml/data and the raw AIS folder for fuel-related
columns, and profiles the vessel characteristics a physics-based estimate needs
(installed power, listed maximum speed, dwt, draught).

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\fuel\\fuel_data_audit.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "app" / "ml" / "data"
RAW = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data")
OUT = ROOT / "app" / "ml" / "reports" / "fuel_data_audit.json"

FUEL_PATTERN = re.compile(r"fuel|sfoc|sfc|consum|co2|emission|bunker|load|kwh|imo|engine|mcr|rpm|gt\b|gross|teu",
                          re.IGNORECASE)
KNOTS_PER_MS = 1.943844


def header(path: Path) -> list[str]:
    return list(pd.read_csv(path, nrows=0).columns)


def main() -> int:
    files = sorted({*DATA.glob("*.csv"), *RAW.glob("*.csv"), *(RAW / "datasets").glob("*.csv")})
    inventory = []
    for f in files:
        cols = header(f)
        inventory.append({"file": str(f), "bytes": f.stat().st_size, "columns": cols,
                          "fuel_related_columns": [c for c in cols if FUEL_PATTERN.search(c)]})
        print(f"{f.name:55s} {f.stat().st_size:>14,} B  fuel-like: {inventory[-1]['fuel_related_columns']}")

    src = pd.read_csv(RAW / "training_set.csv",
                      usecols=["mmsi", "speed", "vessel_type", "vessel_max_speed", "draft", "power", "dwt",
                               "breadth", "iceclass"], dtype={"iceclass": str})
    rows = len(src)
    row_missing = (src.isna().mean() * 100).round(3).to_dict()
    v = src.groupby("mmsi").agg(vessel_type=("vessel_type", "first"), vmax=("vessel_max_speed", "max"),
                                power=("power", "max"), dwt=("dwt", "max"), draft=("draft", "max"),
                                sog_p95=("speed", lambda s: s.quantile(.95) * KNOTS_PER_MS))
    valid = v.power.gt(0) & v.vmax.ge(5)
    ratio = v.sog_p95 / v.vmax.where(v.vmax >= 5)
    by_type = v.groupby("vessel_type").agg(
        vessels=("vmax", "size"), power_kw_median=("power", "median"),
        power_kw_p10=("power", lambda s: s.quantile(.1)), power_kw_p90=("power", lambda s: s.quantile(.9)),
        vmax_kn_median=("vmax", "median"), dwt_median=("dwt", "median"))
    by_type["usable_for_engineering_estimate"] = v[valid].groupby("vessel_type").size()

    eta = pd.read_csv(DATA / "eta_training_dataset_v1.csv")
    inc = eta[eta.include_in_training]
    usable_voy = inc.power_kw.notna() & inc.vessel_max_speed_knots.notna()

    audit = {
        "datasets": inventory,
        "any_fuel_label_column": any(i["fuel_related_columns"] for i in inventory),
        "raw_ais": {"rows": rows, "vessels": int(v.shape[0]), "row_missing_pct": row_missing,
                    "speed_unit": "m/s (converted with 1.943844 kn per m/s)"},
        "vessels": {
            "missing": {k: int(v[k].isna().sum()) for k in ["vmax", "power", "dwt", "draft"]},
            "zero": {k: int((v[k] == 0).sum()) for k in ["power", "dwt", "draft"]},
            "vmax_below_5kn": int((v.vmax < 5).sum()),
            "usable_power_and_vmax": int(valid.sum()),
            "p95_sog_over_listed_vmax": {"vessels": int((ratio > 1).sum()),
                                         "median_ratio": float(ratio.median()),
                                         "p90_ratio": float(ratio.quantile(.9))},
            "by_type": json.loads(by_type.round(1).to_json(orient="index")),
        },
        "eta_dataset_voyages_included": int(len(inc)),
        "eta_dataset_voyages_with_power_and_vmax": int(usable_voy.sum()),
        "identifiers_available": ["mmsi"],
        "identifiers_missing": ["IMO number", "ship name", "gross tonnage", "TEU capacity",
                                "engine type / stroke / rpm", "fuel type", "build year"],
    }
    OUT.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps({k: audit[k] for k in ["any_fuel_label_column", "vessels", "eta_dataset_voyages_with_power_and_vmax"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
