import logging
import threading
import time
from typing import Any, Dict, List, Tuple

from fastapi import APIRouter, HTTPException, Response, status

from app.api.errors import api_errors
from app.api.schemas import (
    HealthResponse,
    LivenessResponse,
    ReadinessResponse,
    RootResponse,
    RouteAnalysisRequest,
    RouteAnalysisResponse,
    RouteDebugResponse,
    RouteETARequest,
    RouteETAResponse,
    RouteOptionsResponse,
    RoutePlanResponse,
    RouteRequest,
    RouteResponse,
)
from app.core.config import settings
from app.core.observability import request_metrics
from app.geo.data_loader import data_loader
from app.geo.spatial_index import spatial_index
from app.ml.eta import route_weather
from app.ml.eta.dynamic_eta_pipeline import (
    analyze_route_environment,
    predict_dynamic_route_eta,
    predict_route_eta_and_fuel,
)
from app.routing.chokepoints import get_supported_chokepoints, get_unsupported_chokepoints
from app.routing.global_graph import global_graph
from app.services.alternative_routes import calculate_route_options, compare_route_results
from app.services.monitoring import voyage_monitor
from app.services.route_signature import sign_route, verify_route
from app.services.routing_service import routing_service

logger = logging.getLogger(__name__)
router = APIRouter()

NO_ROUTE_DETAIL = "No valid maritime route found."


def _ends(request: RouteRequest | RouteETARequest) -> Dict[str, Any]:
    """Origin, destination and refinement level as calculate_route arguments."""
    return {
        "origin": (request.origin.lon, request.origin.lat),
        "destination": (request.destination.lon, request.destination.lat),
        "refinement_level": request.refinement_level,
    }


def _eta_inputs(request: RouteETARequest, route: Dict[str, Any]) -> Dict[str, Any]:
    """Arguments of the ETA and fuel pipeline for one route."""
    return {
        "route_coordinates": route["coordinates"],
        "total_distance_km": route["total_distance_km"],
        "vessel_type": request.vessel_type,
        "speed_knots": request.speed_knots,
        "vessel_characteristics": {
            "dwt": request.dwt,
            "power_kw": request.power_kw,
            "draft_m": request.draft_m,
            "breadth_m": request.breadth_m,
            "vessel_max_speed_knots": request.vessel_max_speed_knots,
        },
        "ice_class": request.ice_class,
        "departure_time": request.departure_time,
        "fuel_inputs": {
            "engine_type": request.engine_type,
            "fuel_type": request.fuel_type,
            "gross_tonnage": request.gross_tonnage,
            "teu_capacity": request.teu_capacity,
        },
    }


def _require_route(route: Dict[str, Any] | None) -> None:
    if not route or not route.get("route_found"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(route or {}).get("error_detail") or NO_ROUTE_DETAIL,
        )


def _route_options(request: RouteETARequest) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    options = calculate_route_options(**_ends(request))
    routes = options["routes"]
    _require_route(routes[0] if routes else None)
    return options, routes


@router.get("/", response_model=RootResponse)
def get_root():
    """Return API metadata, status, and supported functionality."""
    return RootResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        status="online",
        supported_functionality=[
            "Global maritime shortest-path routing (Dijkstra / A*)",
            "Geodesic distance calculation on WGS84 ellipsoid",
            "Geometric validation against 1.2 GB OpenStreetMap water polygons",
            "Regional corridor route refinement without global graph blowup",
            "Narrow-strait and canal navigation (Suez Canal, Malacca, Hormuz, Dover, Gibraltar, Bab-el-Mandeb)",
            "Chokepoint dataset limitation reporting (Panama Canal freshwater locks)",
            "Line-of-sight nautical route smoothing and shortcutting",
            "Comprehensive route debugging and diagnostics"
        ]
    )


@router.get("/health", response_model=HealthResponse)
def get_health():
    """Return application health, data load status, and graph dimensions.

    Loads the map data first if startup has not. Use /health/live and /health/ready for
    frequent probes: they never load anything."""
    features_count = graph_nodes = graph_edges = 0
    try:
        features_count = len(data_loader.geometries)
        graph = global_graph.graph
        graph_nodes, graph_edges = graph.number_of_nodes(), graph.number_of_edges()
    except Exception:  # noqa: BLE001 - reporting the problem is the purpose of this endpoint
        logger.exception("Health check: map data or routing graph unavailable")

    data_loaded, graph_loaded = features_count > 0, graph_nodes > 0
    return HealthResponse(
        status="healthy" if data_loaded and graph_loaded else "degraded",
        data_loaded=data_loaded,
        features_count=features_count,
        graph_loaded=graph_loaded,
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        supported_chokepoints=list(get_supported_chokepoints()),
        unsupported_chokepoints=list(get_unsupported_chokepoints()),
    )


@router.get("/health/live", response_model=LivenessResponse)
def get_liveness():
    """The process is running and answers requests."""
    return LivenessResponse()


@router.get("/health/ready", response_model=ReadinessResponse,
            responses={503: {"model": ReadinessResponse, "description": "Not ready to calculate routes"}})
def get_readiness(response: Response):
    """200 once routes can be calculated without loading anything first, otherwise 503."""
    checks = {"spatial_index": spatial_index.is_ready, "routing_graph": global_graph.is_loaded}
    ready = all(checks.values())
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ready" if ready else "not_ready", checks=checks)


@router.get("/metrics")
def get_metrics() -> Dict[str, Any]:
    """Request counts and durations, weather cache and provider counters, and monitoring state, for this process."""
    return {**request_metrics.snapshot(), "weather": route_weather.metrics(),
            "voyage_monitor": voyage_monitor.metrics()}


@router.post("/route", response_model=RouteResponse)
def calculate_route(request: RouteRequest):
    """Compute the shortest maritime route between origin and destination."""
    with api_errors("Routing"):
        return RouteResponse(**routing_service.calculate_route(**_ends(request)))


@router.post("/route/eta", response_model=RouteETAResponse)
def calculate_route_with_eta(request: RouteETARequest):
    """Generate a maritime route and dynamically predict its ETA."""
    with api_errors("Route ETA"):
        route = routing_service.calculate_route(**_ends(request))
        _require_route(route)
        return RouteETAResponse(**{**route, **predict_dynamic_route_eta(**_eta_inputs(request, route))})


@router.post("/route/debug", response_model=RouteDebugResponse)
def calculate_route_debug(request: RouteRequest):
    """Compute maritime route and return comprehensive diagnostic development data."""
    with api_errors("Routing debug"):
        return RouteDebugResponse(**routing_service.calculate_route(**_ends(request), include_debug=True))


# Pause between the route options' weather lookups (Open-Meteo rate limits).
OPTIONS_WEATHER_PAUSE_S = 1.0


@router.post("/route/options", response_model=RouteOptionsResponse)
def calculate_route_options_with_eta(request: RouteETARequest):
    """Up to three genuinely different routes, each with ETA, weather and fuel as in POST /route/eta.

    Additive endpoint: routes[0] is computed exactly like POST /route/eta. Every route goes
    through the unchanged ETA / weather / fuel pipeline with the same request inputs.
    """
    with api_errors("Route options"):
        options, routes = _route_options(request)

        # One route at a time: each pipeline run makes its own Open-Meteo requests, and
        # running them in parallel caused rate limiting (HTTP 429) and uneven coverage.
        results = []
        for i, route in enumerate(routes):
            if i:
                time.sleep(OPTIONS_WEATHER_PAUSE_S)
            results.append({**route, **predict_dynamic_route_eta(**_eta_inputs(request, route))})
        return RouteOptionsResponse(
            routes=results,
            note=options["note"],
            limitations=options["limitations"],
            discarded=options["discarded"],
            comparison=compare_route_results(results),
        )


# ---- Two-phase flow --------------------------------------------------------
# Phase 1, POST /route/plan: routes, alternatives, ETA, fuel and comparison, exactly as
#   POST /route/options computes them, but without the Open-Meteo lookup (neither the ETA
#   model, the fuel estimate nor the route comparison uses weather). Each route is signed.
# Phase 2, POST /route/analysis: the weather lookup for ONE signed route from phase 1. It
#   never routes: it takes the coordinates phase 1 returned and checks their signature.
# The existing endpoints above are unchanged.

# Weather lookups from /route/analysis run one at a time across all clients, with the
# same pause between them as /route/options, so phase 2 cannot cause more Open-Meteo
# traffic at once than the single-request flow did.
_ANALYSIS_WEATHER_LOCK = threading.Lock()
_last_analysis_end = 0.0

# Each request waiting for that lock occupies one of the server's shared worker threads,
# so only a few may queue. The rest are turned away at once, leaving threads free for
# /health, /route/plan and the other endpoints.
ANALYSIS_MAX_QUEUED = 8
_ANALYSIS_SLOTS = threading.BoundedSemaphore(ANALYSIS_MAX_QUEUED)

_ENV_INCOMPLETE_NOTE = "Environmental snapshots are incomplete"


@router.post("/route/plan", response_model=RoutePlanResponse)
def plan_route_options(request: RouteETARequest):
    """Phase 1: the same routes, ETA, fuel and comparison as POST /route/options, returned
    without waiting for weather. Each route's weather_status is "pending"; send each route
    (voyage_id, route_signature, coordinates, total_distance_km) to POST /route/analysis."""
    with api_errors("Route plan"):
        options, routes = _route_options(request)
        results = [{**route, **predict_route_eta_and_fuel(**_eta_inputs(request, route))} for route in routes]

        comparison = compare_route_results(results)
        # Weather is not known yet: the "incomplete" note would be premature. The client
        # works out environment_comparable once every route's analysis has finished.
        comparison["notes"] = [n for n in comparison["notes"] if not n.startswith(_ENV_INCOMPLETE_NOTE)]

        for r in results:
            r["route_signature"] = sign_route(r["voyage_id"], r["coordinates"], r["total_distance_km"])

        return RoutePlanResponse(
            routes=results,
            note=options["note"],
            limitations=options["limitations"],
            discarded=options["discarded"],
            comparison=comparison,
        )


@router.post("/route/analysis", response_model=RouteAnalysisResponse)
def analyze_route(request: RouteAnalysisRequest):
    """Phase 2: weather and sea conditions for one route returned by POST /route/plan.
    Rejects (409) a route whose signature does not match. Never generates a route; a weather
    failure is reported in the weather_* fields, not as an error."""
    global _last_analysis_end
    coords = [(float(lon), float(lat)) for lon, lat in request.coordinates]
    if not verify_route(request.route_signature, request.voyage_id, coords, request.total_distance_km):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This route does not match a route planned by this server (it was changed, belongs to "
                   "another voyage, or was planned before the server restarted). Plan the route again to "
                   "load its weather.",
        )
    if not _ANALYSIS_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Weather analysis is busy. Try again in a few seconds.",
            headers={"Retry-After": "10"},
        )
    try:
        with api_errors("Route analysis"):
            with _ANALYSIS_WEATHER_LOCK:
                wait = OPTIONS_WEATHER_PAUSE_S - (time.monotonic() - _last_analysis_end)
                if _last_analysis_end and wait > 0:
                    time.sleep(wait)
                try:
                    env = analyze_route_environment(coords, request.total_distance_km)
                finally:
                    _last_analysis_end = time.monotonic()
            return RouteAnalysisResponse(
                voyage_id=request.voyage_id,
                route_signature=request.route_signature,
                **env,
            )
    finally:
        _ANALYSIS_SLOTS.release()
