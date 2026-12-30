"""
Prepare the separate 2019 validation voyages for ETA evaluation (version 1).

Inputs (read only, never modified)
    C:/Users/Anushka/VoyageIQ_AIS_Data/validation_set_summer.csv  AIS tracks of the
        330 labelled validation voyages (one row per observation)
    app/ml/data/ais_validation_voyages.csv   the existing 330-voyage summary
    C:/Users/Anushka/VoyageIQ_AIS_Data/training_set.csv  vessel characteristics
    app/ml/data/eta_training_dataset_v1.csv  to mark seen vessels / routes

Output
    app/ml/data/eta_validation_dataset_v1.csv

The straight-line distance uses the same definition as training: first track
position (departure) to the arrival position. Port IDs in this file come from a
different port list than the training extraction (59 of 101 IDs are unknown to
ports_dict.pkl), so "seen route" is decided by location: a training voyage
started within ROUTE_MATCH_KM of this voyage's start and ended within
ROUTE_MATCH_KM of its end.

Run from the project root:
    .venv\\Scripts\\python.exe app\\ml\\data\\prepare_eta_validation_dataset.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from app.ml.eta import eta_features as ef  # noqa: E402
from app.ml.data.build_eta_training_dataset import load_vessels  # noqa: E402

DATA = ROOT / "app" / "ml" / "data"
TRACKS = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data\validation_set_summer.csv")
SUMMARY = DATA / "ais_validation_voyages.csv"
TRAINING = DATA / "eta_training_dataset_v1.csv"
OUTPUT = DATA / "eta_validation_dataset_v1.csv"
ROUTE_MATCH_KM = 20.0


def haversine_km(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * np.arctan2(np.sqrt(a), np.sqrt(1 - a))


def main() -> int:
    obs = pd.read_csv(TRACKS).sort_values(["mmsi", "voyage", "timestamp"], kind="stable")
    rows = []
    for (mmsi, voyage), g in obs.groupby(["mmsi", "voyage"], sort=False):
        lat, lon = g.lat.to_numpy(float), g.lon.to_numpy(float)
        sailed = float(np.nansum(haversine_km(lat[:-1], lon[:-1], lat[1:], lon[1:])))
        first, last = g.iloc[0], g.iloc[-1]
        rows.append({
            "mmsi": int(mmsi), "voyage": int(voyage), "vessel_type": first.vessel_type,
            "start_port": first.start_port, "end_port": first.end_port,
            "atd": first.atd, "ata": first.ata,
            "start_lat": float(lat[0]), "start_lon": float(lon[0]),
            "end_lat": float(first.end_lat), "end_lon": float(first.end_lon),
            "sailed_distance_km": sailed, "ais_observation_count": len(g),
        })
    v = pd.DataFrame(rows)
    v["actual_duration_hours"] = (pd.to_datetime(v.ata) - pd.to_datetime(v.atd)).dt.total_seconds() / 3600
    v["straight_line_km"] = [ef.straight_line_km(a, b, c, d) for a, b, c, d in
                             zip(v.start_lon, v.start_lat, v.end_lon, v.end_lat)]
    v["effective_speed_knots"] = v.straight_line_km / ef.KM_PER_NAUTICAL_MILE / v.actual_duration_hours
    v = pd.concat([v, ef.time_features(v["atd"])], axis=1)

    # Consistency with the existing 330-voyage summary file.
    summary = pd.read_csv(SUMMARY)
    chk = v.merge(summary[["mmsi", "voyage", "actual_duration_hours", "start_lat", "end_lat"]],
                  on=["mmsi", "voyage"], suffixes=("", "_summary"))
    if len(chk) != len(v) or len(v) != len(summary):
        raise SystemExit("Validation tracks and summary disagree on voyages.")
    assert np.allclose(chk.actual_duration_hours, chk.actual_duration_hours_summary)
    assert np.allclose(chk.start_lat, chk.start_lat_summary) and np.allclose(chk.end_lat, chk.end_lat_summary)

    # Vessel characteristics by MMSI (from the training-period AIS source).
    vessels = load_vessels()
    v = v.join(vessels, on="mmsi")
    v["characteristics_available"] = v.mmsi.isin(vessels.index)
    for raw, name in {"raw_dwt": "dwt", "raw_power": "power_kw", "raw_draft": "draft_m",
                      "raw_breadth": "breadth_m", "raw_vessel_max_speed": "vessel_max_speed_knots"}.items():
        v[name] = v[raw].map(lambda x, n=name: ef.clean_characteristic(n, x))
    v["ice_class_ordinal"] = v["raw_iceclass"].map(ef.ice_class_ordinal)

    # Seen vessel / seen route relative to the included training voyages.
    tr = pd.read_csv(TRAINING)
    tr = tr[tr.include_in_training]
    v["seen_vessel"] = v.mmsi.isin(set(tr.mmsi))
    seen_route = []
    for r in v.itertuples():
        ds = haversine_km(r.start_lat, r.start_lon, tr.start_lat.to_numpy(), tr.start_lon.to_numpy())
        de = haversine_km(r.end_lat, r.end_lon, tr.end_lat.to_numpy(), tr.end_lon.to_numpy())
        seen_route.append(bool(((ds <= ROUTE_MATCH_KM) & (de <= ROUTE_MATCH_KM)).any()))
    v["seen_route_geo"] = seen_route
    v["usable"] = (v.straight_line_km > 0) & (v.actual_duration_hours > 0)

    tmp = OUTPUT.with_name(OUTPUT.name + ".tmp")
    v.to_csv(tmp, index=False)
    os.replace(tmp, OUTPUT)
    print(f"Wrote {OUTPUT} ({len(v)} voyages)")
    print("seen vessels:", int(v.seen_vessel.sum()), " unseen vessels:", int((~v.seen_vessel).sum()))
    print("seen routes (geo, 20 km):", int(v.seen_route_geo.sum()), " unseen:", int((~v.seen_route_geo).sum()))
    print("characteristics available:", int(v.characteristics_available.sum()))
    print("types:", v.vessel_type.value_counts().to_dict())
    print("straight km:", v.straight_line_km.describe().round(1).to_dict())
    print("duration h:", v.actual_duration_hours.describe().round(1).to_dict())
    print("effective kn:", v.effective_speed_knots.describe().round(2).to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
