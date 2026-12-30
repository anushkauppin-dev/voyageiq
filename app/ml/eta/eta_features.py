"""
Shared feature definitions for the VoyageIQ ETA model (version 1).

Training, evaluation and the /route/eta API all build features through this
module, so the definitions cannot drift apart.

Distance basis
    The model uses the straight-line (geodesic, WGS-84) distance between the
    voyage's first and last positions. In training these are the AIS departure
    and arrival positions; in the API they are the first and last coordinates
    of the route returned by the routing engine. The geodesic function is the
    routing engine's own `geodesic_distance_km`, used read-only.

Target
    effective_speed_knots = straight-line distance / actual duration.
    ETA hours = straight-line distance / predicted effective speed.

Weather is NOT a model input in version 1.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd

from app.geo.geometry import geodesic_distance_km

KM_PER_NAUTICAL_MILE = 1.852

# API vessel type -> AIS vessel type used in training.
# bulk_cargo has no counterpart in the AIS data (general cargo is a different
# ship type), so it is not mapped and always uses the baseline.
API_TO_AIS_TYPE = {
    "container": "CONT",
    "oil_tanker": "T",          # AIS "T" covers all tankers (oil, chemical, gas)
    "general_cargo": "GC",
    "passenger": "PAS",
    "ro_ro": "RORO",
}
AIS_TYPES = ["CONT", "GC", "PAS", "RORO", "T"]

# Finnish-Swedish ice classes, from strongest to none.
ICE_CLASS_ORDINAL = {"IAS": 5, "IA": 4, "IB": 3, "IC": 2, "II": 1, "III": 0}

# Winter = November-April, the usual Baltic ice season (an approximation; ice
# extent differs a lot between years and sea areas).
WINTER_MONTHS = {11, 12, 1, 2, 3, 4}

# Vessel characteristics: (API field name, dataset column, description, unit)
CHARACTERISTICS = [
    ("dwt", "dwt", "deadweight tonnage", "t"),
    ("power_kw", "power_kw", "installed engine power", "kW"),
    ("draft_m", "draft_m", "listed draught (static, not voyage draught)", "m"),
    ("breadth_m", "breadth_m", "beam", "m"),
    ("vessel_max_speed_knots", "vessel_max_speed_knots", "listed maximum speed (not service speed)", "kn"),
]
# Values that are physically impossible are treated as missing: zero or
# negative size/power, and a listed maximum speed below 5 kn (no merchant ship
# or ferry in this data sails that slowly; one container ship is listed at 1 kn).
MIN_VALID = {"dwt": 0.0, "power_kw": 0.0, "draft_m": 0.0, "breadth_m": 0.0,
             "vessel_max_speed_knots": 5.0}

BASIC_FEATURES = ["straight_line_km", "vessel_type", "month_sin", "month_cos", "winter"]
FULL_FEATURES = BASIC_FEATURES + [c for _, c, _, _ in CHARACTERISTICS] + ["ice_class_ordinal"]
CATEGORICAL_FEATURES = ["vessel_type"]

# Columns that must never be model inputs (measured during/after the voyage).
LEAKAGE_COLUMNS = [
    "actual_duration_hours", "effective_speed_knots", "avg_speed_knots",
    "ais_observation_count", "sailed_distance_km", "distance_km", "ata",
]


def straight_line_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return float(geodesic_distance_km((lon1, lat1), (lon2, lat2)))


def clean_characteristic(name: str, value) -> float:
    """Return the value as float, or NaN if missing or physically impossible."""
    if value is None:
        return math.nan
    try:
        v = float(value)
    except (TypeError, ValueError):
        return math.nan
    if not math.isfinite(v):
        return math.nan
    if name == "vessel_max_speed_knots":
        return v if v >= MIN_VALID[name] else math.nan   # e.g. 1.0 kn listing
    return v if v > MIN_VALID[name] else math.nan        # zero or negative


def ice_class_ordinal(value) -> float:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return math.nan
    return float(ICE_CLASS_ORDINAL.get(str(value).strip().upper(), math.nan))


def time_features(departure: pd.Series) -> pd.DataFrame:
    month = pd.to_datetime(departure).dt.month
    return pd.DataFrame({
        "month_sin": np.sin(2 * np.pi * month / 12.0),
        "month_cos": np.cos(2 * np.pi * month / 12.0),
        "winter": month.isin(WINTER_MONTHS).astype(int),
    }, index=departure.index)


def feature_row(
    straight_km: float,
    ais_vessel_type: str,
    departure: datetime,
    characteristics: Optional[dict] = None,
    ice_class: Optional[str] = None,
) -> pd.DataFrame:
    """Build a one-row feature frame for the API (all FULL_FEATURES columns)."""
    characteristics = characteristics or {}
    row = {"straight_line_km": straight_km, "vessel_type": ais_vessel_type}
    row.update(time_features(pd.Series([departure])).iloc[0].to_dict())
    for api_name, col, _, _ in CHARACTERISTICS:
        row[col] = clean_characteristic(api_name, characteristics.get(api_name))
    row["ice_class_ordinal"] = ice_class_ordinal(ice_class)
    frame = pd.DataFrame([row])
    frame["vessel_type"] = frame["vessel_type"].astype("category").cat.set_categories(AIS_TYPES)
    return frame


def prepare_model_frame(df: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Select model columns with consistent dtypes (vessel_type as category)."""
    x = df[features].copy()
    x["vessel_type"] = x["vessel_type"].astype("category").cat.set_categories(AIS_TYPES)
    for c in features:
        if c != "vessel_type":
            x[c] = x[c].astype(float)
    return x
