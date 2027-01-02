from datetime import datetime
from typing import Annotated, List, Tuple, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator

Longitude = Annotated[float, Field(ge=-180.0, le=180.0)]
Latitude = Annotated[float, Field(ge=-90.0, le=90.0)]


class Coordinate(BaseModel):
    lon: float = Field(..., description="Longitude in decimal degrees between -180.0 and 180.0")
    lat: float = Field(..., description="Latitude in decimal degrees between -90.0 and 90.0")

    @field_validator("lon")
    @classmethod
    def validate_lon(cls, v: float) -> float:
        if not (-180.0 <= v <= 180.0):
            raise ValueError(f"Longitude {v} must be between -180.0 and 180.0")
        return v

    @field_validator("lat")
    @classmethod
    def validate_lat(cls, v: float) -> float:
        if not (-90.0 <= v <= 90.0):
            raise ValueError(f"Latitude {v} must be between -90.0 and 90.0")
        return v


class RouteRequest(BaseModel):
    origin: Coordinate
    destination: Coordinate
    refinement_level: int = Field(
        default=1,
        ge=1,
        le=3,
        description="Regional refinement level (1: coarse regional, 2: medium, 3: high)"
    )


class RouteResponse(BaseModel):
    route_found: bool
    coordinates: List[Tuple[float, float]] = Field(
        default_factory=list,
        description="Ordered sequence of (lon, lat) coordinates defining the computed route"
    )
    total_distance_km: float
    global_nodes_count: int
    global_edges_count: int
    regional_nodes_count: int
    regional_edges_count: int
    refinement_level_reached: int
    traversed_chokepoints: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    error_detail: Optional[str] = None

# Define validated request and response schemas for dynamic route-based ETA prediction.
class RouteETARequest(BaseModel):
    origin: Coordinate
    destination: Coordinate

    refinement_level: int = Field(
        default=1,
        ge=1,
        le=3
    )

    vessel_type: str = Field(
        ...,
        description="container, bulk_cargo, oil_tanker, general_cargo, passenger or ro_ro"
    )

    speed_knots: Optional[float] = Field(
        default=None,
        gt=0,
        allow_inf_nan=False,
        description="Optional vessel speed in knots. When given, the baseline "
                    "formula with this speed is used instead of the ML model."
    )

    # Optional vessel characteristics for the ML model. The full model is used
    # only when all five are given; otherwise the basic model is used. No
    # default values are invented for missing characteristics.
    dwt: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="Deadweight tonnage (t)")
    power_kw: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="Installed engine power (kW)")
    draft_m: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="Listed draught (m)")
    breadth_m: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False, description="Beam (m)")
    vessel_max_speed_knots: Optional[float] = Field(
        default=None, gt=0, allow_inf_nan=False, description="Listed maximum speed (kn), not service speed")
    ice_class: Optional[str] = Field(
        default=None, description="Finnish-Swedish ice class: IAS, IA, IB, IC, II or III")
    departure_time: Optional[datetime] = Field(
        default=None, description="Planned departure (ISO 8601). Defaults to the request time.")

    # Optional inputs for the engineering fuel estimate. Fuel also needs
    # power_kw and vessel_max_speed_knots above; without them no estimate is made.
    engine_type: Optional[str] = Field(
        default=None, description="slow_speed (2-stroke) or medium_speed (4-stroke) main engine")
    fuel_type: Optional[str] = Field(
        default=None, description="distillate (MGO/MDO) or residual (HFO)")
    gross_tonnage: Optional[float] = Field(
        default=None, gt=0, allow_inf_nan=False, description="Gross tonnage; needed for auxiliary fuel of passenger and ro_ro ships")
    teu_capacity: Optional[float] = Field(
        default=None, gt=0, allow_inf_nan=False, description="TEU capacity; needed for auxiliary fuel of container ships")

    @field_validator("engine_type")
    @classmethod
    def validate_engine_type(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip().lower()
        if v not in ("slow_speed", "medium_speed"):
            raise ValueError("engine_type must be slow_speed or medium_speed")
        return v

    @field_validator("fuel_type")
    @classmethod
    def validate_fuel_type(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip().lower()
        if v not in ("distillate", "residual"):
            raise ValueError("fuel_type must be distillate or residual")
        return v

    @field_validator("vessel_type")
    @classmethod
    def validate_vessel_type(cls, v: str) -> str:
        v = v.strip().lower()

        allowed = ("container", "bulk_cargo", "oil_tanker",
                   "general_cargo", "passenger", "ro_ro")
        if v not in allowed:
            raise ValueError("Vessel type must be one of: " + ", ".join(allowed))

        return v

    @field_validator("ice_class")
    @classmethod
    def validate_ice_class(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip().upper()
        if v not in ("IAS", "IA", "IB", "IC", "II", "III"):
            raise ValueError("ice_class must be one of IAS, IA, IB, IC, II, III")
        return v


class RouteRisk(BaseModel):
    """Weather risk by fixed rules (app/services/risk.py). Not a prediction or a probability."""
    level: str = Field(description="Level of the worst segment: low, moderate, high, severe or unknown")
    complete: bool = Field(description="False when wind or waves are missing for a segment; the real level may be higher")
    distance_km_by_level: Dict[str, float]
    elevated_segment_count: int = Field(description="Segments that are moderate or worse")
    worst_segments: List[Dict[str, Any]] = Field(description="Up to 10 elevated segments, worst first")


class RouteETAResponse(BaseModel):
    route_found: bool

    coordinates: List[Tuple[float, float]] = Field(
        default_factory=list
    )

    total_distance_km: float
    global_nodes_count: int
    global_edges_count: int
    regional_nodes_count: int
    regional_edges_count: int
    refinement_level_reached: int

    traversed_chokepoints: List[str] = Field(
        default_factory=list
    )

    warnings: List[str] = Field(
        default_factory=list
    )

    voyage_id: str
    total_segments: int
    vessel_type: str
    speed_knots: float
    speed_source: str
    eta_hours: float
    eta_days: float
    environmental_summary: Dict[str, Optional[float]]

    # ETA provenance (added for the ML model; all optional with defaults).
    prediction_source: str = Field(default="baseline", description="ml or baseline")
    model_version: Optional[str] = None
    model_variant: Optional[str] = Field(default=None, description="full or basic")
    predicted_effective_speed_knots: Optional[float] = Field(
        default=None, description="ML speed over the straight-line distance")
    eta_distance_basis: str = Field(default="navigable_route",
                                    description="straight_line or navigable_route")
    eta_distance_km: Optional[float] = None
    outside_training_range: bool = False
    outside_training_region: bool = False
    fallback_reason: Optional[str] = None
    weather_used_in_eta: bool = False
    eta_notes: List[str] = Field(default_factory=list)

    # Weather (Open-Meteo) availability for environmental_summary. A weather
    # failure no longer fails the request; it is reported here instead.
    weather_status: str = Field(default="complete",
                                description="complete, partial or unavailable")
    weather_available: bool = True
    weather_sources: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    weather_warnings: List[str] = Field(default_factory=list)
    route_risk: Optional[RouteRisk] = Field(default=None, description="null until the weather is known")

    # Fuel (engineering estimate, not an ML model). All optional; null when the
    # estimate is unavailable, with fuel_unavailable_reason explaining why.
    fuel_prediction_available: bool = False
    fuel_prediction_source: Optional[str] = Field(default=None, description="engineering_estimate")
    fuel_model_version: Optional[str] = None
    fuel_consumption_tonnes: Optional[float] = None
    fuel_consumption_kg: Optional[float] = None
    fuel_consumption_per_nm: Optional[float] = Field(default=None, description="kg per nautical mile")
    fuel_consumption_per_hour: Optional[float] = Field(default=None, description="kg per hour")
    fuel_main_engine_tonnes: Optional[float] = None
    fuel_auxiliary_tonnes: Optional[float] = None
    fuel_scope: Optional[str] = Field(default=None,
                                      description="main_engine_only or main_and_auxiliary_engines")
    fuel_duration_hours_used: Optional[float] = None
    fuel_average_speed_knots_used: Optional[float] = None
    fuel_estimation_method: Optional[str] = None
    fuel_uncertainty: Optional[Dict[str, Any]] = None
    fuel_assumptions: List[str] = Field(default_factory=list)
    fuel_warnings: List[str] = Field(default_factory=list)
    fuel_unavailable_reason: Optional[str] = None
    fuel_outside_calibration_range: bool = False
    weather_used_in_fuel: bool = False



class RouteDebugResponse(RouteResponse):
    debug: Optional[Dict[str, Any]] = None


class HealthResponse(BaseModel):
    status: str = Field(description="healthy, or degraded when the map data or graph cannot be used")
    data_loaded: bool
    features_count: int
    graph_loaded: bool
    graph_nodes: int
    graph_edges: int
    supported_chokepoints: List[str]
    unsupported_chokepoints: List[str]


class LivenessResponse(BaseModel):
    status: str = "alive"


class ReadinessResponse(BaseModel):
    status: str = Field(description="ready or not_ready")
    checks: Dict[str, bool]


class RootResponse(BaseModel):
    app_name: str
    version: str
    status: str
    supported_functionality: List[str]


class RouteOptionMeta(BaseModel):
    kind: str = Field(description="primary, avoid_chokepoint or penalty")
    label: str
    avoided_chokepoint: Optional[str] = None
    is_shortest: bool = Field(description="shortest final (refined) distance of the returned routes")
    distance_ratio: float = Field(description="distance / shortest returned distance")
    different_share: Optional[float] = Field(
        default=None, description="smallest share of the route lying > 60 km from another returned route")
    validation: str = Field(description="passed, flagged or unverified (flagged/unverified: route A only; "
                                        "flagged alternatives are discarded)")


class RouteOptionResponse(RouteETAResponse):
    route_option: RouteOptionMeta


class DiscardedRouteCandidate(BaseModel):
    kind: str
    label: str
    reason: str


class RouteOptionsComparison(BaseModel):
    eta_basis: str = Field(description="planned_speed, vessel_type_speed, straight_line or mixed")
    eta_comparable: bool
    fuel_comparable: bool
    environment_comparable: bool
    lowest_weather_risk_route: Optional[int] = Field(
        default=None, description="Index of the route with the lowest weather risk; null when unknown or equal")
    notes: List[str] = Field(default_factory=list)


class RouteOptionsResponse(BaseModel):
    """Up to three genuinely different routes. routes[0] is the same route POST /route/eta returns."""
    routes: List[RouteOptionResponse]
    note: Optional[str] = None
    limitations: List[str] = Field(default_factory=list)
    discarded: List[DiscardedRouteCandidate] = Field(default_factory=list)
    comparison: RouteOptionsComparison


# ---- Two-phase flow: POST /route/plan, then POST /route/analysis per route ----

class RoutePlanOption(RouteOptionResponse):
    """A route option with ETA and fuel; weather_status is "pending" until /route/analysis runs."""
    route_signature: str = Field(description="Server signature of voyage_id, coordinates and distance; "
                                             "send it back to POST /route/analysis")


class RoutePlanResponse(BaseModel):
    """Phase 1: the same routes, ETA, fuel and comparison as POST /route/options, without
    the weather lookup. environment_comparable is false until every route's weather is known."""
    routes: List[RoutePlanOption]
    note: Optional[str] = None
    limitations: List[str] = Field(default_factory=list)
    discarded: List[DiscardedRouteCandidate] = Field(default_factory=list)
    comparison: RouteOptionsComparison
    analysis_endpoint: str = "/route/analysis"


class RouteAnalysisRequest(BaseModel):
    """Phase 2: one route exactly as POST /route/plan returned it."""
    voyage_id: str = Field(..., min_length=1, max_length=64)
    route_signature: str = Field(..., min_length=1, max_length=128)
    coordinates: List[Tuple[Longitude, Latitude]] = Field(..., min_length=2, max_length=5000)
    total_distance_km: float = Field(..., gt=0, allow_inf_nan=False)


class RouteAnalysisResponse(BaseModel):
    """Weather fields for one route; the route, ETA and fuel are not recomputed."""
    voyage_id: str
    route_signature: str
    total_segments: int
    environmental_summary: Dict[str, Optional[float]]
    weather_status: str = Field(description="complete, partial or unavailable")
    weather_available: bool
    weather_sources: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    weather_warnings: List[str] = Field(default_factory=list)
    route_risk: Optional[RouteRisk] = Field(default=None, description="null until the weather is known")
