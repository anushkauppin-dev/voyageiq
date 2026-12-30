import logging
from fastapi import APIRouter, HTTPException, status
from app.core.config import settings
from app.api.schemas import (
    RootResponse,
    HealthResponse,
    RouteRequest,
    RouteResponse,
    RouteETARequest,
    RouteETAResponse,
    RouteDebugResponse,
    RouteOptionsResponse,
)
import time
from app.services.alternative_routes import calculate_route_options, compare_route_results

from app.ml.eta.dynamic_eta_pipeline import (
    predict_dynamic_route_eta
)
from app.geo.data_loader import data_loader
from app.geo.spatial_index import spatial_index
from app.routing.global_graph import global_graph
from app.routing.chokepoints import get_supported_chokepoints, get_unsupported_chokepoints
from app.services.routing_service import routing_service

logger = logging.getLogger(__name__)
router = APIRouter()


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
    """Return application health, data load status, and graph dimensions."""
    geoms = data_loader.geometries
    data_loaded = (geoms is not None and len(geoms) > 0)
    features_count = len(geoms) if data_loaded else 0

    g = global_graph.graph
    graph_loaded = (g is not None)
    graph_nodes = g.number_of_nodes() if graph_loaded else 0
    graph_edges = g.number_of_edges() if graph_loaded else 0

    supported = list(get_supported_chokepoints().keys())
    unsupported = list(get_unsupported_chokepoints().keys())

    return HealthResponse(
        status="healthy",
        data_loaded=data_loaded,
        features_count=features_count,
        graph_loaded=graph_loaded,
        graph_nodes=graph_nodes,
        graph_edges=graph_edges,
        supported_chokepoints=supported,
        unsupported_chokepoints=unsupported
    )


@router.post("/route", response_model=RouteResponse)
def calculate_route(request: RouteRequest):
    """Compute the shortest maritime route between origin and destination."""
    try:
        origin_pt = (request.origin.lon, request.origin.lat)
        dest_pt = (request.destination.lon, request.destination.lat)

        result = routing_service.calculate_route(
            origin=origin_pt,
            destination=dest_pt,
            refinement_level=request.refinement_level,
            include_debug=False
        )
        return RouteResponse(**result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.exception("Error computing route")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Routing internal error: {str(e)}"
        )


@router.post("/route/eta", response_model=RouteETAResponse)
def calculate_route_with_eta(request: RouteETARequest):
    """Generate a maritime route and dynamically predict its ETA."""

    try:
        origin_pt = (request.origin.lon, request.origin.lat)
        dest_pt = (request.destination.lon, request.destination.lat)

        # 1. Generate the maritime route using the existing backend
        route_result = routing_service.calculate_route(
            origin=origin_pt,
            destination=dest_pt,
            refinement_level=request.refinement_level,
            include_debug=False
        )

        # 2. Stop if the backend cannot find a valid route
        if not route_result.get("route_found"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=route_result.get(
                    "error_detail",
                    "No valid maritime route found."
                )
            )

        # 3. Run the dynamic ML ETA pipeline
        eta_result = predict_dynamic_route_eta(
            route_coordinates=route_result["coordinates"],
            total_distance_km=route_result["total_distance_km"],
            vessel_type=request.vessel_type,
            speed_knots=request.speed_knots,
            vessel_characteristics={
                "dwt": request.dwt,
                "power_kw": request.power_kw,
                "draft_m": request.draft_m,
                "breadth_m": request.breadth_m,
                "vessel_max_speed_knots": request.vessel_max_speed_knots,
            },
            ice_class=request.ice_class,
            departure_time=request.departure_time,
            fuel_inputs={
                "engine_type": request.engine_type,
                "fuel_type": request.fuel_type,
                "gross_tonnage": request.gross_tonnage,
                "teu_capacity": request.teu_capacity,
            },
        )

        # 4. Combine backend route and ML prediction results
        response_data = {
            **route_result,
            **eta_result
        }

        return RouteETAResponse(**response_data)

    except HTTPException:
        raise

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

    except Exception as e:
        logger.exception("Error computing route and ETA")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Route ETA internal error: {str(e)}"
        )



@router.post("/route/debug", response_model=RouteDebugResponse)
def calculate_route_debug(request: RouteRequest):
    """Compute maritime route and return comprehensive diagnostic development data."""
    try:
        origin_pt = (request.origin.lon, request.origin.lat)
        dest_pt = (request.destination.lon, request.destination.lat)

        result = routing_service.calculate_route(
            origin=origin_pt,
            destination=dest_pt,
            refinement_level=request.refinement_level,
            include_debug=True
        )
        return RouteDebugResponse(**result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.exception("Error computing route with debug")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Routing debug internal error: {str(e)}"
        )


# Pause between the route options' weather lookups (Open-Meteo rate limits).
OPTIONS_WEATHER_PAUSE_S = 1.0


@router.post("/route/options", response_model=RouteOptionsResponse)
def calculate_route_options_with_eta(request: RouteETARequest):
    """Up to three genuinely different routes, each with ETA, weather and fuel as in POST /route/eta.

    Additive endpoint: routes[0] is computed exactly like POST /route/eta. Every route goes
    through the unchanged ETA / weather / fuel pipeline with the same request inputs.
    """
    try:
        origin_pt = (request.origin.lon, request.origin.lat)
        dest_pt = (request.destination.lon, request.destination.lat)
        options = calculate_route_options(origin_pt, dest_pt, request.refinement_level)
        routes = options["routes"]
        if not routes or not routes[0].get("route_found"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(routes[0].get("error_detail") if routes else None) or "No valid maritime route found.",
            )

        def eta_for(route):
            return predict_dynamic_route_eta(
                route_coordinates=route["coordinates"],
                total_distance_km=route["total_distance_km"],
                vessel_type=request.vessel_type,
                speed_knots=request.speed_knots,
                vessel_characteristics={
                    "dwt": request.dwt,
                    "power_kw": request.power_kw,
                    "draft_m": request.draft_m,
                    "breadth_m": request.breadth_m,
                    "vessel_max_speed_knots": request.vessel_max_speed_knots,
                },
                ice_class=request.ice_class,
                departure_time=request.departure_time,
                fuel_inputs={
                    "engine_type": request.engine_type,
                    "fuel_type": request.fuel_type,
                    "gross_tonnage": request.gross_tonnage,
                    "teu_capacity": request.teu_capacity,
                },
            )

        # One route at a time: each pipeline run makes its own Open-Meteo requests, and
        # running them in parallel caused rate limiting (HTTP 429) and uneven coverage.
        results = []
        for i, route in enumerate(routes):
            if i:
                time.sleep(OPTIONS_WEATHER_PAUSE_S)
            results.append({**route, **eta_for(route)})
        comparison = compare_route_results(results)
        return RouteOptionsResponse(
            routes=results,
            note=options["note"],
            limitations=options["limitations"],
            discarded=options["discarded"],
            comparison=comparison,
        )

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.exception("Error computing route options")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Route options internal error: {str(e)}",
        )


# ---- Two-phase flow --------------------------------------------------------
# Phase 1, POST /route/plan: routes, alternatives, ETA, fuel and comparison, exactly as
#   POST /route/options computes them, but without the Open-Meteo lookup (neither the ETA
#   model, the fuel estimate nor the route comparison uses weather). Each route is signed.
# Phase 2, POST /route/analysis: the weather lookup for ONE signed route from phase 1. It
#   never routes: it takes the coordinates phase 1 returned and checks their signature.
# The existing endpoints above are unchanged.

import threading  # noqa: E402

from app.api.schemas import (  # noqa: E402
    RoutePlanResponse,
    RouteAnalysisRequest,
    RouteAnalysisResponse,
)
from app.ml.eta.dynamic_eta_pipeline import (  # noqa: E402
    predict_route_eta_and_fuel,
    analyze_route_environment,
)
from app.services.route_signature import sign_route, verify_route  # noqa: E402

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
    try:
        origin_pt = (request.origin.lon, request.origin.lat)
        dest_pt = (request.destination.lon, request.destination.lat)
        options = calculate_route_options(origin_pt, dest_pt, request.refinement_level)
        routes = options["routes"]
        if not routes or not routes[0].get("route_found"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(routes[0].get("error_detail") if routes else None) or "No valid maritime route found.",
            )

        results = []
        for route in routes:
            core = predict_route_eta_and_fuel(
                route_coordinates=route["coordinates"],
                total_distance_km=route["total_distance_km"],
                vessel_type=request.vessel_type,
                speed_knots=request.speed_knots,
                vessel_characteristics={
                    "dwt": request.dwt,
                    "power_kw": request.power_kw,
                    "draft_m": request.draft_m,
                    "breadth_m": request.breadth_m,
                    "vessel_max_speed_knots": request.vessel_max_speed_knots,
                },
                ice_class=request.ice_class,
                departure_time=request.departure_time,
                fuel_inputs={
                    "engine_type": request.engine_type,
                    "fuel_type": request.fuel_type,
                    "gross_tonnage": request.gross_tonnage,
                    "teu_capacity": request.teu_capacity,
                },
            )
            results.append({**route, **core})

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

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.exception("Error planning route options")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Route plan internal error: {str(e)}",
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
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.exception("Error analysing route environment")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Route analysis internal error: {str(e)}",
        )
    finally:
        _ANALYSIS_SLOTS.release()
