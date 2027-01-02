import uuid

from app.ml.features.route_segmenter import segment_route
from app.ml.features.feature_extractor import extract_route_features
from app.ml.eta.route_weather import fetch_route_weather
from app.ml.features.route_relative_features import (
    engineer_route_relative_features
)
from app.ml.eta.eta_model import predict_eta
from app.ml.fuel.fuel_estimator import estimate_fuel_for_voyage
from app.services.risk import assess_route_risk


# Keys of environmental_summary, in the order they are returned.
ENVIRONMENTAL_SUMMARY_KEYS = (
    "avg_wind_speed_ms",
    "avg_wind_along_route_ms",
    "avg_current_velocity_ms",
    "avg_current_along_route_ms",
    "avg_wave_height_m",
    "avg_sea_surface_temperature_c",
    # Worst single segment: an average over a long route hides a short, dangerous stretch.
    "max_wind_speed_ms",
    "max_current_velocity_ms",
    "max_wave_height_m",
)


def _validate_route(route_coordinates, total_distance_km):
    if not route_coordinates or len(route_coordinates) < 2:
        raise ValueError("A valid route with at least two coordinates is required.")

    if total_distance_km <= 0:
        raise ValueError("Route distance must be greater than zero.")


def _segments(route_coordinates):
    """Divide the route into smaller segments (the unit for weather lookups)."""
    return segment_route(
        route_coordinates,
        max_segment_km=50.0
    )


def _environment_for_segments(segments, ship_limits=None):
    """Weather lookup and environmental summary for already computed segments.
    Never raises because of Open-Meteo: failures are reported in the weather_* fields."""

    # Extract coordinates and midpoint features
    route_features = extract_route_features(segments)

    # Fetch environmental conditions for these segments.
    # Never raises: if Open-Meteo fails, the fields are None and
    # weather_info reports what is missing. The ETA does not depend on it.
    environmental_records, weather_info = fetch_route_weather(
        route_features
    )

    # Calculate route-relative environmental features
    engineered_records = [
        engineer_route_relative_features(record)
        for record in environmental_records
    ]

    # Calculate environmental summary
    # (None when no segment has the value; segments without it are left out, not counted as 0)
    def observed(column):
        return [
            record[column]
            for record in engineered_records
            if record.get(column) is not None
        ]

    def average(column):
        values = observed(column)
        return round(sum(values) / len(values), 4) if values else None

    def highest(column):
        return round(max(observed(column)), 4) if observed(column) else None

    environmental_summary = {
        "avg_wind_speed_ms": average("wind_speed_10m"),
        "avg_wind_along_route_ms": average("wind_along_route_ms"),
        "avg_current_velocity_ms": average("ocean_current_velocity"),
        "avg_current_along_route_ms": average("current_along_route_ms"),
        "avg_wave_height_m": average("wave_height"),
        "avg_sea_surface_temperature_c": average("sea_surface_temperature"),
        "max_wind_speed_ms": highest("wind_speed_10m"),
        "max_current_velocity_ms": highest("ocean_current_velocity"),
        "max_wave_height_m": highest("wave_height"),
    }
    route_risk = assess_route_risk(environmental_records, **(ship_limits or {}))
    return environmental_summary, {**weather_info, "route_risk": route_risk}


def _eta_and_fuel(
    route_coordinates,
    total_distance_km,
    vessel_type,
    speed_knots,
    vessel_characteristics,
    ice_class,
    departure_time,
    fuel_inputs,
):
    """ETA (ML model with baseline fallback) and the engineering fuel estimate.
    Neither uses weather."""

    # Predict the ETA (ML model with baseline fallback)
    eta_result = predict_eta(
        route_coordinates=route_coordinates,
        route_distance_km=total_distance_km,
        vessel_type=vessel_type,
        speed_knots=speed_knots,
        vessel_characteristics=vessel_characteristics,
        ice_class=ice_class,
        departure_time=departure_time,
    )

    # Engineering fuel estimate from the route distance and this ETA.
    # Never raises: failures are reported in the fuel_* fields.
    fuel_result = estimate_fuel_for_voyage(
        route_distance_km=total_distance_km,
        eta_result=eta_result,
        vessel_type=vessel_type,
        vessel_characteristics=vessel_characteristics,
        fuel_inputs=fuel_inputs,
        route_coordinates=route_coordinates,
    )
    return eta_result, fuel_result


def _new_voyage_id():
    return "VQ-" + uuid.uuid4().hex[:10].upper()


def predict_dynamic_route_eta(
    route_coordinates,
    total_distance_km,
    vessel_type,
    speed_knots=None,
    vessel_characteristics=None,
    ice_class=None,
    departure_time=None,
    fuel_inputs=None,
):
    """
    Generate an ETA prediction using a newly generated backend route.
    No previously saved route CSV is required.

    The ETA comes from the ML model (version 1) when it applies, otherwise
    from the baseline; see app/ml/eta/eta_model.py for the rules. The
    environmental summary is returned for information and is not an input to
    the version 1 model.

    This is the single-request pipeline (POST /route/eta, /route/options). The
    two-phase endpoints use predict_route_eta_and_fuel (phase 1) and
    analyze_route_environment (phase 2), which run exactly the same steps.
    """

    _validate_route(route_coordinates, total_distance_km)

    segments = _segments(route_coordinates)
    environmental_summary, weather_info = _environment_for_segments(segments)
    eta_result, fuel_result = _eta_and_fuel(
        route_coordinates, total_distance_km, vessel_type, speed_knots,
        vessel_characteristics, ice_class, departure_time, fuel_inputs,
    )

    return {
        "voyage_id": _new_voyage_id(),
        "total_segments": len(segments),
        **eta_result,
        "environmental_summary": environmental_summary,
        **weather_info,
        **fuel_result,
    }


def predict_route_eta_and_fuel(
    route_coordinates,
    total_distance_km,
    vessel_type,
    speed_knots=None,
    vessel_characteristics=None,
    ice_class=None,
    departure_time=None,
    fuel_inputs=None,
):
    """
    Phase 1 of the two-phase flow: the same ETA and fuel steps as
    predict_dynamic_route_eta, without the weather lookup (which neither uses).
    The weather fields are returned as "pending"; analyze_route_environment fills them.
    """

    _validate_route(route_coordinates, total_distance_km)

    segments = _segments(route_coordinates)
    eta_result, fuel_result = _eta_and_fuel(
        route_coordinates, total_distance_km, vessel_type, speed_knots,
        vessel_characteristics, ice_class, departure_time, fuel_inputs,
    )

    return {
        "voyage_id": _new_voyage_id(),
        "total_segments": len(segments),
        **eta_result,
        **pending_environment(),
        **fuel_result,
    }


def pending_environment():
    """Weather fields of a route whose environmental analysis has not run yet."""
    return {
        "environmental_summary": {key: None for key in ENVIRONMENTAL_SUMMARY_KEYS},
        "weather_status": "pending",
        "weather_available": False,
        "weather_sources": {},
        "weather_warnings": [],
        "route_risk": None,
    }


def analyze_route_environment(route_coordinates, total_distance_km, ship_limits=None):
    """
    Phase 2 of the two-phase flow: the weather lookup and environmental summary of
    predict_dynamic_route_eta, for a route that has already been generated. Does not
    route, predict an ETA or estimate fuel. Never raises because of Open-Meteo.
    ship_limits: optional max_wave_height_m and max_wind_speed_ms for the risk assessment.
    """

    _validate_route(route_coordinates, total_distance_km)

    segments = _segments(route_coordinates)
    environmental_summary, weather_info = _environment_for_segments(segments, ship_limits)
    return {
        "total_segments": len(segments),
        "environmental_summary": environmental_summary,
        **weather_info,
    }
