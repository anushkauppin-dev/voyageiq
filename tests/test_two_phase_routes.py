"""
Two-phase flow: POST /route/plan (routes, ETA, fuel, comparison; no weather) and
POST /route/analysis (weather for one signed phase-1 route; never routes).

Routing uses the real engine and the golden-case coordinates. Open-Meteo is replaced
by the fake from test_route_weather, so no network is used.
"""

import json
import threading
import time
from pathlib import Path
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app.api import routes as api_routes
from app.main import app
from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta import dynamic_eta_pipeline as dyn
from app.ml.eta import route_weather as rw
from app.services import alternative_routes as alt
from app.services import route_signature as sig
from app.services.routing_service import routing_service
from tests.test_route_weather import FakeOpenMeteo

client = TestClient(app)
REAL_SLEEP = time.sleep   # the weather fixture replaces time.sleep (shared module) with a no-op
CASES = json.loads((Path(__file__).parent / "golden" / "golden_routes_v1.json").read_text())["cases"]

WEATHER_FIELDS = {"route_risk", "environmental_summary", "weather_status", "weather_available", "weather_sources", "weather_warnings"}
PHASE_ONLY = {"voyage_id", "route_signature"}
ENV_NOTE = api_routes._ENV_INCOMPLETE_NOTE

VESSELS = {
    "planned_speed": dict(vessel_type="container", speed_knots=16.0, power_kw=40000,
                          vessel_max_speed_knots=24.0, engine_type="slow_speed"),
    "straight_line": dict(vessel_type="ro_ro", power_kw=20000, vessel_max_speed_knots=22.0),
    "default_speed": dict(vessel_type="container"),
}


@pytest.fixture
def weather(monkeypatch):
    def install(**plan):
        f = FakeOpenMeteo(**plan)
        monkeypatch.setattr(edb, "urlopen", f)
        monkeypatch.setattr(rw.time, "sleep", lambda s: None)
        monkeypatch.setattr(api_routes, "OPTIONS_WEATHER_PAUSE_S", 0.0)
        return f
    return install


def post(path, body, expect=200):
    r = client.post(path, json=body)
    assert r.status_code == expect, r.text
    return r.json()


def request_for(name, vessel):
    return {**CASES[name]["request"], **VESSELS[vessel]}


def analysis_body(route):
    return {k: route[k] for k in ("voyage_id", "route_signature", "coordinates", "total_distance_km")}


# ------------------------------------------------- phase 1 equals /route/options

@pytest.mark.parametrize("name,vessel", [
    ("singapore_rotterdam", "planned_speed"),
    ("singapore_rotterdam", "straight_line"),
    ("singapore_rotterdam", "default_speed"),
    ("mumbai_dubai", "planned_speed"),
    ("helsinki_tallinn", "planned_speed"),
    ("rotterdam_new_york", "straight_line"),
])
def test_plan_matches_options_except_weather(weather, name, vessel):
    weather()
    q = request_for(name, vessel)
    full = post("/route/options", q)
    plan = post("/route/plan", q)

    assert len(plan["routes"]) == len(full["routes"])
    for p, f in zip(plan["routes"], full["routes"]):
        same = set(f) - WEATHER_FIELDS - PHASE_ONLY
        assert {k: p[k] for k in same} == {k: f[k] for k in same}      # geometry, labels, ETA, fuel, notes
        assert p["weather_status"] == "pending" and not p["weather_available"]
        assert set(p["environmental_summary"]) == set(f["environmental_summary"])
        assert all(v is None for v in p["environmental_summary"].values())
        assert p["route_signature"].startswith("v1.")
    for k in ("note", "limitations", "discarded"):
        assert plan[k] == full[k]
    pc, fc = plan["comparison"], full["comparison"]
    for k in ("eta_basis", "eta_comparable", "fuel_comparable"):
        assert pc[k] == fc[k]
    assert pc["environment_comparable"] is False
    assert pc["notes"] == [n for n in fc["notes"] if not n.startswith(ENV_NOTE)]


def test_plan_makes_no_weather_requests(weather):
    f = weather()
    plan = post("/route/plan", request_for("singapore_rotterdam", "planned_speed"))
    assert len(plan["routes"]) == 3
    assert f.calls == {"marine": 0, "wind": 0}


def test_plan_unroutable_is_422_like_options(weather):
    weather()
    q = request_for("paris_inland_failure", "planned_speed")
    a = client.post("/route/options", json=q)
    b = client.post("/route/plan", json=q)
    assert a.status_code == b.status_code == 422
    assert a.json()["detail"] == b.json()["detail"]


# ------------------------------------------------- phase 2 equals the weather of /route/options

@pytest.mark.parametrize("name", ["singapore_rotterdam", "mumbai_dubai", "helsinki_tallinn"])
def test_analysis_gives_the_same_weather_as_options(weather, name):
    weather()
    q = request_for(name, "planned_speed")
    full = post("/route/options", q)
    plan = post("/route/plan", q)
    for p, f in zip(plan["routes"], full["routes"]):
        a = post("/route/analysis", analysis_body(p))
        assert a["voyage_id"] == p["voyage_id"] and a["route_signature"] == p["route_signature"]
        assert a["total_segments"] == f["total_segments"] == p["total_segments"]
        for k in WEATHER_FIELDS:
            assert a[k] == f[k], k
        assert a["weather_status"] == "complete"


def test_analysis_never_routes(weather, monkeypatch):
    weather()
    plan = post("/route/plan", request_for("mumbai_dubai", "planned_speed"))

    def boom(*a, **k):
        raise AssertionError("phase 2 must not generate a route")
    monkeypatch.setattr(routing_service, "calculate_route", boom)
    monkeypatch.setattr(alt, "calculate_route_options", boom)
    monkeypatch.setattr(api_routes, "calculate_route_options", boom)
    monkeypatch.setattr(dyn, "predict_eta", boom)                 # nor predict an ETA
    monkeypatch.setattr(dyn, "estimate_fuel_for_voyage", boom)    # nor estimate fuel
    a = post("/route/analysis", analysis_body(plan["routes"][0]))
    assert a["weather_status"] == "complete"


def test_analysis_rejects_changed_or_mismatched_routes(weather):
    weather()
    routes = post("/route/plan", request_for("singapore_rotterdam", "planned_speed"))["routes"]
    a, b = routes[0], routes[1]

    moved = analysis_body(a)
    moved["coordinates"] = [list(c) for c in a["coordinates"]]
    moved["coordinates"][3][1] += 0.01
    other_id = {**analysis_body(a), "voyage_id": b["voyage_id"]}
    other_sig = {**analysis_body(a), "route_signature": b["route_signature"]}
    longer = {**analysis_body(a), "total_distance_km": a["total_distance_km"] + 1}
    forged = {**analysis_body(a), "route_signature": "v1." + "0" * 64}
    for body in (moved, other_id, other_sig, longer, forged):
        r = client.post("/route/analysis", json=body)
        assert r.status_code == 409, body
        assert "Plan the route again" in r.json()["detail"]
    post("/route/analysis", analysis_body(a))       # the untouched route is accepted


def test_analysis_rejects_too_short_route():
    r = client.post("/route/analysis", json={"voyage_id": "VQ-X", "route_signature": "v1.x",
                                              "coordinates": [[1.0, 2.0]], "total_distance_km": 5})
    assert r.status_code == 422


RATE_LIMITED = HTTPError("https://marine-api.open-meteo.com/v1/marine", 429, "Too Many Requests", {}, None)


@pytest.mark.parametrize("plan_kw,expected", [
    (dict(marine=(TimeoutError("timed out"),), wind=(TimeoutError("timed out"),)), "unavailable"),
    (dict(marine=(RATE_LIMITED,)), "partial"),                     # HTTP 429 on every retry
])
def test_weather_failure_is_reported_not_raised(weather, plan_kw, expected):
    weather(**plan_kw)
    plan = post("/route/plan", request_for("mumbai_dubai", "planned_speed"))
    r = plan["routes"][0]
    assert r["eta_hours"] > 0 and r["fuel_prediction_available"]     # phase 1 unaffected
    a = post("/route/analysis", analysis_body(r))
    assert a["weather_status"] == expected
    assert a["weather_warnings"]


def test_analysis_requests_run_one_at_a_time_with_a_pause(weather, monkeypatch):
    weather()
    monkeypatch.setattr(time, "sleep", REAL_SLEEP)
    monkeypatch.setattr(api_routes, "OPTIONS_WEATHER_PAUSE_S", 0.15)
    monkeypatch.setattr(api_routes, "_last_analysis_end", 0.0)
    routes = post("/route/plan", request_for("singapore_rotterdam", "planned_speed"))["routes"]

    spans, active, peak = [], [0], [0]
    lock = threading.Lock()
    real = api_routes.analyze_route_environment

    def wrapped(*a, **k):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        start = time.monotonic()
        try:
            time.sleep(0.05)
            return real(*a, **k)
        finally:
            with lock:
                active[0] -= 1
                spans.append((start, time.monotonic()))
    monkeypatch.setattr(api_routes, "analyze_route_environment", wrapped)

    results = []
    threads = [threading.Thread(target=lambda r=r: results.append(client.post("/route/analysis", json=analysis_body(r))))
               for r in routes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [r.status_code for r in results] == [200] * len(routes)
    assert peak[0] == 1                                          # never two weather lookups at once
    spans.sort()
    for (_, end), (nxt, _) in zip(spans, spans[1:]):
        assert nxt - end >= 0.14                                 # the existing pause between lookups


# ------------------------------------------------- the single-request pipeline is unchanged

def test_split_pipeline_equals_single_pipeline(weather):
    weather()
    route = routing_service.calculate_route((72.85, 18.95), (55.05, 25.0), 1)
    kw = dict(route_coordinates=route["coordinates"], total_distance_km=route["total_distance_km"],
              vessel_type="container", speed_knots=16.0,
              vessel_characteristics={"power_kw": 40000, "vessel_max_speed_knots": 24.0},
              fuel_inputs={"engine_type": "slow_speed"})
    single = dyn.predict_dynamic_route_eta(**kw)
    core = dyn.predict_route_eta_and_fuel(**kw)
    env = dyn.analyze_route_environment(route["coordinates"], route["total_distance_km"])
    merged = {**core, **env}
    assert list(single) == list(core)                           # same fields, same order
    single.pop("voyage_id"), merged.pop("voyage_id")
    assert merged == single


def test_signature_survives_a_json_round_trip():
    coords = [(103.85, 1.25), (4.214, 52.0857), (-179.99999, -0.1)]
    s = sig.sign_route("VQ-ABC", coords, 15694.31)
    back = json.loads(json.dumps({"c": coords}))["c"]
    assert sig.verify_route(s, "VQ-ABC", back, 15694.31)
    assert not sig.verify_route(s, "VQ-ABD", back, 15694.31)
    assert not sig.verify_route(s, "VQ-ABC", back[:-1], 15694.31)


# ------------------------------------------------- input and load safety

def _signed_body():
    coords = [[72.85, 18.95], [55.05, 25.0]]
    signature = sig.sign_route("VQ-TEST", coords, 2000.0)
    return {"voyage_id": "VQ-TEST", "route_signature": signature, "coordinates": coords,
            "total_distance_km": 2000.0}


def test_non_ascii_signature_is_rejected_not_an_error(weather):
    weather()
    post("/route/analysis", {**_signed_body(), "route_signature": "\u00e9" * 64}, expect=409)


@pytest.mark.parametrize("path", ["/route/options", "/route/plan"])
def test_same_origin_and_destination_is_a_client_error(weather, path):
    weather()
    point = {"lon": 55.05, "lat": 25.0}
    body = {"origin": point, "destination": point, **VESSELS["planned_speed"]}
    assert "greater than zero" in post(path, body, expect=400)["detail"]


def test_analysis_is_refused_when_the_queue_is_full(weather, monkeypatch):
    weather()
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(api_routes, "_ANALYSIS_SLOTS", slots)
    assert slots.acquire(blocking=False)                          # someone else holds the only place
    r = client.post("/route/analysis", json=_signed_body())
    assert r.status_code == 503 and r.headers["Retry-After"] == "10"
    slots.release()
    post("/route/analysis", _signed_body())
    post("/route/analysis", _signed_body())                       # the place is given back each time
