"""Up to three genuinely different navigable routes between two points.

Additive: nothing here changes how a single route is calculated.

* Route A is exactly what POST /route/eta returns (routing_service.calculate_route).
* Alternatives reuse the same building blocks unchanged (water snapping, graph
  connection, regional refinement and straightening, land validation, chokepoint
  detection). Only the coarse A* search differs, through a weight function used
  per search:
    - "avoid_chokepoint": hide graph edges that touch or cross a chokepoint region
      route A passes (e.g. Suez -> Cape of Good Hope),
    - "penalty": make the corridors of the routes found so far more expensive, so
      A* looks for a different corridor.
  The searches run on a private copy of the global graph, so the shared graph is
  never modified by this module.
* A candidate is presented only if, after refinement, it
    - passes the existing land validation (failures are discarded and reported),
    - is at most MAX_STRETCH x the shortest route,
    - differs from every route already kept (see _compare / _distinct): enough of
      it lies elsewhere, and it either uses different chokepoint regions or passes
      on the other side of an island or landmass without an excessive detour.
  Fewer than three routes are returned when geography offers fewer.
* Labels ("shortest", distance ratios) are assigned only after every route has
  its final refined distance.
* Known routing limitations (no crossing of the 180 degree meridian, Panama Canal
  unsupported) stop alternatives from being generated: alternatives of a route
  that is already known to be wrong would only repeat the error.

ML is not involved here. ETA, fuel and environment are added per route by the
existing pipeline (app/ml/eta/dynamic_eta_pipeline.py); compare_route_results
only reports whether those figures can be compared across routes.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import networkx as nx
import numpy as np
import shapely
from shapely.geometry import LineString, Polygon, box

from app.geo.geometry import geodesic_distance_km
from app.geo.spatial_index import spatial_index
from app.routing.chokepoints import get_supported_chokepoints
from app.routing.local_routing import connect_point_to_graph, disconnect_point_from_graph
from app.services.risk import rank
from app.services.routing_service import routing_service

logger = logging.getLogger(__name__)

LonLat = Tuple[float, float]

# --- Acceptance rules (tunable; agree changes with the routing owner) -------------
MAX_ROUTES = 3
MAX_STRETCH = 1.6               # every route <= 1.6 x the shortest route (Cape vs Suez is ~1.42)
SAMPLE_KM = 40.0                # routes are compared on points every ~40 km
SEPARATION_KM = 60.0            # a point lies "elsewhere" if it is > 60 km from the other route
MIN_DIFFERENT_SHARE = 0.20      # both routes must lie elsewhere for >= 20 % of their length,
MIN_DIFFERENT_SHARE_CHOKEPOINT = 0.05  # or >= 5 % when they use different chokepoint regions,
MIN_DIVERGENT_KM = 300.0        # and one continuous stretch of >= 300 km must lie elsewhere.
MAX_LOCAL_DETOUR = 1.5          # That stretch may be at most 1.5 x the section it replaces,
                                # unless the route avoids a chokepoint region the other one uses.
                                # A corridor alternative (same chokepoint regions) must also pass on
LAND_GRID = 40                  # the other side of land: >= 2 land points on a 40 x 40 grid over the
MIN_LAND_POINTS = 2             # area between the two routes.
PENALTY_FACTORS = (3.0, 8.0)
PORT_EXEMPT_KM = 150.0          # corridor penalties are not applied near the ports
# ---------------------------------------------------------------------------------

EARTH_R_KM = 6371.0088


# ------------------------------------------------------------------ geometry helpers
def _sample(route: List[LonLat], step_km: float = SAMPLE_KM) -> Tuple[np.ndarray, np.ndarray]:
    """Points every ~step_km along the route (radians) and the cumulative km at each point."""
    pts: List[LonLat] = [tuple(route[0])]
    cum: List[float] = [0.0]
    for a, b in zip(route, route[1:]):
        d = geodesic_distance_km(a, b)
        n = max(1, int(d // step_km))
        for i in range(1, n + 1):
            t = i / n
            pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            cum.append(cum[-1] + d / n)
    return np.radians(np.array(pts, dtype=float)), np.array(cum)


def _nearest(a: np.ndarray, b: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """For each point of a: haversine distance (km) to, and index of, the nearest point of b."""
    lon1, lat1 = a[:, 0][:, None], a[:, 1][:, None]
    lon2, lat2 = b[:, 0][None, :], b[:, 1][None, :]
    h = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    d = 2 * EARTH_R_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))
    idx = d.argmin(axis=1)
    return d[np.arange(len(a)), idx], idx


def _compare(cand: List[LonLat], ref: List[LonLat]) -> Dict[str, float]:
    """How different `cand` is from `ref`.

    share:        min(share of cand lying elsewhere, share of ref lying elsewhere)
    divergent_km: longest continuous stretch of cand lying elsewhere
    detour_ratio: that stretch's length / length of the ref section between the same points
    """
    cp, cc = _sample(cand)
    rp, rc = _sample(ref)
    d_c, idx_c = _nearest(cp, rp)
    d_r, _ = _nearest(rp, cp)
    far_c = d_c > SEPARATION_KM
    far_r = d_r > SEPARATION_KM
    share = float(min(far_c.mean(), far_r.mean()))

    best_len, best = 0.0, None
    i, n = 0, len(far_c)
    while i < n:
        if not far_c[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and far_c[j + 1]:
            j += 1
        lo, hi = max(i - 1, 0), min(j + 1, n - 1)   # the stretch with the points where it leaves/rejoins ref
        if cc[hi] - cc[lo] > best_len:
            best_len, best = float(cc[hi] - cc[lo]), (lo, hi)
        i = j + 1
    detour = 1.0
    if best:
        lo, hi = best
        detour = best_len / max(abs(rc[idx_c[hi]] - rc[idx_c[lo]]), SAMPLE_KM)
    return {"share": share, "divergent_km": best_len, "detour_ratio": float(detour)}


def _land_between(a: List[LonLat], b: List[LonLat]) -> bool:
    """True when land lies between two routes with the same ends, i.e. they pass on
    different sides of an island or landmass. Checked on a grid of points inside the
    area enclosed by the two routes, with the existing water index."""
    ring = [tuple(p) for p in a] + [tuple(p) for p in reversed(b)]
    if len(ring) < 4:
        return False
    area = Polygon(ring)
    if not area.is_valid:
        area = area.buffer(0)
    if area.is_empty:
        return False
    minx, miny, maxx, maxy = area.bounds
    step = max(maxx - minx, maxy - miny) / LAND_GRID
    if step <= 0:
        return False
    xs, ys = np.meshgrid(np.arange(minx + step / 2, maxx, step), np.arange(miny + step / 2, maxy, step))
    xs, ys = xs.ravel(), ys.ravel()
    inside = shapely.contains_xy(area, xs, ys)
    land = 0
    for x, y in zip(xs[inside], ys[inside]):
        if not spatial_index.is_point_in_water(float(x), float(y)):
            land += 1
            if land >= MIN_LAND_POINTS:
                return True
    return False


def _distinct(cand: Dict[str, Any], kept: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Is the candidate a genuinely different route from a kept one? (ok, reason if not)."""
    m = _compare(cand["coordinates"], kept["coordinates"])
    other_chokepoints = set(cand["traversed_chokepoints"]) != set(kept["traversed_chokepoints"])
    min_share = MIN_DIFFERENT_SHARE_CHOKEPOINT if other_chokepoints else MIN_DIFFERENT_SHARE
    name = kept["route_option"]["label"].lower()
    if m["share"] < min_share or m["divergent_km"] < MIN_DIVERGENT_KM:
        return False, (f"too similar to the {name}: {m['share']:.0%} of the route differs and the longest "
                       f"different stretch is {m['divergent_km']:.0f} km (needed: {min_share:.0%} and "
                       f"{MIN_DIVERGENT_KM:.0f} km)")
    if other_chokepoints:
        return True, None  # avoids (or uses) a different chokepoint region: a real choice for a captain
    if m["detour_ratio"] > MAX_LOCAL_DETOUR:
        return False, (f"detour without a geographic reason compared with the {name}: the different stretch "
                       f"is {m['detour_ratio']:.1f}x the section it replaces (limit {MAX_LOCAL_DETOUR:g}x)")
    if not _land_between(cand["coordinates"], kept["coordinates"]):
        return False, (f"an open-water variant of the {name}: no island or landmass lies between them, so "
                       f"there is no geographic difference")
    return True, None


def _crosses_antimeridian(origin: LonLat, destination: LonLat) -> bool:
    """True when the shortest (great-circle) way between the points crosses 180 degrees,
    which the global routing graph cannot do (it has no edges across +/-180)."""
    return abs(origin[0] - destination[0]) > 180.0


def _in_bbox(pt: LonLat, b) -> bool:
    return b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3]


def _blocked_edges(G: nx.Graph, bbox) -> Set[frozenset]:
    """Edges with an end inside, or a segment crossing, the region's bounding box."""
    region = box(*bbox)
    return {frozenset((u, v)) for u, v in G.edges() if region.intersects(LineString([u, v]))}


def _private_graph() -> nx.Graph:
    """Copy of the global graph, without temporary query nodes."""
    G = routing_service.global_graph.working_copy()
    G.remove_nodes_from([n for n, d in G.nodes(data=True) if d.get("node_type") == "query_port"])
    return G


def _coarse_search(G: nx.Graph, src: LonLat, dst: LonLat, weight: Callable) -> Tuple[Optional[List[LonLat]], float]:
    try:
        path = nx.astar_path(G, src, dst, heuristic=geodesic_distance_km, weight=weight)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None, 0.0
    return path, sum(G[u][v]["weight"] for u, v in zip(path, path[1:]))


def _candidate_label(meta: Dict[str, Any]) -> str:
    if meta["kind"] == "avoid_chokepoint":
        return f"Avoids {meta['avoided_chokepoint']}"
    return "Different corridor"


def _primary_validation(debug: Dict[str, Any]) -> str:
    """"passed" only with explicit evidence; a missing validation result is "unverified"."""
    if debug.get("direct_line_of_sight"):
        return "passed"  # the routing service returns a direct route only after its water check passed
    is_valid = (debug.get("validation_report") or {}).get("is_valid")
    if is_valid is True:
        return "passed"
    return "flagged" if is_valid is False else "unverified"


# ------------------------------------------------------------------ main entry point
def calculate_route_options(origin: LonLat, destination: LonLat, refinement_level: int = 1) -> Dict[str, Any]:
    """Returns {"routes", "note", "limitations", "discarded"}. routes[0] equals calculate_route()."""
    primary = routing_service.calculate_route(origin, destination, refinement_level, include_debug=True)
    if not primary.get("route_found"):
        primary.pop("debug", None)
        return {"routes": [primary], "note": None, "limitations": [], "discarded": []}
    if primary["total_distance_km"] <= 0:
        # Distance ratios below divide by this. Same message as POST /route/eta.
        raise ValueError("Route distance must be greater than zero.")

    debug = primary.pop("debug", {}) or {}
    primary_coarse = debug.get("coarse_route") or []
    primary["route_option"] = {
        "kind": "primary", "label": "Standard route", "avoided_chokepoint": None,
        "validation": _primary_validation(debug),
    }
    routes: List[Dict[str, Any]] = [primary]
    discarded: List[Dict[str, str]] = []

    def finish(note: Optional[str] = None, limitations: Optional[List[str]] = None) -> Dict[str, Any]:
        _label(routes)
        return {"routes": routes, "note": note, "limitations": limitations or [], "discarded": discarded}

    if debug.get("direct_line_of_sight") or len(primary_coarse) < 3:
        return finish("This crossing is a direct open-water line, so there is no meaningful alternative route.")

    # Known routing limitations: say so instead of offering alternatives of a wrong route.
    limitations = []
    if _crosses_antimeridian(origin, destination):
        limitations.append(
            "Known routing limitation: the shortest sea route between these points crosses the 180° meridian, "
            "which the VoyageIQ routing graph cannot cross. The route shown takes a much longer way round, so "
            "it is not a realistic route, and alternative routes are not generated.")
    if any("Panama" in w for w in primary.get("warnings") or []):
        limitations.append(
            "Known routing limitation: the Panama Canal is not supported, so the route shown goes round South "
            "America and alternative routes are not generated.")
    if limitations:
        return finish(None, limitations)

    snapped_o, ok_o = spatial_index.snap_to_water(*origin)
    snapped_d, ok_d = spatial_index.snap_to_water(*destination)
    if not (ok_o and ok_d):
        return finish()

    G = _private_graph()
    p_o, conns_o = connect_point_to_graph(G, snapped_o)
    p_d, conns_d = connect_point_to_graph(G, snapped_d)
    if not (conns_o and conns_d):
        return finish()

    def near_port(node) -> bool:
        return geodesic_distance_km(node, p_o) < PORT_EXEMPT_KM or geodesic_distance_km(node, p_d) < PORT_EXEMPT_KM

    # Candidate weight functions, most explainable first. Each factory gets the coarse
    # paths kept so far and returns an A* weight function (None hides an edge).
    candidates: List[Tuple[Dict[str, Any], Callable]] = []
    traversed = set(primary.get("traversed_chokepoints") or [])
    for cp in get_supported_chokepoints().values():
        b = cp["bbox"]
        if cp["name"] not in traversed or _in_bbox(snapped_o, b) or _in_bbox(snapped_d, b):
            continue  # not on route A, or a port lies inside the region and cannot avoid it
        blocked = _blocked_edges(G, b)

        def make_avoid(_kept, blocked=blocked):
            return lambda u, v, d: None if frozenset((u, v)) in blocked else d["weight"]
        candidates.append(({"kind": "avoid_chokepoint", "avoided_chokepoint": cp["name"]}, make_avoid))

    for f in PENALTY_FACTORS:
        def make_penalty(kept, f=f):
            # Penalise every edge touching a node of a route found so far (its corridor),
            # except near the ports, where all routes share the approach.
            nodes = {n for path in kept for n in path if not near_port(n)}
            return lambda u, v, d: d["weight"] * f if (u in nodes or v in nodes) else d["weight"]
        candidates.append(({"kind": "penalty", "avoided_chokepoint": None}, make_penalty))

    kept_coarse: List[List[LonLat]] = [primary_coarse]
    tried: Set[tuple] = {tuple(primary_coarse)}
    try:
        for meta, make_weight in candidates:
            if len(routes) >= MAX_ROUTES:
                break
            coarse, coarse_km = _coarse_search(G, p_o, p_d, make_weight(kept_coarse))
            if not coarse or tuple(coarse) in tried:
                continue
            tried.add(tuple(coarse))
            label = _candidate_label(meta)
            shortest_km = min(r["total_distance_km"] for r in routes)
            if coarse_km > MAX_STRETCH * shortest_km * 1.05:  # coarse paths are slightly longer than refined ones
                discarded.append({"kind": meta["kind"], "label": label,
                                  "reason": f"about {coarse_km / shortest_km:.1f}x the shortest distance "
                                            f"(limit {MAX_STRETCH:g}x)"})
                continue
            try:
                ref = routing_service.refiner.refine_route(coarse_route=coarse, refinement_level=refinement_level)
            except Exception:  # noqa: BLE001 - one failed candidate must not fail the request
                logger.exception("Refinement of an alternative failed")
                discarded.append({"kind": meta["kind"], "label": label, "reason": "regional refinement failed"})
                continue
            refined, km = ref["refined_route"], ref["distance_km"]
            if not refined or len(refined) < 2 or not km:
                discarded.append({"kind": meta["kind"], "label": label, "reason": "refinement returned no route"})
                continue
            if km > MAX_STRETCH * shortest_km:
                discarded.append({"kind": meta["kind"], "label": label,
                                  "reason": f"{km / shortest_km:.2f}x the shortest distance (limit {MAX_STRETCH:g}x)"})
                continue
            if not routing_service.validator.validate_route(refined)["is_valid"]:
                discarded.append({"kind": meta["kind"], "label": label,
                                  "reason": "failed the land-crossing validation"})
                continue
            cand = {
                "route_found": True,
                "coordinates": refined,
                "total_distance_km": km,
                "global_nodes_count": primary["global_nodes_count"],
                "global_edges_count": primary["global_edges_count"],
                "regional_nodes_count": ref["node_count"],
                "regional_edges_count": ref["edge_count"],
                "refinement_level_reached": ref["refinement_level"],
                "traversed_chokepoints": routing_service._detect_traversed_chokepoints(coarse),
                "warnings": [],
                "route_option": {**meta, "label": label, "validation": "passed"},
            }
            reason = next((why for ok, why in (_distinct(cand, k) for k in routes) if not ok), None)
            if reason:
                discarded.append({"kind": meta["kind"], "label": label, "reason": reason})
                continue
            routes.append(cand)
            kept_coarse.append(coarse)
    finally:
        disconnect_point_from_graph(G, p_o)
        disconnect_point_from_graph(G, p_d)

    # A shorter alternative found later can put an earlier one over the stretch limit.
    shortest_km = min(r["total_distance_km"] for r in routes)
    for r in list(routes[1:]):
        if r["total_distance_km"] > MAX_STRETCH * shortest_km:
            routes.remove(r)
            discarded.append({"kind": r["route_option"]["kind"], "label": r["route_option"]["label"],
                              "reason": f"more than {MAX_STRETCH:g}x the shortest distance"})

    note = None
    if len(routes) == 1:
        note = (f"No genuinely different alternative route within {MAX_STRETCH:g}x the shortest distance was "
                f"found for this voyage.")
    elif len(routes) < MAX_ROUTES:
        note = (f"Only {len(routes)} genuinely different navigable routes within {MAX_STRETCH:g}x the shortest "
                f"distance were found for this voyage.")
    return finish(note)


def _label(routes: List[Dict[str, Any]]) -> None:
    """Final labels, from the final refined distances only."""
    shortest_km = min(r["total_distance_km"] for r in routes)
    for i, r in enumerate(routes):
        opt = r["route_option"]
        opt["is_shortest"] = abs(r["total_distance_km"] - shortest_km) < 0.5
        opt["distance_ratio"] = round(r["total_distance_km"] / shortest_km, 4)
        opt["different_share"] = None
        if len(routes) > 1:
            opt["different_share"] = round(min(
                _compare(r["coordinates"], o["coordinates"])["share"] for j, o in enumerate(routes) if j != i), 3)


# ------------------------------------------------------------------ comparison of results
def _lowest_risk(results: List[Dict[str, Any]]) -> Optional[int]:
    """Index of the one route with the lowest weather risk, or None without complete data or with a tie.
    Equal levels are separated by the distance sailed in severe, then high, then moderate conditions."""
    risks = [r.get("route_risk") for r in results]
    if len(risks) < 2 or not all(risk and risk["complete"] for risk in risks):
        return None
    keys = [(rank(k["level"]), *(k["distance_km_by_level"][level] for level in ("severe", "high", "moderate")))
            for k in risks]
    return keys.index(min(keys)) if keys.count(min(keys)) == 1 else None


def compare_route_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Reports which of the per-route figures (each produced by the unchanged
    ETA / fuel / environment pipeline for that route) can be compared across routes,
    and adds explanatory notes. Values are never changed, invented or copied
    between routes."""
    n = len(results)
    bases = {r.get("eta_distance_basis") for r in results}
    sources = {(r.get("prediction_source"), r.get("speed_source")) for r in results}
    same_navigable = bases == {"navigable_route"} and len(sources) == 1
    if same_navigable:
        eta_basis = "planned_speed" if next(iter(sources))[1] == "user_provided" else "vessel_type_speed"
    elif bases == {"straight_line"}:
        eta_basis = "straight_line"
    else:
        eta_basis = "mixed"
    eta_comparable = n > 1 and same_navigable

    has_fuel = [bool(r.get("fuel_prediction_available")) and r.get("fuel_consumption_tonnes") is not None
                for r in results]
    fuel_comparable = eta_comparable and all(has_fuel)
    env_comparable = n > 1 and all(r.get("weather_status") == "complete" for r in results)

    notes: List[str] = []
    if n > 1:
        if eta_basis == "straight_line":
            notes.append("Each route's ETA uses the straight-line distance between the ports (ML model or its "
                         "baseline), so it does not depend on the route's length: travel times are not compared. "
                         "Enter a planned speed to compare travel times and fuel.")
            for r in results:
                r["eta_notes"] = list(r.get("eta_notes") or []) + [
                    "Route options: this ETA uses the straight-line distance between the ports, so it does not "
                    "reflect this route's length and is not compared with the other routes."]
        elif not eta_comparable:
            notes.append("The routes' ETAs were produced in different ways, so travel times are not compared.")
        if not fuel_comparable and any(has_fuel):
            if not eta_comparable:
                notes.append("Fuel is not compared across routes: each estimate is based on an ETA that does not "
                             "depend on route length, so the assumed average speeds differ between routes.")
                for r, ok in zip(results, has_fuel):
                    if ok:
                        r["fuel_warnings"] = list(r.get("fuel_warnings") or []) + [
                            "Route options: this estimate is not comparable with the other routes, because the "
                            "ETA it uses does not depend on route length. Enter a planned speed to compare fuel."]
            else:
                notes.append("Fuel is not compared across routes: an estimate is not available for every route.")
        if not env_comparable:
            notes.append("Environmental snapshots are incomplete for at least one route, so they are shown per "
                         "route but not compared.")
    return {
        "eta_basis": eta_basis,
        "eta_comparable": eta_comparable,
        "fuel_comparable": fuel_comparable,
        "environment_comparable": env_comparable,
        "lowest_weather_risk_route": _lowest_risk(results),
        "notes": notes,
    }
