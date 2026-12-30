"""
Alternative routes (POST /route/options, app/services/alternative_routes.py).

Routing uses the real engine and the golden-case coordinates. Open-Meteo is
replaced by the fake from test_route_weather, so no network is used.
"""

import hashlib
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import routes as api_routes
from app.main import app
from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta import route_weather as rw
from app.services import alternative_routes as alt
from app.services.routing_service import routing_service
from tests.test_route_weather import RESET, FakeOpenMeteo

client = TestClient(app)
CASES = json.loads((Path(__file__).parent / "golden" / "golden_routes_v1.json").read_text())["cases"]


def ends(name):
    q = CASES[name]["request"]
    return ((q["origin"]["lon"], q["origin"]["lat"]), (q["destination"]["lon"], q["destination"]["lat"]),
            q["refinement_level"])


def graph_fingerprint():
    G = routing_service.global_graph.graph
    edges = sorted((str(u), str(v), d["weight"]) for u, v, d in G.edges(data=True))
    return G.number_of_nodes(), G.number_of_edges(), hashlib.md5(str(edges).encode()).hexdigest()


@pytest.fixture(scope="module")
def options():
    """Routing-only results per golden case, computed once."""
    cache = {}

    def get(name):
        if name not in cache:
            cache[name] = alt.calculate_route_options(*ends(name))
        return cache[name]
    return get


def assert_well_formed(res):
    routes = res["routes"]
    assert 1 <= len(routes) <= alt.MAX_ROUTES
    km = [r["total_distance_km"] for r in routes]
    shortest = [r["route_option"]["is_shortest"] for r in routes]
    assert shortest.count(True) >= 1
    assert all(s == (abs(k - min(km)) < 0.5) for s, k in zip(shortest, km))
    for r in routes:
        assert r["route_option"]["distance_ratio"] == pytest.approx(r["total_distance_km"] / min(km), abs=1e-3)
        assert r["total_distance_km"] <= alt.MAX_STRETCH * min(km)
    for r in routes[1:]:
        assert r["route_option"]["validation"] == "passed"
        assert routing_service.validator.validate_route(r["coordinates"])["is_valid"] is True
        assert r["coordinates"][0] == pytest.approx(routes[0]["coordinates"][0], abs=0.05)
        assert r["coordinates"][-1] == pytest.approx(routes[0]["coordinates"][-1], abs=0.05)
    for i, a in enumerate(routes):
        for b in routes[i + 1:]:
            ok, why = alt._distinct(b, a) if b is not routes[0] else (True, None)
            assert ok, why


# ------------------------------------------------------------------ unit tests

def test_compare_identical_and_parallel_routes():
    a = [(0.0, 0.0), (10.0, 0.0)]
    same = alt._compare(a, a)
    assert same["share"] == 0 and same["divergent_km"] == 0
    apart = alt._compare([(0.0, 2.0), (10.0, 2.0)], a)   # ~220 km apart all the way
    assert apart["share"] == 1.0 and apart["divergent_km"] > 1000


def test_shortest_label_uses_final_distances():
    # Route A (returned first) is longer than an alternative: the label must follow final distances.
    routes = [
        {"total_distance_km": 2161.0, "coordinates": [(72.8, 18.9), (60.0, 22.0), (55.2, 25.2)],
         "route_option": {"kind": "primary", "label": "Standard route"}},
        {"total_distance_km": 2106.6, "coordinates": [(72.8, 18.9), (62.0, 20.0), (55.2, 25.2)],
         "route_option": {"kind": "penalty", "label": "Different corridor"}},
    ]
    alt._label(routes)
    assert [r["route_option"]["is_shortest"] for r in routes] == [False, True]
    assert routes[0]["route_option"]["distance_ratio"] == pytest.approx(2161.0 / 2106.6, abs=1e-4)
    assert routes[1]["route_option"]["distance_ratio"] == 1.0


def test_antimeridian_detection():
    assert alt._crosses_antimeridian((121.9, 30.6), (-118.3, 33.7))      # Shanghai -> Los Angeles
    assert not alt._crosses_antimeridian((103.85, 1.25), (4.3, 51.95))  # Singapore -> Rotterdam


def _result(km, **kw):
    base = {"total_distance_km": km, "eta_hours": 100.0, "eta_notes": [], "weather_status": "complete",
            "prediction_source": "baseline", "speed_source": "user_provided", "eta_distance_basis": "navigable_route",
            "fuel_prediction_available": True, "fuel_consumption_tonnes": km / 10, "fuel_warnings": ["existing"]}
    return {**base, **kw}


def test_comparison_with_planned_speed_is_comparable():
    rs = [_result(1000), _result(1200)]
    c = alt.compare_route_results(rs)
    assert c["eta_basis"] == "planned_speed"
    assert c["eta_comparable"] and c["fuel_comparable"] and c["environment_comparable"]
    assert rs[0]["fuel_warnings"] == ["existing"]


def test_comparison_with_straight_line_eta_is_not_comparable_and_changes_no_values():
    rs = [_result(1000, prediction_source="ml", speed_source="ml_predicted", eta_distance_basis="straight_line"),
          _result(1400, prediction_source="ml", speed_source="ml_predicted", eta_distance_basis="straight_line",
                  weather_status="partial")]
    before = [(r["eta_hours"], r["fuel_consumption_tonnes"]) for r in rs]
    c = alt.compare_route_results(rs)
    assert c["eta_basis"] == "straight_line"
    assert not c["eta_comparable"] and not c["fuel_comparable"] and not c["environment_comparable"]
    assert [(r["eta_hours"], r["fuel_consumption_tonnes"]) for r in rs] == before   # nothing invented or copied
    for r in rs:
        assert r["fuel_warnings"][0] == "existing" and len(r["fuel_warnings"]) == 2  # disclaimers preserved
        assert any("straight-line" in n for n in r["eta_notes"])


def test_comparison_without_fuel_for_every_route():
    rs = [_result(1000, speed_source="estimated", fuel_prediction_available=False, fuel_consumption_tonnes=None),
          _result(1200, speed_source="estimated", fuel_prediction_available=False, fuel_consumption_tonnes=None)]
    c = alt.compare_route_results(rs)
    assert c["eta_basis"] == "vessel_type_speed" and c["eta_comparable"] and not c["fuel_comparable"]


# ------------------------------------------------------------------ routing (real engine)

def test_singapore_rotterdam_distinct_alternatives_with_cape_route(options):
    before = graph_fingerprint()
    res = options("singapore_rotterdam")
    assert graph_fingerprint() == before            # the shared graph is never modified
    assert_well_formed(res)
    single = routing_service.calculate_route(*ends("singapore_rotterdam"))
    assert res["routes"][0]["coordinates"] == single["coordinates"]
    assert res["routes"][0]["total_distance_km"] == single["total_distance_km"]
    assert len(res["routes"]) == 3
    labels = [r["route_option"]["label"] for r in res["routes"]]
    assert "Avoids Suez Canal & Red Sea Corridor" in labels
    cape = res["routes"][labels.index("Avoids Suez Canal & Red Sea Corridor")]
    assert min(c[1] for c in cape["coordinates"]) < -30            # round the Cape of Good Hope
    assert "Suez Canal & Red Sea Corridor" not in cape["traversed_chokepoints"]
    assert res["routes"][0]["route_option"]["is_shortest"]


def test_mumbai_dubai_shortest_label_after_refinement(options):
    res = options("mumbai_dubai")
    assert_well_formed(res)
    # The prototype offered an open-water variant here that was shorter than route A after
    # refinement and labelled route A "shortest". Open-water variants are now discarded.
    assert any("open-water variant" in d["reason"] for d in res["discarded"])
    assert len(res["routes"]) == 1 and res["note"]


def test_rotterdam_new_york_filters_near_identical_alternatives(options):
    res = options("rotterdam_new_york")
    assert_well_formed(res)
    assert len(res["routes"]) == 2
    assert any("open-water variant" in d["reason"] or "too similar" in d["reason"] for d in res["discarded"])
    assert res["note"].startswith("Only 2")


def test_shanghai_los_angeles_reports_the_known_limitation(options):
    res = options("shanghai_los_angeles")
    assert len(res["routes"]) == 1
    assert any("180°" in t for t in res["limitations"])
    assert res["routes"][0]["route_option"]["validation"] == "flagged"


def test_panama_case_reports_the_known_limitation(options):
    res = options("new_york_los_angeles")
    assert len(res["routes"]) == 1 and any("Panama" in t for t in res["limitations"])


def test_direct_crossing_has_one_route(options):
    res = options("helsinki_tallinn")
    assert len(res["routes"]) == 1 and "direct open-water line" in res["note"]


def test_candidates_failing_land_validation_are_rejected(monkeypatch):
    real = routing_service.validator.validate_route
    calls = {"n": 0}

    def fake_validate(route):
        calls["n"] += 1
        report = real(route)
        if calls["n"] == 1:          # route A (validated inside calculate_route): unchanged
            return report
        return {**report, "is_valid": False}
    monkeypatch.setattr(routing_service.validator, "validate_route", fake_validate)
    res = alt.calculate_route_options(*ends("singapore_rotterdam"))
    assert len(res["routes"]) == 1
    assert sum(d["reason"] == "failed the land-crossing validation" for d in res["discarded"]) >= 2


# ------------------------------------------------------------------ endpoint

@pytest.fixture
def weather(monkeypatch):
    def install(**plan):
        f = FakeOpenMeteo(**plan)
        monkeypatch.setattr(edb, "urlopen", f)
        monkeypatch.setattr(rw.time, "sleep", lambda s: None)
        monkeypatch.setattr(api_routes, "OPTIONS_WEATHER_PAUSE_S", 0.0)
        return f
    return install


@pytest.fixture
def concurrency(monkeypatch):
    """Records how many route pipelines run at the same time."""
    state = {"active": 0, "max": 0, "calls": 0}
    lock = threading.Lock()
    real = api_routes.predict_dynamic_route_eta

    def wrapped(**kw):
        with lock:
            state["active"] += 1
            state["calls"] += 1
            state["max"] = max(state["max"], state["active"])
        try:
            return real(**kw)
        finally:
            with lock:
                state["active"] -= 1
    monkeypatch.setattr(api_routes, "predict_dynamic_route_eta", wrapped)
    return state


def post_options(name, **payload):
    q = CASES[name]["request"]
    r = client.post("/route/options", json={**q, **payload})
    assert r.status_code == 200, r.text
    return r.json()


def test_endpoint_planned_speed_gives_comparable_eta_and_fuel(weather, concurrency):
    weather()
    d = post_options("singapore_rotterdam", vessel_type="container", speed_knots=16.0,
                     power_kw=40000, vessel_max_speed_knots=24.0, engine_type="slow_speed")
    routes = d["routes"]
    assert len(routes) == 3 and concurrency["calls"] == 3 and concurrency["max"] == 1   # one at a time
    for r in routes:
        assert r["speed_source"] == "user_provided" and r["eta_distance_basis"] == "navigable_route"
        assert r["eta_hours"] == pytest.approx(r["total_distance_km"] / 1.852 / 16.0, rel=0.01)  # its own ETA
        assert r["fuel_prediction_available"] and r["fuel_prediction_source"] == "engineering_estimate"
        assert r["fuel_average_speed_knots_used"] == pytest.approx(16.0, abs=0.1)              # same speed
        assert r["weather_status"] == "complete"
    assert len({r["voyage_id"] for r in routes}) == 3
    c = d["comparison"]
    assert c["eta_basis"] == "planned_speed" and c["eta_comparable"] and c["fuel_comparable"]
    assert c["environment_comparable"]


def test_endpoint_straight_line_eta_is_flagged_not_reused(weather):
    weather()
    d = post_options("singapore_rotterdam", vessel_type="ro_ro", power_kw=20000, vessel_max_speed_knots=22.0)
    routes = d["routes"]
    assert {r["eta_distance_basis"] for r in routes} == {"straight_line"}
    assert len({r["prediction_source"] for r in routes}) == 1          # same eligibility for every route
    assert d["comparison"]["eta_basis"] == "straight_line"
    assert not d["comparison"]["eta_comparable"] and not d["comparison"]["fuel_comparable"]
    for r in routes:
        assert any("straight-line" in n for n in r["eta_notes"])
        if r["fuel_prediction_available"]:
            assert any("not comparable" in w for w in r["fuel_warnings"])


def test_endpoint_vessel_default_speed_has_no_fuel_for_any_route(weather):
    weather()
    d = post_options("singapore_rotterdam", vessel_type="container", power_kw=40000, vessel_max_speed_knots=24.0)
    assert all(r["speed_source"] == "estimated" for r in d["routes"])
    assert all(not r["fuel_prediction_available"] and r["fuel_unavailable_reason"] == "eta_from_default_speed"
               for r in d["routes"])
    assert d["comparison"]["eta_comparable"] and not d["comparison"]["fuel_comparable"]


def test_endpoint_missing_weather_is_reported(weather):
    weather(marine=(RESET,))
    d = post_options("singapore_rotterdam", vessel_type="container", speed_knots=16.0)
    for r in d["routes"]:
        assert r["weather_status"] == "partial"
        assert r["environmental_summary"]["avg_wave_height_m"] is None
        assert r["environmental_summary"]["avg_wind_speed_ms"] is not None
    assert not d["comparison"]["environment_comparable"]


def test_endpoint_limitation_case(weather):
    weather()
    d = post_options("shanghai_los_angeles", vessel_type="container", speed_knots=16.0)
    assert len(d["routes"]) == 1 and d["limitations"]


def test_existing_eta_endpoint_matches_route_a(weather):
    weather()
    q = CASES["rotterdam_new_york"]["request"]
    single = client.post("/route/eta", json={**q, "vessel_type": "container", "speed_knots": 16.0}).json()
    d = post_options("rotterdam_new_york", vessel_type="container", speed_knots=16.0)
    a = d["routes"][0]
    assert a["coordinates"] == single["coordinates"]
    assert a["total_distance_km"] == single["total_distance_km"]
    assert a["eta_hours"] == single["eta_hours"] and a["warnings"] == single["warnings"]
