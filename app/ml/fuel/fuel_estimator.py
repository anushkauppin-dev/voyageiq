"""
Voyage fuel estimate for /route/eta (engineering method, version 1).

NOT a trained ML model: no measured fuel data exists to train or validate one.
The estimate applies the ICCT / IMO bottom-up method (fuel_method.py) to the
route distance and the ETA already produced by the ETA pipeline:

  average speed (kn) = navigable route distance (nm) / ETA duration (h)
  main-engine fuel   = P_ME * LF(avg speed) * SFOC(LF) * duration * k_profile
  auxiliary fuel     = P_AE(class, capacity) * SFC_AE * duration (only if the
                       capacity needed for the ship class is supplied)

k_profile (from app/ml/models/fuel_v1/fuel_estimator_config.json) corrects the
constant-speed simplification; it is the median ratio between the method
applied to real AIS speed profiles and to the voyage average speed.

Nothing is invented: if installed power or listed maximum speed is missing or
invalid, no estimate is returned. Weather data is not used (the ICCT fixed
weather factor is used instead).
"""

from __future__ import annotations

import json
import logging
import math
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from app.ml.eta.eta_features import clean_characteristic
from app.ml.features.observations import safe_float
from app.ml.fuel import fuel_method as fm

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).resolve().parents[1] / "models" / "fuel_v1" / "fuel_estimator_config.json"
ENGINE_TYPES = ("slow_speed", "medium_speed")
FUEL_TYPES = ("distillate", "residual")
# Beyond these the inputs are not physically plausible for a merchant ship.
PLAUSIBLE = {"power_kw": (50.0, 120_000.0), "vessel_max_speed_knots": (5.0, 50.0)}
MAX_SPEED_RATIO = 1.3          # average speed may not exceed listed max speed by > 30 %
SHORT_ROUTE_KM = 50.0          # below this the evaluation found a ~30 % underestimate
# Average speed (route distance / ETA) limits of the average-speed method. On Baltic
# AIS voyages, fuel from the real speed profile divided by fuel at the average speed
# (straight-line basis, as the API sees it) had a median of 2.1-2.7 below 3 kn and
# 1.2-1.3 (p75 1.7-2.8) at 3-5 kn, against the calibrated 1.06-1.13 at 5 kn and above.
# See app/ml/reports/fuel_model_evaluation.md, section 7.
MIN_AVG_SPEED_KN = 3.0         # below: no estimate
LOW_AVG_SPEED_KN = 5.0         # below (and >= MIN): estimate with an underestimate warning


class FuelConfigUnavailable(Exception):
    pass


@lru_cache(maxsize=4)
def load_config(path: str = str(CONFIG_PATH)) -> dict:
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
        # Everything estimate_fuel reads without a default.
        if not all(config["profile_factor"]["_all"][k] > 0 for k in ("median", "p25", "p75")):
            raise ValueError("profile factors must be positive")
        for name in PLAUSIBLE:
            low, high = config["calibration_ranges"][name]
            if not low <= high:
                raise ValueError(f"invalid calibration range for {name}")
        config["method_version"]  # noqa: B018 - must be present
    except Exception as exc:
        raise FuelConfigUnavailable(f"{type(exc).__name__}: {exc}") from exc
    return config


def _positive(value) -> Optional[float]:
    """value as a positive finite float, or None."""
    number = safe_float(value)
    return number if number is not None and number > 0 else None


def sig(x: Optional[float], digits: int = 3) -> Optional[float]:
    """Round to significant figures (avoid false precision)."""
    if x is None or not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    return float(round(x, digits - 1 - int(math.floor(math.log10(abs(x))))))


def unavailable(reason: str, warnings: list[str], **extra) -> dict:
    return {
        "fuel_prediction_available": False, "fuel_prediction_source": None,
        "fuel_model_version": None, "fuel_consumption_tonnes": None, "fuel_consumption_kg": None,
        "fuel_consumption_per_nm": None, "fuel_consumption_per_hour": None,
        "fuel_main_engine_tonnes": None, "fuel_auxiliary_tonnes": None, "fuel_scope": None,
        "fuel_duration_hours_used": None, "fuel_average_speed_knots_used": None,
        "fuel_estimation_method": None, "fuel_uncertainty": None, "fuel_assumptions": [],
        "fuel_warnings": warnings, "fuel_unavailable_reason": reason, "weather_used_in_fuel": False,
        **extra,
    }


def _scenarios(engine_type, fuel_type, classes, cal):
    engines = [engine_type] if engine_type else list(ENGINE_TYPES)
    fuels = [fuel_type] if fuel_type else list(FUEL_TYPES)
    sfocs = [fm.SFOC_BASE[(e, f)] for e in engines for f in fuels]
    dafs = [fm.DAF[c] for c in classes]
    central = dict(sfoc_base=float(np.mean(sfocs)), hff=fm.HFF["central"], weather=fm.WEATHER["central"],
                   daf=float(np.mean(dafs)), k=cal["median"])
    low = dict(sfoc_base=min(sfocs), hff=fm.HFF["low"], weather=fm.WEATHER["low"], daf=min(dafs), k=cal["p25"])
    high = dict(sfoc_base=max(sfocs), hff=fm.HFF["high"], weather=fm.WEATHER["high"], daf=max(dafs), k=cal["p75"])
    return {"central": central, "low": low, "high": high}, fuels


def _me_kg(sc, hours, avg_kn, power, vmax):
    return sc["k"] * fm.me_fuel_average_speed_kg(hours, avg_kn, power, vmax, sc["sfoc_base"],
                                                 sc["hff"], sc["weather"], sc["daf"])


def estimate_fuel(
    route_distance_km: float,
    eta_hours: float,
    vessel_type: str,
    vessel_characteristics: Optional[dict] = None,
    engine_type: Optional[str] = None,
    fuel_type: Optional[str] = None,
    gross_tonnage: Optional[float] = None,
    teu_capacity: Optional[float] = None,
    eta_relative_error: Optional[float] = None,
    config_path: str = str(CONFIG_PATH),
) -> dict:
    """Return the fuel fields for the /route/eta response. Never raises for bad inputs."""
    warnings: list[str] = []
    api_type = (vessel_type or "").strip().lower()
    if api_type not in fm.API_TO_CLASSES:
        return unavailable("unsupported_vessel_type", [f"No fuel method mapping for vessel type '{vessel_type}'."])
    if engine_type is not None and engine_type not in ENGINE_TYPES:
        return unavailable("invalid_engine_type", [f"engine_type must be one of {ENGINE_TYPES}."])
    if fuel_type is not None and fuel_type not in FUEL_TYPES:
        return unavailable("invalid_fuel_type", [f"fuel_type must be one of {FUEL_TYPES}."])
    route_distance_km, eta_hours = _positive(route_distance_km), _positive(eta_hours)
    if route_distance_km is None or eta_hours is None:
        return unavailable("invalid_route_or_eta", ["Route distance and ETA must be positive."])

    chars = vessel_characteristics or {}
    power = clean_characteristic("power_kw", chars.get("power_kw"))
    vmax = clean_characteristic("vessel_max_speed_knots", chars.get("vessel_max_speed_knots"))
    missing = [n for n, v in (("power_kw", power), ("vessel_max_speed_knots", vmax)) if math.isnan(v)]
    if missing:
        return unavailable("missing_vessel_characteristics",
                           [f"Fuel cannot be estimated without valid {', '.join(missing)} "
                            "(installed main-engine power and listed maximum speed); no defaults are assumed."])
    for name, value in (("power_kw", power), ("vessel_max_speed_knots", vmax)):
        lo, hi = PLAUSIBLE[name]
        if not lo <= value <= hi:
            return unavailable("implausible_vessel_characteristics",
                               [f"{name}={value:g} is outside the plausible range {lo:g}-{hi:g}."],
                               fuel_outside_calibration_range=True)

    try:
        config = load_config(config_path)
    except FuelConfigUnavailable as exc:
        logger.warning("Fuel estimator config unavailable: %s", exc)
        return unavailable("fuel_config_unavailable", ["Fuel estimator calibration file is missing or unreadable."])

    hours = float(eta_hours)
    nm = route_distance_km / fm.KM_PER_NM
    avg_kn = nm / hours
    if avg_kn < MIN_AVG_SPEED_KN:
        return unavailable("average_speed_too_low",
                           [f"Average speed implied by route and ETA is {avg_kn:.2f} kn, below {MIN_AVG_SPEED_KN:g} kn. "
                            "At such speeds the voyage time is mostly waiting, anchoring or manoeuvring, or the main "
                            "engine would run at an unrealistically low load; on Baltic AIS voyages the average-speed "
                            "method underestimated fuel by a median factor of 2-2.7 here. Provide the planned sailing "
                            "speed (speed_knots) to get a fuel estimate."])
    low_speed = avg_kn < LOW_AVG_SPEED_KN
    if low_speed:
        warnings.append(f"Average speed {avg_kn:.2f} kn is below {LOW_AVG_SPEED_KN:g} kn: fuel may be underestimated. "
                        "On Baltic AIS voyages at 3-5 kn, fuel from the real speed profile was a median 1.2-1.3x "
                        "(upper quartile 1.7-2.8x) the average-speed estimate, because such voyages usually include "
                        "waiting or slow segments.")
    speed_ratio = avg_kn / vmax
    if speed_ratio > MAX_SPEED_RATIO:
        return unavailable("speed_inconsistent_with_vessel",
                           [f"Average speed implied by route and ETA ({avg_kn:.1f} kn) exceeds the listed maximum "
                            f"speed ({vmax:g} kn) by more than {int((MAX_SPEED_RATIO - 1) * 100)}%."])
    if speed_ratio > 1.0:
        warnings.append(f"Average speed {avg_kn:.1f} kn exceeds the listed maximum speed {vmax:g} kn; "
                        "engine load is capped at 98% MCR.")

    if route_distance_km < SHORT_ROUTE_KM:
        warnings.append(f"Route shorter than {SHORT_ROUTE_KM:g} km: harbour manoeuvring dominates and the "
                        "average-speed method underestimated the AIS-profile reference by ~30% on such voyages.")

    calibration = config["profile_factor"].get(api_type) or config["profile_factor"]["_all"]
    if api_type not in config["profile_factor"]:
        warnings.append(f"No AIS voyages of type '{api_type}' were available to calibrate the speed-profile "
                        "factor; the all-type factor is used.")
    outside = low_speed
    for name, value in (("power_kw", power), ("vessel_max_speed_knots", vmax)):
        lo, hi = config["calibration_ranges"][name]
        if not lo <= value <= hi:
            outside = True
            warnings.append(f"{name}={value:g} is outside the range of vessels used for calibration ({lo:g}-{hi:g}).")
    classes = fm.API_TO_CLASSES[api_type]
    scen, fuels = _scenarios(engine_type, fuel_type, classes, calibration)

    me = {k: _me_kg(sc, hours, avg_kn, power, vmax) for k, sc in scen.items()}

    # Auxiliary engines
    dwt = clean_characteristic("dwt", chars.get("dwt"))
    capacity = {"dwt": None if math.isnan(dwt) else dwt, "gt": _positive(gross_tonnage),
                "teu": _positive(teu_capacity)}
    ae_kw = [fm.ae_cruise_kw(c, capacity) for c in classes]
    if all(k is not None for k in ae_kw):
        sfc = [fm.AE_SFC[f] for f in fuels]
        ae = {"central": float(np.mean(ae_kw)) * float(np.mean(sfc)) * hours / 1000,
              "low": min(ae_kw) * min(sfc) * hours / 1000, "high": max(ae_kw) * max(sfc) * hours / 1000}
        scope = "main_and_auxiliary_engines"
    else:
        unit = fm.AE_CRUISE_KW[classes[0]][0]
        needed = {"dwt": "dwt", "gt": "gross_tonnage", "teu": "teu_capacity"}[unit]
        warnings.append(f"Auxiliary-engine fuel not included: the ICCT auxiliary power table for this ship class "
                        f"needs {needed}. The total covers the main engine only.")
        ae, scope = None, "main_engine_only"

    total = {k: me[k] + (ae[k] if ae else 0.0) for k in me}
    if not all(math.isfinite(v) and v >= 0 for v in total.values()):
        return unavailable("invalid_estimate", ["The fuel calculation produced an invalid value."])

    eta_range = None
    eta_relative_error = _positive(eta_relative_error)
    if eta_relative_error is not None and eta_relative_error >= 1:
        # A voyage 100 % shorter takes no time: no upper end can be calculated.
        warnings.append("The ETA error is 100% or more, so no range including it can be given.")
        eta_relative_error = None
    if eta_relative_error:
        # A longer voyage (slower) burns less main-engine fuel; combine it with the
        # low assumptions, and a shorter (faster) voyage with the high assumptions.
        q = float(eta_relative_error)
        ends = []
        for key, f in (("low", 1 + q), ("high", 1 - q)):
            h = hours * f
            ends.append(_me_kg(scen[key], h, nm / h, power, vmax) + (ae[key] * f if ae else 0.0))
        if nm / (hours * (1 - q)) > vmax:
            warnings.append(f"A {q:.0%} shorter voyage would need {nm / (hours * (1 - q)):.1f} kn, above the listed "
                            f"maximum {vmax:g} kn; the upper end of the ETA-error range is limited by the engine-load cap.")
        # The ETA-error range always contains the assumption range.
        eta_range = [sig(min(ends + [total["low"]]) / 1000), sig(max(ends + [total["high"]]) / 1000)]

    if len(classes) > 1:
        warnings.append(f"Vessel type '{api_type}' maps to several ICCT ship classes ({', '.join(classes)}); "
                        "their spread is included in the range.")
    if not engine_type or not fuel_type:
        warnings.append("Engine type and/or fuel type not given; SFOC spans "
                        f"{min(fm.SFOC_BASE[(e, f)] for e in ([engine_type] if engine_type else ENGINE_TYPES) for f in fuels):g}-"
                        f"{max(fm.SFOC_BASE[(e, f)] for e in ([engine_type] if engine_type else ENGINE_TYPES) for f in fuels):g} g/kWh.")

    c = scen["central"]
    return {
        "fuel_prediction_available": True,
        "fuel_prediction_source": "engineering_estimate",
        "fuel_model_version": config["method_version"],
        "fuel_consumption_tonnes": sig(total["central"] / 1000),
        "fuel_consumption_kg": sig(total["central"]),
        "fuel_consumption_per_nm": sig(total["central"] / nm),
        "fuel_consumption_per_hour": sig(total["central"] / hours),
        "fuel_main_engine_tonnes": sig(me["central"] / 1000),
        "fuel_auxiliary_tonnes": sig(ae["central"] / 1000) if ae else None,
        "fuel_scope": scope,
        "fuel_duration_hours_used": round(hours, 2),
        "fuel_average_speed_knots_used": round(avg_kn, 2),
        "fuel_estimation_method": ("ICCT/IMO bottom-up engineering method (Olmer et al. 2017): main-engine load from "
                                   "the cube of average speed over listed maximum speed, load-dependent SFOC, "
                                   "AIS-calibrated speed-profile factor. Not a trained ML model."),
        "fuel_uncertainty": {
            "assumption_range_tonnes": [sig(total["low"] / 1000), sig(total["high"] / 1000)],
            "range_including_eta_error_tonnes": eta_range,
            "eta_relative_error_used": None if eta_relative_error is None else round(float(eta_relative_error), 3),
            "interpretation": ("Low/high combine the published ranges of SFOC, hull fouling, weather and draught "
                               "factors and the inter-quartile range of the speed-profile factor. The range "
                               "including ETA error also moves the duration by the ETA model's typical relative "
                               "error (longer voyage with low assumptions, shorter with high). Neither is a "
                               "statistical confidence interval: no measured fuel data exists to derive one."),
        },
        "fuel_assumptions": [
            f"Main-engine load factor at average speed {avg_kn:.2f} kn / listed max {vmax:g} kn = "
            f"{float(fm.load_factor(avg_kn, vmax, c['hff'], c['weather'], c['daf'])):.3f}",
            f"SFOC base {c['sfoc_base']:g} g/kWh with the IMO load curve",
            f"Hull fouling factor {c['hff']}, weather factor {c['weather']}, draught factor {c['daf']:.3f}",
            f"Speed-profile factor {c['k']:.3f} (median for '{api_type}' AIS voyages)",
            "Installed power is assumed to be main-engine MCR; boilers are excluded",
            "Weather conditions from Open-Meteo are not used",
        ],
        "fuel_warnings": warnings,
        "fuel_unavailable_reason": None,
        "fuel_outside_calibration_range": outside,
        "weather_used_in_fuel": False,
    }


def _eta_error_for(eta_result: dict, config: dict) -> tuple[Optional[float], Optional[str]]:
    """Typical relative ETA error for the source that produced the ETA."""
    errors = config.get("eta_relative_error", {})
    if eta_result.get("prediction_source") == "ml":
        return errors.get(f"ml_{eta_result.get('model_variant')}"), None
    source = eta_result.get("speed_source")
    if source == "calibrated_from_ais":
        return errors.get("calibrated_baseline"), None
    return None, "ETA is based on the speed you supplied; its error is unknown and not included in the range."


def estimate_fuel_for_voyage(
    route_distance_km: float,
    eta_result: dict,
    vessel_type: str,
    vessel_characteristics: Optional[dict] = None,
    fuel_inputs: Optional[dict] = None,
    config_path: str = str(CONFIG_PATH),
    route_coordinates=None,
) -> dict:
    """Fuel fields for /route/eta from the ETA pipeline's result. Never raises."""
    try:
        fuel_inputs = fuel_inputs or {}
        if eta_result.get("speed_source") == "estimated":
            # Fixed default speeds (container 18 kn, oil tanker 13 kn, bulk 12 kn) made ETAs ~40% too short
            # on AIS voyages; fuel scales with 1/duration^2, so the estimate would be ~2-3x too high.
            return unavailable("eta_from_default_speed", [
                "The ETA for this request uses a fixed default speed, which underestimated AIS voyage durations "
                "by ~40% (median); a fuel estimate from it would be several times too high. Provide speed_knots "
                "(planned speed) to get a fuel estimate."])
        try:
            eta_error, note = _eta_error_for(eta_result, load_config(config_path))
        except FuelConfigUnavailable:
            eta_error, note = None, None
        result = estimate_fuel(
            route_distance_km=route_distance_km,
            eta_hours=eta_result.get("eta_hours"),
            vessel_type=vessel_type,
            vessel_characteristics=vessel_characteristics,
            engine_type=fuel_inputs.get("engine_type"),
            fuel_type=fuel_inputs.get("fuel_type"),
            gross_tonnage=fuel_inputs.get("gross_tonnage"),
            teu_capacity=fuel_inputs.get("teu_capacity"),
            eta_relative_error=eta_error,
            config_path=config_path,
        )
        if note and result["fuel_prediction_available"]:
            result["fuel_warnings"].append(note)
        if result["fuel_prediction_available"] and route_coordinates is not None and len(route_coordinates) == 2:
            # No correction is applied: this only reports the measured bias.
            result["fuel_warnings"].append(
                "The route is a single straight segment, so its distance may be shorter than the distance a ship "
                "actually sails (Baltic AIS tracks were a median 6% longer than the straight line). Fuel may be "
                "underestimated: on such Baltic routes it was a median 16% below the AIS-profile reference "
                "(about 55-60% below for containers and tankers). No correction is applied.")
        outside_region = bool(eta_result.get("outside_training_region"))
        if route_coordinates and len(route_coordinates) >= 2:
            box = load_config(config_path).get("calibration_region_bbox")
            if box:
                outside_region = outside_region or not all(
                    box["lat"][0] <= la <= box["lat"][1] and box["lon"][0] <= lo <= box["lon"][1]
                    for lo, la in (route_coordinates[0], route_coordinates[-1]))
        if result["fuel_prediction_available"] and outside_region:
            result["fuel_outside_calibration_range"] = True
            result["fuel_warnings"].append(
                "Route endpoints are outside the Baltic Sea: the speed-profile factor and the ETA were calibrated "
                "on Baltic AIS voyages only. The ICCT method itself is global, but this estimate is less reliable.")
            if eta_result.get("speed_source") == "calibrated_from_ais":
                result["fuel_warnings"].append(
                    "The ETA uses the median Baltic speed for this vessel type; providing speed_knots is recommended.")
        return result
    except Exception as exc:  # noqa: BLE001 - fuel must never break route/ETA
        logger.exception("Fuel estimation failed")
        return unavailable("fuel_estimation_error", [f"Fuel estimation failed: {type(exc).__name__}."])
