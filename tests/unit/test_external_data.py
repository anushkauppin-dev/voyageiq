"""Provider failures, malformed answers, caching and connection handling (local server only)."""
import io
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError

import pytest

from app.ml.data import environmental_dataset_builder as edb
from app.ml.data import http_client
from app.ml.eta import dynamic_eta_pipeline as pipeline
from app.ml.eta import route_weather as rw

ROUTE = [(13.0506, 55.2687), (12.0979, 54.1490)]          # 3 segments
GOOD = {"marine": {"wave_height": 1.0}, "wind": {"wind_speed_10m": 5.0, "wind_direction_10m": 90}}


@pytest.fixture
def provider(monkeypatch):
    """provider(marine=..., wind=...): each is one location's answer (repeated for every location),
    a function of the location index, an exception factory, or ("raw", whole body)."""
    def install(**answers):
        calls = []

        def fake(url, timeout=None):
            source = "marine" if "marine-api" in url else "wind"
            calls.append(source)
            answer = answers.get(source, {"current": GOOD[source]})
            if isinstance(answer, type(lambda: 0)) and answer.__code__.co_argcount == 0:
                raise answer()
            if isinstance(answer, tuple):
                return io.BytesIO(json.dumps(answer[1]).encode())
            n = url.split("latitude=")[1].split("&")[0].count("%2C") + 1
            return io.BytesIO(json.dumps([answer(i) if callable(answer) else answer for i in range(n)]).encode())
        monkeypatch.setattr(edb, "urlopen", fake)
        return calls
    return install


@pytest.fixture
def sleeps(monkeypatch):
    waits = []
    monkeypatch.setattr(rw.time, "sleep", waits.append)
    return waits


# ------------------------------------------------------------ malformed answers are missing data

@pytest.mark.parametrize("marine", [
    {"current": None}, {"current": []}, "oops", None, {}, {"current": {"wave_height": None}},
    {"current": {"wave_height": "n/a"}}, {"current": {"wave_height": float("nan")}},
    {"current": {"wave_height": float("inf")}}, {"current": {"wave_height": -3}},
    {"current": {"wave_height": 9999}}, {"current": {"wave_height": True}},
    {"current": {"ocean_current_velocity": "x"}, "current_units": None},
    ("raw", {"error": True, "reason": "bad parameter"}), ("raw", "text"), ("raw", 5), ("raw", []),
], ids=str)
def test_malformed_marine_data_is_missing_not_zero_and_not_an_error(provider, sleeps, marine):
    provider(marine=marine)
    r = pipeline.analyze_route_environment(ROUTE, 134.3)
    assert r["weather_status"] == "partial"
    source = r["weather_sources"]["marine"]
    assert source["status"] == "unavailable" and source["segments_with_data"] == 0 and source["error"]
    s = r["environmental_summary"]
    assert s["avg_wave_height_m"] is None and s["max_wave_height_m"] is None and s["avg_current_velocity_ms"] is None
    assert s["avg_wind_speed_ms"] == s["max_wind_speed_ms"] == 5.0
    json.dumps(r, allow_nan=False)


def test_one_rough_segment_is_not_hidden_by_the_average(provider):
    provider(marine=lambda i: {"current": {"wave_height": 9.0 if i == 1 else 1.0}})
    s = pipeline.analyze_route_environment(ROUTE, 134.3)["environmental_summary"]
    assert s["avg_wave_height_m"] == pytest.approx(11 / 3, abs=1e-3)
    assert s["max_wave_height_m"] == 9.0


def test_segments_without_data_are_left_out_of_the_average(provider):
    provider(marine=lambda i: {"current": {"wave_height": None if i == 1 else 2.0}})
    r = pipeline.analyze_route_environment(ROUTE, 134.3)
    assert r["environmental_summary"]["avg_wave_height_m"] == 2.0
    assert r["weather_sources"]["marine"]["status"] == "partial"
    assert r["weather_sources"]["marine"]["segments_with_data"] == 2


def test_pending_and_finished_summaries_have_the_same_fields(provider):
    provider()
    done = pipeline.analyze_route_environment(ROUTE, 134.3)["environmental_summary"]
    assert set(done) == set(pipeline.pending_environment()["environmental_summary"])


# ------------------------------------------------------------ retries

def busy(code, retry_after):
    return lambda: HTTPError("u", code, "busy", {"Retry-After": retry_after}, io.BytesIO(b""))


def test_retry_after_is_respected(provider, sleeps):
    calls = provider(wind=busy(503, "7"))
    rw.fetch_route_weather([{"midpoint_lat": 1, "midpoint_lon": 2}])
    assert calls.count("wind") == rw.MAX_ATTEMPTS and sleeps == [7.0, 7.0]


def test_no_retry_when_the_requested_pause_exceeds_the_budget(provider, sleeps):
    calls = provider(wind=busy(429, "3600"))
    _, info = rw.fetch_route_weather([{"midpoint_lat": 1, "midpoint_lon": 2}])
    assert calls.count("wind") == 1 and sleeps == []
    assert "429" in info["weather_sources"]["wind"]["error"]


@pytest.mark.parametrize("header", ["soon", "-5", "nan", "inf", "Wed, 21 Oct 2026 07:28:00 GMT"])
def test_unusable_retry_after_uses_the_normal_backoff(provider, sleeps, header):
    provider(wind=busy(503, header))
    rw.fetch_route_weather([{"midpoint_lat": 1, "midpoint_lon": 2}])
    assert sleeps == list(rw.BACKOFF_S)


# ------------------------------------------------------------ cache and counters

def test_expired_entries_are_dropped_when_new_ones_arrive(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(rw, "_monotonic", lambda: now[0])
    for i in range(5):
        rw._cache_put("marine", (str(i), "0"), {"current": {}})
    now[0] = rw.CACHE_TTL_S
    rw._cache_put("marine", ("new", "0"), {"current": {}})
    assert list(rw._cache) == [("marine", "new", "0")]


def test_counters(provider, sleeps):
    provider(wind=lambda: URLError("down"))
    feats = [{"midpoint_lat": i, "midpoint_lon": 2} for i in range(3)]
    rw.fetch_route_weather(feats)
    rw.fetch_route_weather(feats)
    m = rw.metrics()
    assert m["cache_hits"] == 3 and m["cache_misses"] == 9 and m["cache_entries"] == 3
    assert m["provider_requests"] == 1 + 2 * rw.MAX_ATTEMPTS and m["provider_failures"] == 2 * rw.MAX_ATTEMPTS


# ------------------------------------------------------------ HTTP client

@pytest.fixture
def server():
    state = {"connections": set(), "hits": 0}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            state["connections"].add(self.client_address)
            state["hits"] += 1
            if self.path == "/reset":
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            if self.path == "/drip":                     # never pauses for long, never finishes in time
                self.send_response(200)
                self.send_header("Content-Length", "1000")
                self.end_headers()
                try:
                    for _ in range(1000):
                        self.wfile.write(b"x")
                        self.wfile.flush()
                        time.sleep(0.05)
                except OSError:
                    pass
                return
            code = 429 if self.path == "/limited" else 200
            body = b'{"reason": "slow down"}' if code == 429 else b"[1]"
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Retry-After", "3")
            self.end_headers()
            self.wfile.write(body)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    http_client.close()
    yield f"http://127.0.0.1:{httpd.server_port}", state
    http_client.close()
    httpd.shutdown()
    httpd.server_close()


def test_connections_are_reused_and_client_reopens_after_close(server):
    url, state = server
    for _ in range(5):
        with http_client.urlopen(url, timeout=2) as r:
            assert r.read() == b"[1]"
    assert len(state["connections"]) == 1
    http_client.close()
    assert http_client.urlopen(url, timeout=2).read() == b"[1]"
    assert len(state["connections"]) == 2


def test_http_error_keeps_code_body_and_headers(server):
    with pytest.raises(HTTPError) as e:
        http_client.urlopen(server[0] + "/limited", timeout=2)
    assert e.value.code == 429 and rw._rate_limit_reason(e.value) == "slow down" and rw._retry_after_s(e.value) == 3


def test_timeout_covers_the_whole_answer(server):
    start = time.monotonic()
    with pytest.raises(TimeoutError):
        http_client.urlopen(server[0] + "/drip", timeout=0.3)
    assert time.monotonic() - start < 1.5


def test_dropped_and_refused_connections_are_transient(server):
    for url in (server[0] + "/reset", "http://127.0.0.1:1/"):
        with pytest.raises(URLError) as e:
            http_client.urlopen(url, timeout=2)
        assert rw._is_transient(e.value)


def test_oversized_answer_is_refused(server, monkeypatch):
    monkeypatch.setattr(http_client, "MAX_RESPONSE_BYTES", 2)
    with pytest.raises(URLError, match="too large"):
        http_client.urlopen(server[0], timeout=2)
