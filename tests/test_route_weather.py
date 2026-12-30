"""
Weather fault-tolerance tests for /route/eta.

Open-Meteo is replaced by a fake `urlopen` so failures (connection reset,
timeouts, HTTP errors, bad JSON) are deterministic. The route comes from the
real routing engine (Trelleborg -> Rostock).
"""

import io
import json
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta import route_weather as rw
from app.ml.eta.dynamic_eta_pipeline import predict_dynamic_route_eta
from app.ml.features.feature_extractor import extract_route_features
from app.ml.features.route_segmenter import segment_route

ROUTE = [(13.0506, 55.2687), (12.0979, 54.1490)]
ROUTE_KM = 134.32
RESET = URLError(ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host"))


def features_for(coords):
    return extract_route_features(segment_route(coords, max_segment_km=50.0))


class FakeOpenMeteo:
    """Fake urlopen. `plan[source]` is a list of outcomes used in order
    (the last one repeats): "ok", "bad_json", or an exception instance."""

    def __init__(self, marine=("ok",), wind=("ok",)):
        self.plan = {"marine": list(marine), "wind": list(wind)}
        self.calls = {"marine": 0, "wind": 0}
        self.timeouts = []

    def __call__(self, url, timeout=None):
        self.timeouts.append(timeout)
        source = "marine" if "marine-api" in url else "wind"
        plan = self.plan[source]
        outcome = plan[min(self.calls[source], len(plan) - 1)]
        self.calls[source] += 1
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome == "bad_json":
            return io.BytesIO(b"<html>bad gateway</html>")
        n = len(parse_qs(urlparse(url).query)["latitude"][0].split(","))
        current = ({"time": "2026-12-12T10:00", "wave_height": 1.2, "wave_direction": 200,
                    "wave_period": 5.0, "ocean_current_velocity": 0.3, "ocean_current_direction": 90,
                    "sea_surface_temperature": 7.5} if source == "marine"
                   else {"time": "2026-12-12T10:00", "wind_speed_10m": 8.0, "wind_direction_10m": 270})
        return io.BytesIO(json.dumps([{"current": current}] * n).encode())


@pytest.fixture
def fake(monkeypatch):
    def install(**plan):
        f = FakeOpenMeteo(**plan)
        monkeypatch.setattr(edb, "urlopen", f)
        monkeypatch.setattr(rw.time, "sleep", lambda s: None)   # no real backoff waits
        return f
    return install


# ------------------------------------------------------------ route_weather

def test_successful_weather_response(fake):
    f = fake()
    feats = features_for(ROUTE)
    records, info = rw.fetch_route_weather(feats)
    assert info["weather_status"] == "complete" and info["weather_available"] is True
    assert info["weather_warnings"] == []
    assert len(records) == len(feats)
    assert all(r["wind_speed_10m"] == 8.0 and r["wave_height"] == 1.2 for r in records)
    assert f.calls == {"marine": 1, "wind": 1}
    assert all(t <= rw.REQUEST_TIMEOUT_S for t in f.timeouts)


def test_connection_reset_is_retried_then_succeeds(fake):
    f = fake(wind=[RESET, "ok"])
    records, info = rw.fetch_route_weather(features_for(ROUTE))
    assert info["weather_status"] == "complete"
    assert f.calls["wind"] == 2
    assert records[0]["wind_speed_10m"] == 8.0


def test_persistent_connection_reset_gives_partial_weather(fake):
    f = fake(wind=[RESET])
    records, info = rw.fetch_route_weather(features_for(ROUTE))
    assert f.calls["wind"] == rw.MAX_ATTEMPTS
    assert info["weather_status"] == "partial" and info["weather_available"] is True
    assert info["weather_sources"]["wind"]["status"] == "unavailable"
    assert info["weather_sources"]["wind"]["error"] == "connection reset by remote host"
    assert info["weather_sources"]["marine"]["status"] == "ok"
    assert all(r["wind_speed_10m"] is None and r["wave_height"] == 1.2 for r in records)
    assert any("Wind data unavailable" in w for w in info["weather_warnings"])


@pytest.mark.parametrize("exc", [URLError(socket.timeout("timed out")), TimeoutError("timed out")],
                         ids=["urlerror-timeout", "socket-timeout"])
def test_timeouts_make_weather_unavailable(fake, exc):
    f = fake(marine=[exc], wind=[exc])
    records, info = rw.fetch_route_weather(features_for(ROUTE))
    assert f.calls == {"marine": rw.MAX_ATTEMPTS, "wind": rw.MAX_ATTEMPTS}
    assert info["weather_status"] == "unavailable" and info["weather_available"] is False
    assert info["weather_sources"]["marine"]["error"] == "timeout"
    assert all(r["wave_height"] is None and r["wind_speed_10m"] is None for r in records)


def test_http_client_error_not_retried_server_error_retried(fake):
    bad_request = HTTPError("u", 400, "Bad Request", {}, None)
    unavailable = HTTPError("u", 503, "Service Unavailable", {}, None)
    f = fake(marine=[bad_request], wind=[unavailable, "ok"])
    _, info = rw.fetch_route_weather(features_for(ROUTE))
    assert f.calls == {"marine": 1, "wind": 2}
    assert info["weather_sources"]["marine"] == {"status": "unavailable", "segments_with_data": 0,
                                                 "error": "HTTP 400"}
    assert info["weather_sources"]["wind"]["status"] == "ok"


def test_invalid_json_reported(fake):
    f = fake(marine=["bad_json"])
    _, info = rw.fetch_route_weather(features_for(ROUTE))
    assert f.calls["marine"] == 1
    assert info["weather_sources"]["marine"]["error"] == "invalid JSON response"


def test_failed_source_is_skipped_for_remaining_batches(fake):
    # Long Baltic route (> 20 segments of 50 km = several API batches).
    long_route = [(10.9, 54.4), (14.0, 55.0), (18.0, 55.5), (20.0, 57.5), (21.5, 59.5), (24.9, 60.0)]
    feats = features_for(long_route)
    assert len(feats) > rw.BATCH_SIZE
    f = fake(wind=[RESET])
    records, info = rw.fetch_route_weather(feats)
    assert f.calls["wind"] == rw.MAX_ATTEMPTS                  # not repeated per batch
    assert f.calls["marine"] == -(-len(feats) // rw.BATCH_SIZE)  # one call per batch
    assert info["weather_sources"]["marine"]["segments_with_data"] == len(feats)


def test_time_budget_stops_fetching(fake):
    f = fake(marine=[RESET], wind=[RESET])
    _, info = rw.fetch_route_weather(features_for(ROUTE), budget_s=0)
    assert f.calls == {"marine": 0, "wind": 0}
    assert info["weather_status"] == "unavailable"
    assert "budget" in info["weather_sources"]["wind"]["error"]


# ------------------------------------------------------------ pipeline + API

def test_pipeline_returns_ml_eta_when_weather_down(fake):
    fake(marine=[RESET], wind=[URLError(socket.timeout("timed out"))])
    r = predict_dynamic_route_eta(ROUTE, ROUTE_KM, "passenger")
    assert r["prediction_source"] == "ml" and r["eta_hours"] > 0
    assert r["weather_available"] is False and r["weather_status"] == "unavailable"
    assert all(v is None for v in r["environmental_summary"].values())


def test_route_eta_api_weather_down_returns_200(fake):
    fake(marine=[RESET], wind=[RESET])
    client = TestClient(app)
    resp = client.post("/route/eta", json={
        "origin": {"lon": 13.0506, "lat": 55.2687}, "destination": {"lon": 12.0979, "lat": 54.1490},
        "vessel_type": "passenger"})
    assert resp.status_code == 200, resp.text
    d = resp.json()
    assert d["route_found"] is True and d["eta_hours"] > 0
    assert d["prediction_source"] == "ml"
    assert d["weather_status"] == "unavailable" and d["weather_available"] is False
    assert len(d["weather_warnings"]) == 2
    assert d["environmental_summary"]["avg_wind_speed_ms"] is None


def test_route_eta_api_partial_weather(fake):
    fake(wind=[RESET])
    client = TestClient(app)
    d = client.post("/route/eta", json={
        "origin": {"lon": 13.0506, "lat": 55.2687}, "destination": {"lon": 12.0979, "lat": 54.1490},
        "vessel_type": "container", "speed_knots": 15}).json()
    assert d["weather_status"] == "partial"
    assert d["environmental_summary"]["avg_wave_height_m"] == 1.2
    assert d["environmental_summary"]["avg_wind_speed_ms"] is None
    assert d["eta_hours"] == round(d["total_distance_km"] / (15 * 1.852), 2)
