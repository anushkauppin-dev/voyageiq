"""
ETA prediction for /route/eta: ML model (version 1) with baseline fallback.

Decision order
  1. User supplied speed_knots            -> baseline with that speed
  2. Vessel type has no AIS training data -> baseline (e.g. bulk_cargo)
  3. Model artifacts missing / disabled   -> baseline
  4. Straight-line distance or a supplied vessel characteristic outside the
     training range                       -> baseline (outside_training_range)
  5. Model prediction not finite or below the minimum valid speed -> baseline
  6. Otherwise                            -> ML prediction
     "full" model when all five vessel characteristics are supplied,
     otherwise the "basic" model (type, distance, season). Missing
     characteristics are never filled with invented defaults.

Baseline
  container / bulk_cargo / oil_tanker: the existing eta_baseline.calculate_eta
  (navigable route distance / default speed). Its behaviour is unchanged.
  general_cargo / passenger / ro_ro: no default exists in eta_baseline, so the
  per-type median effective speed measured in the AIS training data is used on
  the straight-line distance (the same basis it was measured on).

Weather is not used by the model in version 1.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

import joblib
import numpy as np

from app.ml.eta import eta_features as ef
from app.ml.eta.eta_baseline import VESSEL_DEFAULT_SPEEDS, calculate_eta

logger = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "eta_v1"
SUPPORTED_API_TYPES = sorted(set(VESSEL_DEFAULT_SPEEDS) | set(ef.API_TO_AIS_TYPE))


class ModelUnavailable(Exception):
    pass


_load_lock = threading.Lock()


def load_artifacts(model_dir: str = str(MODEL_DIR)) -> dict:
    """Load metadata and models once. Raises ModelUnavailable on any problem."""
    with _load_lock:  # lru_cache alone lets concurrent first requests each load the models
        return _read_artifacts(model_dir)


@lru_cache(maxsize=4)
def _read_artifacts(model_dir: str) -> dict:
    path = Path(model_dir)
    try:
        metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
        models = {name: joblib.load(path / info["file"]) for name, info in metadata["models"].items()}
    except Exception as exc:  # missing file, corrupt pickle, incompatible library
        raise ModelUnavailable(f"{type(exc).__name__}: {exc}") from exc
    return {"metadata": metadata, "models": models}


@lru_cache(maxsize=1024)
def _predict_speed(model, features: tuple, straight_km: float, ais_type: str, month: int,
                   characteristics: tuple, ice_class: Optional[str]) -> float:
    """Model output (kn). Of the departure only the month is a feature, and all route options of a
    voyage share their end points, so the same prediction is otherwise repeated for every option."""
    frame = ef.prepare_model_frame(
        ef.feature_row(straight_km, ais_type, datetime(2000, month, 1), dict(characteristics), ice_class),
        list(features))
    return float(np.asarray(model.predict(frame), float)[0])


def warm_up() -> bool:
    """Load the models and run each once, so the first request does not pay for it.
    Returns False (and logs) when the models are unusable; requests then use the baseline."""
    try:
        art = load_artifacts(str(MODEL_DIR))
        for name, model in art["models"].items():
            _predict_speed(model, tuple(art["metadata"]["models"][name]["features"]), 100.0, ef.AIS_TYPES[0], 6,
                           (), None)
    except Exception:  # noqa: BLE001 - the baseline still works
        logger.exception("ETA model warm-up failed; the baseline will be used")
        return False
    return True


def _result(**kw) -> dict:
    base = {
        "prediction_source": "baseline", "model_version": None, "model_variant": None,
        "predicted_effective_speed_knots": None, "outside_training_range": False,
        "outside_training_region": False, "fallback_reason": None,
        "weather_used_in_eta": False, "eta_notes": [],
    }
    base.update(kw)
    return base


# Above this route / straight-line ratio a straight-line-based ETA gets a warning
# (Baltic AIS tracks were a median ~11% longer than the straight line).
DETOUR_NOTE_RATIO = 1.5


def _baseline(route_km, straight_km, api_type, speed_knots, metadata, reason, notes, **extra) -> dict:
    if api_type in VESSEL_DEFAULT_SPEEDS:
        r = calculate_eta(distance_km=route_km, vessel_type=api_type, speed_knots=speed_knots)
        if r["speed_source"] == "estimated":
            # Evidence: 2019 AIS voyages not used in training (container and tanker only).
            notes = notes + [f"Formula estimate at a fixed default speed of {r['speed_knots']:g} kn for this vessel "
                             "type, not a prediction. On 2019 Baltic AIS voyages the container and tanker defaults "
                             "gave times about 40% shorter than actual (measured on straight-line distance; not "
                             "tested on ocean passages). Enter your planned speed for a better estimate."]
        return _result(distance_km=r["distance_km"], vessel_type=api_type, speed_knots=r["speed_knots"],
                       speed_source=r["speed_source"], eta_hours=r["eta_hours"], eta_days=r["eta_days"],
                       eta_distance_basis="navigable_route", eta_distance_km=round(route_km, 2),
                       fallback_reason=reason, eta_notes=notes, **extra)
    if speed_knots is not None:
        hours = route_km / (speed_knots * ef.KM_PER_NAUTICAL_MILE)
        return _result(distance_km=round(route_km, 2), vessel_type=api_type, speed_knots=speed_knots,
                       speed_source="user_provided", eta_hours=round(hours, 2), eta_days=round(hours / 24, 2),
                       eta_distance_basis="navigable_route", eta_distance_km=round(route_km, 2),
                       fallback_reason=reason, eta_notes=notes, **extra)
    if metadata is None:
        raise ValueError(f"No baseline speed is available for vessel type '{api_type}' because the "
                         f"ETA model artifacts could not be loaded; provide speed_knots.")
    speed = metadata["calibrated_speed_knots"][ef.API_TO_AIS_TYPE[api_type]]
    hours = straight_km / (speed * ef.KM_PER_NAUTICAL_MILE)
    notes = notes + [f"Baseline speed {speed:.2f} kn is the median effective speed of "
                     f"{ef.API_TO_AIS_TYPE[api_type]} voyages in the AIS training data."]
    return _result(distance_km=round(route_km, 2), vessel_type=api_type,
                   speed_knots=round(route_km / hours / ef.KM_PER_NAUTICAL_MILE, 2),
                   speed_source="calibrated_from_ais", eta_hours=round(hours, 2), eta_days=round(hours / 24, 2),
                   eta_distance_basis="straight_line", eta_distance_km=round(straight_km, 2),
                   fallback_reason=reason, eta_notes=notes, **extra)


def predict_eta(
    route_coordinates,
    route_distance_km: float,
    vessel_type: str,
    speed_knots: Optional[float] = None,
    vessel_characteristics: Optional[dict] = None,
    ice_class: Optional[str] = None,
    departure_time: Optional[datetime] = None,
    model_dir: str = str(MODEL_DIR),
) -> dict:
    api_type = vessel_type.strip().lower()
    if api_type not in SUPPORTED_API_TYPES:
        raise ValueError(f"Unsupported vessel type: {vessel_type}")
    if not (math.isfinite(route_distance_km) and route_distance_km > 0):
        raise ValueError("Route distance must be greater than zero.")
    if speed_knots is not None and not (math.isfinite(speed_knots) and speed_knots > 0):
        raise ValueError("Speed must be greater than zero.")
    if not route_coordinates or len(route_coordinates) < 2:
        raise ValueError("A valid route with at least two coordinates is required.")

    (lon1, lat1), (lon2, lat2) = route_coordinates[0], route_coordinates[-1]
    straight_km = ef.straight_line_km(lon1, lat1, lon2, lat2)
    chars = {k: v for k, v in (vessel_characteristics or {}).items() if v is not None}
    departure = departure_time or datetime.now(timezone.utc)
    notes: list[str] = []

    try:
        art = load_artifacts(model_dir)
        metadata = art["metadata"]
    except ModelUnavailable as exc:
        logger.warning("ETA model unavailable, using baseline: %s", exc)
        art, metadata = None, None

    def fallback(reason, **extra):
        return _baseline(route_distance_km, straight_km, api_type, speed_knots, metadata, reason, notes, **extra)

    if speed_knots is not None:
        return fallback("user_provided_speed")
    ais_type = ef.API_TO_AIS_TYPE.get(api_type)
    if ais_type is None:
        notes.append(f"No AIS training voyages exist for '{api_type}'.")
        return fallback("vessel_type_not_in_training_data")
    if art is None:
        return fallback("model_unavailable")

    region = metadata["training_data"]["region_bbox"]
    in_region = all(region["lat"][0] <= la <= region["lat"][1] and region["lon"][0] <= lo <= region["lon"][1]
                    for lo, la in (route_coordinates[0], route_coordinates[-1]))
    if not in_region:
        notes.append("Route endpoints are outside the Baltic Sea area covered by the AIS training data.")

    months = metadata["training_data"].get("months_present")
    if months and departure.month not in months:
        notes.append(f"Departure month {departure.month} has no voyages in the AIS training data "
                     f"(months present: {months}); the seasonal effect is extrapolated.")

    ranges = metadata["input_ranges"]
    lo, hi = ranges["straight_line_km"]
    out_of_range = []
    if not lo <= straight_km <= hi:
        out_of_range.append(f"straight-line distance {straight_km:.1f} km outside {lo:.1f}-{hi:.1f} km")
    for name, col, _, unit in ef.CHARACTERISTICS:
        if name in chars:
            v = ef.clean_characteristic(name, chars[name])
            if math.isnan(v):
                notes.append(f"{name}={chars[name]} is not a physically valid value and was ignored.")
                chars.pop(name)
            elif not ranges[col][0] <= v <= ranges[col][1]:
                out_of_range.append(f"{name} {v:g} {unit} outside {ranges[col][0]:g}-{ranges[col][1]:g}")
    if out_of_range:
        notes.extend(out_of_range)
        return fallback("input_outside_training_range", outside_training_range=True,
                        outside_training_region=not in_region)

    required = metadata["full_model_required_inputs"]
    variant = "full" if all(r in chars for r in required) else "basic"
    if variant == "basic" and chars:
        missing = [r for r in required if r not in chars]
        notes.append("Basic model used; the full model needs all of " + ", ".join(required)
                     + " (missing: " + ", ".join(missing) + ").")
    info = metadata["models"][variant]
    if not info.get("enabled", False):
        return fallback("model_did_not_beat_baseline", outside_training_region=not in_region)

    try:
        speed = _predict_speed(art["models"][variant], tuple(info["features"]), straight_km, ais_type,
                               departure.month, tuple(sorted(chars.items())), ice_class)
    except Exception as exc:
        logger.exception("ETA model prediction failed")
        notes.append(f"Model error: {type(exc).__name__}")
        return fallback("model_prediction_error", outside_training_region=not in_region)
    if not math.isfinite(speed) or speed < metadata["min_valid_predicted_speed_knots"]:
        notes.append(f"Model returned an invalid speed ({speed}).")
        return fallback("invalid_model_prediction", outside_training_region=not in_region)

    hours = straight_km / (speed * ef.KM_PER_NAUTICAL_MILE)
    notes.append("ETA = straight-line distance / predicted effective speed; weather is not a model input.")
    if straight_km > 0 and route_distance_km / straight_km > DETOUR_NOTE_RATIO:
        notes.append(f"The sea route is {route_distance_km / straight_km:.1f} times the straight-line distance. The "
                     "model estimates the time from the straight line, so this ETA may be much too short.")
    return _result(
        distance_km=round(route_distance_km, 2), vessel_type=api_type,
        speed_knots=round(route_distance_km / hours / ef.KM_PER_NAUTICAL_MILE, 2),
        speed_source="ml_predicted", eta_hours=round(hours, 2), eta_days=round(hours / 24, 2),
        prediction_source="ml", model_version=metadata["model_version"], model_variant=variant,
        predicted_effective_speed_knots=round(speed, 3), eta_distance_basis="straight_line",
        eta_distance_km=round(straight_km, 2), outside_training_region=not in_region, eta_notes=notes,
    )
