"""
Golden-route regression tests: the routing engine must keep producing the
routes stored in tests/golden/golden_routes_v1.json.

These tests only read the engine through POST /route, POST /route/debug and
spatial_index.snap_to_water. If one fails, the routing output changed: find
out why before touching the baseline. Re-capture it (see tests/golden_routes.py)
only after a deliberate, reviewed routing change.
"""

from __future__ import annotations

import json
import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.golden_routes import BASELINE_PATH, BASELINE_VERSION, CASES, METADATA_KEYS, capture_case

# Floats are compared with a tiny tolerance so harmless last-digit
# differences (e.g. another CPU or numpy build) do not fail the test.
# 1e-6 degrees is about 0.1 m; 1e-6 km is 1 mm.
ABS_TOL = 1e-6
REL_TOL = 1e-9

CASES_BY_ID = {case["id"]: case for case in CASES}


def _load_baseline() -> dict[str, Any]:
    if not BASELINE_PATH.exists():
        pytest.fail(f"Golden baseline missing: {BASELINE_PATH}")
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


BASELINE = _load_baseline()


def _differences(expected: Any, actual: Any, path: str = "", out: list[str] | None = None) -> list[str]:
    """List every difference between two JSON-like values (floats with tolerance)."""
    out = [] if out is None else out
    if isinstance(expected, bool) or isinstance(actual, bool):
        if expected is not actual:
            out.append(f"{path}: expected {expected!r}, got {actual!r}")
    elif isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if not math.isclose(float(expected), float(actual), rel_tol=REL_TOL, abs_tol=ABS_TOL):
            out.append(f"{path}: expected {expected!r}, got {actual!r}")
    elif isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in actual:
                out.append(f"{path}.{key}: missing in current output")
            elif key not in expected:
                out.append(f"{path}.{key}: new field not in baseline")
            else:
                _differences(expected[key], actual[key], f"{path}.{key}", out)
    elif isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            out.append(f"{path}: length {len(expected)} in baseline, {len(actual)} now")
        else:
            for i, (e, a) in enumerate(zip(expected, actual)):
                _differences(e, a, f"{path}[{i}]", out)
    elif expected != actual:
        out.append(f"{path}: expected {expected!r}, got {actual!r}")
    return out


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_baseline_covers_every_case():
    """Cases cannot be silently added to or dropped from the baseline."""
    assert BASELINE["baseline_version"] == BASELINE_VERSION
    assert sorted(BASELINE["cases"]) == sorted(CASES_BY_ID)
    assert len(CASES_BY_ID) >= 10


@pytest.mark.parametrize("case_id", sorted(CASES_BY_ID))
def test_golden_route_unchanged(client, case_id):
    """Snapping, coordinates, distance, chokepoints, warnings, refinement, counts,
    validation report and response fields all match the stored baseline."""
    expected = {k: v for k, v in BASELINE["cases"][case_id].items() if k not in METADATA_KEYS}
    actual = json.loads(json.dumps(capture_case(client, CASES_BY_ID[case_id])))
    diffs = _differences(expected, actual, case_id)
    assert not diffs, "Routing output changed:\n  " + "\n  ".join(diffs[:25]) + (
        f"\n  ... and {len(diffs) - 25} more" if len(diffs) > 25 else "")


@pytest.mark.parametrize("case_id", sorted(CASES_BY_ID))
def test_route_and_debug_agree(case_id):
    """/route and /route/debug return the same route; debug.refined_route is that route."""
    case = BASELINE["cases"][case_id]
    route, debug = case["route"]["body"], case["route_debug"]["body"]
    assert route == debug
    if route["route_found"]:
        assert case["route_debug"]["debug"]["refined_route"] == route["coordinates"]
        # The snapped origin and destination are the route's end points. Refined
        # routes are rounded to 4 decimal places (~11 m), snapping keeps 5, so
        # allow the rounding error (at most 0.00005 deg, ~5 m).
        for end, index in (("origin", 0), ("destination", -1)):
            snapped, endpoint = case["snapping"][end]["point"], route["coordinates"][index]
            assert all(math.isclose(s, e, abs_tol=5.1e-5) for s, e in zip(snapped, endpoint)), (end, snapped, endpoint)


def test_expected_behaviour_recorded():
    """Plain-language checks on the baseline itself, so a bad capture is noticed."""
    cases = BASELINE["cases"]
    # route_found is the engine's own flag. It is not a statement that the route is
    # correct: see test_known_defect_shanghai_los_angeles.
    found = {k: c["route"]["body"]["route_found"] for k, c in cases.items()}
    assert found["paris_inland_failure"] is False
    assert all(v for k, v in found.items() if k != "paris_inland_failure")
    assert "inland" in cases["paris_inland_failure"]["route"]["body"]["error_detail"]
    assert "Panama" in " ".join(cases["new_york_los_angeles"]["route"]["body"]["warnings"])
    assert cases["singapore_rotterdam"]["route"]["body"]["traversed_chokepoints"] == [
        "Bab-el-Mandeb Strait", "English Channel & Strait of Dover",
        "Strait of Gibraltar & Alboran Sea Corridor", "Strait of Malacca & Singapore Strait",
        "Suez Canal & Red Sea Corridor"]
    assert "Strait of Hormuz" in cases["mumbai_dubai"]["route"]["body"]["traversed_chokepoints"]
    assert cases["mumbai_dubai_level3"]["route"]["body"]["refinement_level_reached"] == 3
    for case in cases.values():
        assert "computation_time_ms" not in case["route_debug"]["debug"]


def test_known_defect_shanghai_los_angeles():
    """KNOWN ROUTING DEFECT, recorded so it stays visible (not a correct route).

    Shanghai to Los Angeles currently goes west round Cape Horn instead of
    crossing the Pacific, and its first segment fails the land-crossing
    validation. This test documents that state; when the routing owner fixes
    the defect, this test and the golden case are expected to fail and must be
    updated together after review.
    """
    case = BASELINE["cases"]["shanghai_los_angeles"]
    assert case.get("known_defect") is True
    assert "KNOWN ROUTING DEFECT" in case["description"]
    assert CASES_BY_ID["shanghai_los_angeles"].get("known_defect") is True

    body, debug = case["route"]["body"], case["route_debug"]["debug"]
    # Goes round Cape Horn: reaches far south, roughly three times the Pacific distance.
    assert min(lat for _, lat in body["coordinates"]) < -55.0
    assert body["total_distance_km"] > 30000.0
    # First segment fails the land-crossing validation, and the engine warns about it.
    report = debug["validation_report"]
    assert report["is_valid"] is False
    assert [seg["segment_index"] for seg in report["invalid_segments"]] == [0]
    assert "Segment traverses land" in report["invalid_segments"][0]["reason"]
    assert "Notice: Some segments were flagged during rigorous edge validation." in body["warnings"]

    # It is the only case with a known defect; every other found route validates cleanly
    # (direct line-of-sight routes have no validation report).
    for case_id, other in BASELINE["cases"].items():
        if case_id != "shanghai_los_angeles":
            assert not other.get("known_defect")
            other_report = other["route_debug"]["debug"].get("validation_report")
            assert other_report is None or other_report["is_valid"] is True, case_id
