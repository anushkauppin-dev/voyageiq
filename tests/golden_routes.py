"""
Golden-route regression baseline for the VoyageIQ routing engine.

The routing engine (graph, water snapping, regional refinement, A*,
straightening, land checks) must keep producing exactly the routes it
produced when this baseline was captured. `tests/test_golden_routes.py`
re-runs every case below and compares it with the stored baseline in
`tests/golden/golden_routes_v1.json`.

This module only *reads* the routing engine through its public API
(`POST /route`, `POST /route/debug`) and `spatial_index.snap_to_water`.
It never changes routing code or data.

Stable fields compared
    route found / error detail, snapped origin and destination, route
    coordinates, total distance, chokepoints, warnings, refinement level,
    node and edge counts, coarse route and distance, validation report,
    direct line-of-sight flag, response field names (schema).
Not compared
    computation_time_ms (timing; varies between runs).

Updating the baseline (only after a deliberate, reviewed routing change):
    .venv\\Scripts\\python.exe -m tests.golden_routes --write
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASELINE_PATH = Path(__file__).resolve().parent / "golden" / "golden_routes_v1.json"
BASELINE_VERSION = 1

# Fields that vary between runs and are never compared.
NONDETERMINISTIC_DEBUG_FIELDS = {"computation_time_ms"}

# (id, description, origin (lon, lat), destination (lon, lat), refinement level)
CASES: list[dict[str, Any]] = [
    {"id": "trelleborg_rostock", "description": "Short Baltic ferry crossing (ETA training region)",
     "origin": (13.157, 55.375), "destination": (12.1, 54.09), "refinement_level": 1},
    {"id": "helsinki_tallinn", "description": "Short Gulf of Finland crossing",
     "origin": (24.96, 60.15), "destination": (24.77, 59.45), "refinement_level": 1},
    {"id": "singapore_rotterdam", "description": "Asia-Europe: Malacca, Suez, Gibraltar, Dover",
     "origin": (103.85, 1.25), "destination": (4.3, 51.95), "refinement_level": 1},
    {"id": "mumbai_alexandria", "description": "Arabian Sea to Mediterranean: Bab-el-Mandeb, Suez",
     "origin": (72.85, 18.95), "destination": (29.9, 31.2), "refinement_level": 1},
    {"id": "mumbai_dubai", "description": "Arabian Sea to Persian Gulf: Strait of Hormuz",
     "origin": (72.85, 18.95), "destination": (55.2, 25.2), "refinement_level": 1},
    {"id": "mumbai_dubai_level3", "description": "Same as mumbai_dubai at the highest refinement level",
     "origin": (72.85, 18.95), "destination": (55.2, 25.2), "refinement_level": 3},
    # KNOWN ROUTING DEFECT (routing owner's area; recorded as-is, NOT fixed here).
    # This is NOT a successful or geographically correct route, even though the
    # engine reports route_found = true:
    #   * it does not cross the Pacific: it goes west via the Strait of Malacca,
    #     south to about 64 deg S and round Cape Horn (31,799.53 km instead of
    #     roughly 10,500 km across the Pacific);
    #   * edge validation flags its first segment out of Shanghai as crossing
    #     land, and the engine adds the warning "Notice: Some segments were
    #     flagged during rigorous edge validation."
    # The case stays in the baseline so that any routing change is detected.
    # A deliberate fix will make this case fail; re-capture only after review.
    {"id": "shanghai_los_angeles",
     "description": ("KNOWN ROUTING DEFECT - not a correct route: Shanghai to Los Angeles currently "
                     "goes west round Cape Horn (31,799.53 km) instead of crossing the Pacific, and its "
                     "first segment fails the land-crossing validation"),
     "known_defect": True,
     "origin": (121.9, 30.6), "destination": (-118.3, 33.7), "refinement_level": 1},
    {"id": "rotterdam_new_york", "description": "Trans-Atlantic crossing through the English Channel",
     "origin": (4.3, 51.95), "destination": (-74.05, 40.65), "refinement_level": 1},
    {"id": "new_york_los_angeles", "description": "Atlantic to Pacific: Panama unsupported, warning expected",
     "origin": (-74.05, 40.65), "destination": (-118.3, 33.7), "refinement_level": 1},
    {"id": "paris_inland_failure", "description": "Inland origin (Paris): route must be refused",
     "origin": (2.35, 48.86), "destination": (4.3, 51.95), "refinement_level": 1},
]


def _plain(value: Any) -> Any:
    """Convert tuples (and nested tuples) to lists so results match JSON."""
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _payload(case: dict[str, Any]) -> dict[str, Any]:
    (olon, olat), (dlon, dlat) = case["origin"], case["destination"]
    return {"origin": {"lon": olon, "lat": olat}, "destination": {"lon": dlon, "lat": dlat},
            "refinement_level": case["refinement_level"]}


def _snap(lon: float, lat: float) -> dict[str, Any]:
    from app.geo.spatial_index import spatial_index  # read-only use
    point, ok = spatial_index.snap_to_water(lon, lat)
    return {"point": _plain(point) if point is not None else None, "on_water": bool(ok)}


def capture_case(client, case: dict[str, Any]) -> dict[str, Any]:
    """Run one case through the public API and return its stable outputs."""
    payload = _payload(case)

    route = client.post("/route", json=payload)
    debug = client.post("/route/debug", json=payload)
    route_body, debug_body = route.json(), debug.json()

    debug_info = dict(debug_body.get("debug") or {})
    for field in NONDETERMINISTIC_DEBUG_FIELDS:
        debug_info.pop(field, None)
    debug_stable = {k: v for k, v in debug_body.items() if k != "debug"}

    return {
        "request": payload,
        "snapping": {"origin": _snap(*case["origin"]), "destination": _snap(*case["destination"])},
        "route": {"status_code": route.status_code, "fields": sorted(route_body), "body": _plain(route_body)},
        "route_debug": {
            "status_code": debug.status_code,
            "fields": sorted(debug_body),
            "debug_fields": sorted((debug_body.get("debug") or {}).keys()),
            "body": _plain(debug_stable),
            "debug": _plain(debug_info),
        },
    }


# Descriptive keys stored with each baseline case; they are not routing output
# and are never compared.
METADATA_KEYS = ("description", "known_defect")


def capture_all(client) -> dict[str, Any]:
    return {
        case["id"]: {**{k: case[k] for k in METADATA_KEYS if k in case}, **capture_case(client, case)}
        for case in CASES
    }


def _write_baseline() -> None:
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        results = capture_all(client)
    document = {
        "baseline_version": BASELINE_VERSION,
        "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "note": "Routing-engine outputs captured before any Intelligence Upgrade changes. "
                "computation_time_ms is excluded. Regenerate only after a reviewed routing change.",
        "cases": results,
    }
    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_PATH.write_text(json.dumps(document, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(results)} golden routes to {BASELINE_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="capture and overwrite the stored baseline")
    args = parser.parse_args()
    if not args.write:
        parser.print_help()
        sys.exit(1)
    if BASELINE_PATH.exists():
        print(f"Overwriting existing baseline {BASELINE_PATH}")
    _write_baseline()
