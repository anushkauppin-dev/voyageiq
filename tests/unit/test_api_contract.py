"""Validation, error responses, health, metrics and logging of the API (no dataset, no network)."""
import json
import logging
import re
import threading

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import routes as api
from app.core import observability as obs
from app.core.config import Settings
from app.geo.data_loader import DatasetUnavailable, data_loader
from app.geo.spatial_index import spatial_index
from app.main import app
from app.ml.eta import dynamic_eta_pipeline as pipeline
from app.routing.global_graph import global_graph
from app.services import route_signature

client = TestClient(app, raise_server_exceptions=False)
ENDS = {"origin": {"lon": 13.05, "lat": 55.27}, "destination": {"lon": 12.1, "lat": 54.15}}
ETA = {**ENDS, "vessel_type": "container", "speed_knots": 15}
ROUTE = {"route_found": True, "coordinates": [(13.05, 55.27), (12.1, 54.15)], "total_distance_km": 139.0,
         "global_nodes_count": 2, "global_edges_count": 1, "regional_nodes_count": 2, "regional_edges_count": 1,
         "refinement_level_reached": 1, "traversed_chokepoints": [], "warnings": []}
NO_ROUTE = {**ROUTE, "route_found": False, "coordinates": [], "error_detail": "situated inland"}
ROUTE_PATHS = ["/route", "/route/debug", "/route/eta", "/route/options", "/route/plan"]


@pytest.fixture
def routing(monkeypatch):
    """Replaces the routing engine: routing(result) or routing(exception)."""
    def install(outcome):
        def fake(*args, **kwargs):
            if isinstance(outcome, BaseException):
                raise outcome
            return dict(outcome)
        monkeypatch.setattr(api.routing_service, "calculate_route", fake)
        monkeypatch.setattr(api, "calculate_route_options", lambda *a, **k: {
            "routes": [{**fake(), "route_option": {"kind": "primary", "label": "Standard route", "is_shortest": True,
                                                   "distance_ratio": 1.0, "validation": "passed"}}],
            "note": None, "limitations": [], "discarded": []})
    return install


@pytest.fixture
def no_dataset(monkeypatch):
    def missing():
        raise DatasetUnavailable("/srv/private/water.parquet not found")
    monkeypatch.setattr(data_loader, "_geometries", None)
    monkeypatch.setattr(data_loader, "load", missing)
    monkeypatch.setattr(spatial_index, "_tree", None)
    monkeypatch.setattr(spatial_index, "_geometries", None)
    monkeypatch.setattr(global_graph, "_graph", None)
    monkeypatch.setattr(global_graph, "cache_path", data_loader.shapefile_path / "missing")


# ------------------------------------------------------------ validation

@pytest.mark.parametrize("path", ROUTE_PATHS)
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "181", '"east"', "null"])
def test_invalid_coordinates_are_422_everywhere(path, value):
    body = json.dumps(ETA).replace('"lon": 13.05', f'"lon": {value}')
    r = client.post(path, content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["loc"] == ["body", "origin", "lon"] and r.json()["detail"][0]["msg"]


@pytest.mark.parametrize("field", ["speed_knots", "dwt", "power_kw", "draft_m", "breadth_m", "vessel_max_speed_knots",
                                   "gross_tonnage", "teu_capacity"])
@pytest.mark.parametrize("value", ["NaN", "Infinity", "0", "-1"])
def test_vessel_numbers_must_be_positive_and_finite(field, value):
    body = json.dumps({k: v for k, v in ETA.items() if k != field})[:-1] + f', "{field}": {value}}}'
    r = client.post("/route/eta", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", field]


@pytest.mark.parametrize("change", [{"coordinates": [[200, 0], [1, 1]]}, {"coordinates": [[1, 95], [1, 1]]},
                                    {"total_distance_km": -1}, {"coordinates": [[1, 1]]}])
def test_analysis_request_is_validated(change):
    body = {"voyage_id": "V", "route_signature": "v1.x", "coordinates": [[1, 1], [2, 2]], "total_distance_km": 5}
    assert client.post("/route/analysis", json=body).status_code == 409           # well formed but not signed
    assert client.post("/route/analysis", json={**body, **change}).status_code == 422


def test_malformed_json_is_422():
    r = client.post("/route", content="{", headers={"content-type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)


# ------------------------------------------------------------ errors

@pytest.mark.parametrize("path", ROUTE_PATHS)
def test_internal_errors_are_logged_but_not_disclosed(routing, caplog, path):
    routing(RuntimeError("secret /srv/private/path"))
    r = client.post(path, json=ETA)
    assert r.status_code == 500 and "secret" not in r.text
    assert r.headers["X-Request-ID"] in r.json()["detail"]
    assert "secret" in caplog.text


@pytest.mark.parametrize("path", ROUTE_PATHS)
def test_value_errors_are_400(routing, path):
    routing(ValueError("Route distance must be greater than zero."))
    r = client.post(path, json=ETA)
    assert (r.status_code, r.json()) == (400, {"detail": "Route distance must be greater than zero."})


@pytest.mark.parametrize("path", ROUTE_PATHS[2:])
def test_no_route_is_422_with_the_reason(routing, path):
    routing(NO_ROUTE)
    r = client.post(path, json=ETA)
    assert (r.status_code, r.json()) == (422, {"detail": "situated inland"})


def test_plain_route_reports_no_route_in_the_body(routing):
    routing(NO_ROUTE)
    r = client.post("/route", json=ENDS)
    assert r.status_code == 200 and r.json()["route_found"] is False and r.json()["error_detail"] == "situated inland"


@pytest.mark.parametrize("path", ROUTE_PATHS)
def test_missing_dataset_is_503_not_a_failed_route(no_dataset, path):
    r = client.post(path, json=ETA)
    assert r.status_code == 503 and "private" not in r.text


def test_plan_passes_every_input_to_the_pipeline(routing, monkeypatch):
    routing(ROUTE)
    seen = {}
    real = api.predict_route_eta_and_fuel
    monkeypatch.setattr(api, "predict_route_eta_and_fuel", lambda **kw: seen.update(kw) or real(**kw))
    extra = {"dwt": 1.0, "power_kw": 2000.0, "draft_m": 3.0, "breadth_m": 4.0, "vessel_max_speed_knots": 20.0,
             "ice_class": "IA", "engine_type": "slow_speed", "fuel_type": "residual", "gross_tonnage": 5.0,
             "teu_capacity": 6.0}
    r = client.post("/route/plan", json={**ETA, **extra})
    assert r.status_code == 200, r.text
    flat = {**seen, **seen["vessel_characteristics"], **seen["fuel_inputs"]}
    assert all(flat[k] == v for k, v in extra.items()) and flat["speed_knots"] == 15


# ------------------------------------------------------------ health and metrics

def test_health_without_data_is_degraded_not_an_error(no_dataset):
    for prefix in ("", "/api"):
        r = client.get(prefix + "/health")
        assert r.status_code == 200
        assert r.json()["status"] == "degraded" and r.json()["data_loaded"] is False and r.json()["graph_nodes"] == 0


def test_readiness_follows_the_data_and_never_loads_it(no_dataset, monkeypatch):
    r = client.get("/health/ready")
    assert r.status_code == 503 and r.json() == {
        "status": "not_ready", "checks": {"spatial_index": False, "routing_graph": False}}
    assert client.get("/health/live").json() == {"status": "alive"}
    monkeypatch.setattr(spatial_index, "_tree", object())
    monkeypatch.setattr(global_graph, "_graph", object())
    assert client.get("/health/ready").status_code == 200


def test_startup_without_data_still_serves(no_dataset):
    with TestClient(app) as c:
        assert c.get("/health/live").status_code == 200
        assert c.get("/health/ready").status_code == 503


def test_metrics_count_by_route_template(routing):
    def count(name):
        return client.get("/metrics").json()["requests"].get(name, {}).get("count", 0)
    routing(ROUTE)
    before, unknown = count("POST /route"), count("- unmatched")
    client.post("/route", json=ENDS)
    client.get("/no-such-page-1")
    client.get("/no-such-page-2")
    m = client.get("/metrics").json()
    assert m["requests"]["POST /route"]["count"] == before + 1
    assert m["requests"]["- unmatched"]["count"] == unknown + 2
    assert not any("no-such-page" in name for name in m["requests"])
    assert m["requests_in_progress"] == 1                          # the metrics request itself
    assert {"cache_hits", "provider_requests", "cooldowns_until"} <= set(m["weather"])


def test_slow_weather_does_not_block_other_requests(routing, monkeypatch):
    routing(ROUTE)
    started, release = threading.Event(), threading.Event()

    def slow(features):
        started.set()
        assert release.wait(10)
        raise ValueError("done")
    monkeypatch.setattr(pipeline, "fetch_route_weather", slow)
    with TestClient(app, raise_server_exceptions=False) as c:
        worker = threading.Thread(target=c.post, args=("/route/eta",), kwargs={"json": ETA})
        worker.start()
        try:
            assert started.wait(10)
            assert c.get("/health/live").status_code == 200        # answered while the lookup is waiting
        finally:
            release.set()
            worker.join()


# ------------------------------------------------------------ request IDs and logs

def test_request_id_is_kept_when_valid_and_replaced_otherwise():
    assert client.get("/", headers={"X-Request-ID": "abc-123_X"}).headers["X-Request-ID"] == "abc-123_X"
    for bad in ("a b", "x" * 65, 'a"}'):
        assert re.fullmatch("[0-9a-f]{32}", client.get("/", headers={"X-Request-ID": bad}).headers["X-Request-ID"])


def test_requests_are_logged_without_their_content(routing, caplog):
    routing(ROUTE)
    with caplog.at_level(logging.INFO):
        client.post("/route?token=hunter2", json=ENDS, headers={"Authorization": "Bearer hunter3"})
    line = next(r for r in caplog.records if r.name == "voyageiq.access")
    assert line.fields["route"] == "/route" and line.fields["status"] == 200
    assert "hunter" not in caplog.text and "13.05" not in caplog.text


def test_json_log_lines():
    try:
        raise RuntimeError("broken")
    except RuntimeError as e:
        record = logging.LogRecord("x", logging.ERROR, "f", 1, "two\nlines %s", ("é",), (RuntimeError, e, e.__traceback__))
    record.fields = {"status": 500}
    line = obs.JsonFormatter().format(record)
    entry = json.loads(line)
    assert "\n" not in line and entry["message"] == "two\nlines é" and entry["status"] == 500
    assert "RuntimeError: broken" in entry["exception"]


# ------------------------------------------------------------ responses and settings

def test_long_responses_are_compressed(routing):
    routing({**ROUTE, "coordinates": [(i / 10, 0) for i in range(1000)]})
    r = client.post("/route", json=ENDS, headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip" and len(r.json()["coordinates"]) == 1000
    assert int(r.headers["content-length"]) < len(r.content) / 2


def test_wildcard_cors_does_not_allow_credentials():
    r = client.get("/", headers={"Origin": "https://example.org"})
    assert r.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in r.headers


def test_settings_from_environment(monkeypatch):
    for name in ("CORS_ORIGINS", "LOG_LEVEL", "LOG_FORMAT"):
        monkeypatch.delenv(f"VOYAGEIQ_{name}", raising=False)
    assert Settings.from_environment().cors_origins == ["*"]
    monkeypatch.setenv("VOYAGEIQ_CORS_ORIGINS", "https://a.example/, https://b.example")
    monkeypatch.setenv("VOYAGEIQ_LOG_LEVEL", "debug")
    monkeypatch.setenv("VOYAGEIQ_LOG_FORMAT", "json")
    s = Settings.from_environment()
    assert (s.cors_origins, s.log_level, s.log_format) == (["https://a.example", "https://b.example"], "DEBUG", "json")
    monkeypatch.setenv("VOYAGEIQ_LOG_LEVEL", "loud")
    with pytest.raises(ValidationError):
        Settings.from_environment()


def test_signature_rejects_any_change():
    coords = [(1.0, 2.0), (3.0, 4.0)]
    s = route_signature.sign_route("V", coords, 10.0)
    assert route_signature.verify_route(s, "V", coords, 10.0)
    for args in ((s, "W", coords, 10.0), (s, "V", coords[::-1], 10.0), (s, "V", coords, 10.1), ("", "V", coords, 10.0),
                 (None, "V", coords, 10.0), (s[:-1], "V", coords, 10.0), ("é", "V", coords, 10.0)):
        assert not route_signature.verify_route(*args)
