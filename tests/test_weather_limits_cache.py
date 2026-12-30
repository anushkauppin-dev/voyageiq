"""
Open-Meteo rate-limit classification, cooldowns, exact-coordinate reuse and the 15-minute
cache in app.ml.eta.route_weather. Open-Meteo is replaced by a fake urlopen and both
clocks are controlled, so nothing depends on the network or the wall clock.
"""

import io
import json
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest

from app.ml.data import environmental_dataset_builder as edb
from app.ml.eta import route_weather as rw
from app.ml.features.feature_extractor import extract_route_features
from app.ml.features.route_segmenter import segment_route

DAILY = "Daily API request limit exceeded. Please try again tomorrow."
HOURLY = "Hourly API request limit exceeded. Please try again in the next hour."
MINUTELY = "Minutely API request limit exceeded. Please try again in one minute."


def segs(*coords):
    """Synthetic route features: one per (lat, lon) midpoint, in order."""
    return [{"segment_id": i, "midpoint_lat": lat, "midpoint_lon": lon} for i, (lat, lon) in enumerate(coords)]


def many(n, lat0=10.0):
    return segs(*[(lat0 + i * 0.5, 60.0) for i in range(n)])


def http429(reason=None, raw=None):
    body = raw if raw is not None else (json.dumps({"reason": reason, "error": True}).encode() if reason else b"")
    return HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO(body))


class Provider:
    """Fake urlopen. Each answer carries the coordinate it was asked for, so the mapping back to
    segments can be checked. `plan[source]` is a list of outcomes used in order (the last one
    repeats): "ok" or an exception (a factory is called to get a fresh exception)."""

    def __init__(self, marine=("ok",), wind=("ok",), time_label="2026-12-24T10:00"):
        self.plan = {"marine": list(marine), "wind": list(wind)}
        self.requests = {"marine": [], "wind": []}  # list of coordinate lists, one per HTTP request
        self.time_label = time_label

    def __call__(self, url, timeout=None):
        source = "marine" if "marine-api" in url else "wind"
        q = parse_qs(urlparse(url).query)
        lats, lons = q["latitude"][0].split(","), q["longitude"][0].split(",")
        plan = self.plan[source]
        outcome = plan[min(len(self.requests[source]), len(plan) - 1)]
        self.requests[source].append(list(zip(lats, lons)))
        if callable(outcome):
            raise outcome()
        if isinstance(outcome, BaseException):
            raise outcome
        out = []
        for lat, lon in zip(lats, lons):
            cur = {"time": self.time_label, "lat": lat, "lon": lon}
            cur.update({"wave_height": 1.0} if source == "marine" else {"wind_speed_10m": 5.0})
            out.append({"current": cur})
        return io.BytesIO(json.dumps(out).encode())

    def n(self, source):
        return len(self.requests[source])

    def locations(self, source):
        return sum(len(r) for r in self.requests[source])


class Clock:
    def __init__(self, utc=datetime(2026, 12, 24, 7, 30, tzinfo=timezone.utc), mono=1000.0):
        self.utc, self.mono = utc, mono


@pytest.fixture
def env(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(rw, "_utcnow", lambda: clock.utc)
    monkeypatch.setattr(rw, "_monotonic", lambda: clock.mono)
    monkeypatch.setattr(rw.time, "sleep", lambda s: None)

    def install(**plan):
        p = Provider(**plan)
        monkeypatch.setattr(edb, "urlopen", p)
        return p
    return install, clock


# ------------------------------------------------------------------ rate limits

def test_daily_limit_classified_not_retried_and_reported(env):
    install, clock = env
    p = install(marine=[lambda: http429(DAILY)])
    records, info = rw.fetch_route_weather(many(3))
    assert p.n("marine") == 1                                    # no retry
    m = info["weather_sources"]["marine"]
    assert m["status"] == "unavailable" and m["rate_limit"] == "daily"
    assert m["retry_after_utc"] == "2026-12-25T00:00:00Z"
    assert "daily request limit reached" in m["error"] and DAILY in m["error"]
    assert "2026-12-25 00:00 UTC" in m["error"]
    assert "HTTP 429" not in m["error"]                          # not a generic code
    warn = " ".join(info["weather_warnings"])
    assert "Marine" in warn and DAILY in warn
    # wind unaffected
    assert info["weather_sources"]["wind"]["status"] == "ok"
    assert all(r["wind_speed_10m"] == 5.0 and r["wave_height"] is None for r in records)


def test_daily_cooldown_skips_later_routes_until_midnight_utc(env):
    install, clock = env
    p = install(marine=[lambda: http429(DAILY), "ok"])
    rw.fetch_route_weather(many(3))
    assert p.n("marine") == 1
    # Route B, later the same day: no marine request at all.
    clock.utc = datetime(2026, 12, 24, 23, 59, 59, tzinfo=timezone.utc)
    _, info = rw.fetch_route_weather(many(4, lat0=30.0))
    assert p.n("marine") == 1
    assert "no request sent during the cooldown" in info["weather_sources"]["marine"]["error"]
    assert info["weather_sources"]["marine"]["retry_after_utc"] == "2026-12-25T00:00:00Z"
    assert p.n("wind") == 2                                      # the other source keeps working
    # After 00:00 UTC the provider is asked again.
    clock.utc = datetime(2026, 12, 25, 0, 0, 0, tzinfo=timezone.utc)
    _, info = rw.fetch_route_weather(many(4, lat0=30.0))
    assert p.n("marine") == 2
    assert info["weather_sources"]["marine"]["status"] == "ok"
    assert "rate_limit" not in info["weather_sources"]["marine"]


def test_hourly_limit_not_retried_cooldown_to_next_full_hour(env):
    install, clock = env
    clock.utc = datetime(2026, 12, 24, 7, 42, 13, tzinfo=timezone.utc)
    p = install(wind=[lambda: http429(HOURLY), "ok"])
    _, info = rw.fetch_route_weather(many(2))
    w = info["weather_sources"]["wind"]
    assert p.n("wind") == 1
    assert w["rate_limit"] == "hourly" and w["retry_after_utc"] == "2026-12-24T08:00:00Z"
    assert "hourly request limit reached" in w["error"] and "2026-12-24 08:00 UTC" in w["error"]
    clock.utc = datetime(2026, 12, 24, 7, 59, 59, tzinfo=timezone.utc)
    rw.fetch_route_weather(many(2, lat0=40.0))
    assert p.n("wind") == 1
    clock.utc = datetime(2026, 12, 24, 8, 0, 0, tzinfo=timezone.utc)
    _, info = rw.fetch_route_weather(many(2, lat0=40.0))
    assert p.n("wind") == 2 and info["weather_sources"]["wind"]["status"] == "ok"


def test_minutely_limit_keeps_bounded_retry_without_cooldown(env):
    install, _ = env
    p = install(marine=[lambda: http429(MINUTELY)])
    _, info = rw.fetch_route_weather(many(2))
    m = info["weather_sources"]["marine"]
    assert p.n("marine") == rw.MAX_ATTEMPTS
    assert MINUTELY in m["error"] and "daily" not in m["error"].lower()
    assert "rate_limit" not in m and "retry_after_utc" not in m
    p2 = install(marine=[lambda: http429(MINUTELY), "ok"])     # a passing minutely limit recovers
    _, info = rw.fetch_route_weather(many(2, lat0=50.0))
    assert p2.n("marine") == 2 and info["weather_sources"]["marine"]["status"] == "ok"


@pytest.mark.parametrize("err,expect", [
    (lambda: http429("Too many concurrent requests"), "Too many concurrent requests"),
    (lambda: http429(), "no reason given"),
    (lambda: http429(raw=b"<html>rate limited</html>"), "no reason given"),
    (lambda: http429(raw=b'{"error": true}'), "no reason given"),
    (lambda: HTTPError("u", 429, "Too Many Requests", {}, None), "no reason given"),
], ids=["unknown-reason", "empty-body", "html-body", "json-without-reason", "no-body-object"])
def test_unknown_or_malformed_429_is_retried_and_not_called_daily(env, err, expect):
    install, _ = env
    p = install(wind=[err])
    _, info = rw.fetch_route_weather(many(2))
    w = info["weather_sources"]["wind"]
    assert p.n("wind") == rw.MAX_ATTEMPTS
    assert expect in w["error"] and "HTTP 429" in w["error"]
    assert "daily" not in w["error"].lower() and "rate_limit" not in w
    assert rw._active_cooldown("wind") is None


def test_partial_results_before_daily_limit_are_kept(env):
    install, _ = env
    feats = many(rw.BATCH_SIZE * 2 + 5)          # three marine batches
    p = install(marine=["ok", lambda: http429(DAILY)])
    records, info = rw.fetch_route_weather(feats)
    m = info["weather_sources"]["marine"]
    assert p.n("marine") == 2                    # third batch skipped: cooldown
    assert m["status"] == "partial" and m["segments_with_data"] == rw.BATCH_SIZE
    assert all(r["wave_height"] == 1.0 for r in records[:rw.BATCH_SIZE])
    assert all(r["wave_height"] is None for r in records[rw.BATCH_SIZE:])
    assert info["weather_sources"]["wind"]["segments_with_data"] == len(feats)
    assert info["weather_status"] == "partial"


def test_wind_limit_keeps_marine_and_cooldown_is_per_source(env):
    install, _ = env
    p = install(wind=[lambda: http429(DAILY)])
    records, info = rw.fetch_route_weather(many(3))
    assert info["weather_sources"]["marine"]["status"] == "ok"
    assert all(r["wave_height"] == 1.0 and r["wind_speed_10m"] is None for r in records)
    assert rw._active_cooldown("wind") and rw._active_cooldown("marine") is None
    rw.fetch_route_weather(many(3, lat0=40.0))
    assert p.n("marine") == 2 and p.n("wind") == 1


# ------------------------------------------------------------------ dedup + cache

def test_identical_midpoints_requested_once_order_preserved(env):
    install, _ = env
    p = install()
    feats = segs((10.0, 60.0), (11.0, 61.0), (10.0, 60.0), (12.0, 62.0), (11.0, 61.0))
    records, info = rw.fetch_route_weather(feats)
    for source in ("marine", "wind"):
        assert p.locations(source) == 3
        assert p.requests[source][0] == [("10.0", "60.0"), ("11.0", "61.0"), ("12.0", "62.0")]
    assert [r["segment_id"] for r in records] == [0, 1, 2, 3, 4]
    assert [(r["midpoint_lat"], r["midpoint_lon"]) for r in records] == [(f["midpoint_lat"], f["midpoint_lon"]) for f in feats]
    assert records[0]["marine_time"] == records[2]["marine_time"] == "2026-12-24T10:00"
    assert info["weather_sources"]["marine"]["segments_with_data"] == 5   # coverage counts segments


def test_nearly_equal_coordinates_are_not_merged(env):
    install, _ = env
    p = install()
    rw.fetch_route_weather(segs((10.0, 60.0), (10.000001, 60.0), (10.0, 60.0000001)))
    assert p.locations("marine") == 3 and p.locations("wind") == 3


def test_second_lookup_within_ttl_uses_cache_per_source(env):
    install, clock = env
    p = install()
    feats = many(5)
    rw.fetch_route_weather(feats)
    assert p.n("marine") == p.n("wind") == 1
    clock.mono += rw.CACHE_TTL_S - 1
    p2 = install(time_label="2026-12-24T10:15")
    records, info = rw.fetch_route_weather(feats)
    assert p2.n("marine") == p2.n("wind") == 0
    assert info["weather_status"] == "complete"
    assert all(r["marine_time"] == "2026-12-24T10:00" for r in records)   # original observation time
    # Cached separately per source: a marine-only entry does not serve wind.
    rw.reset_state()
    p3 = install()
    rw._cache_put("marine", ("10.0", "60.0"), {"current": {"time": "t", "wave_height": 2.0}})
    records, _ = rw.fetch_route_weather(segs((10.0, 60.0)))
    assert p3.n("marine") == 0 and p3.n("wind") == 1
    assert records[0]["wave_height"] == 2.0 and records[0]["wind_speed_10m"] == 5.0


def test_lookup_after_ttl_fetches_fresh_observations(env):
    install, clock = env
    install()
    feats = many(3)
    rw.fetch_route_weather(feats)
    clock.mono += rw.CACHE_TTL_S
    p = install(time_label="2026-12-24T10:15")
    records, info = rw.fetch_route_weather(feats)
    assert p.locations("marine") == 3 and p.locations("wind") == 3
    assert all(r["marine_time"] == "2026-12-24T10:15" for r in records)
    assert info["weather_sources"]["marine"]["segments_with_data"] == 3


def test_failures_are_not_cached_but_partial_successes_are(env):
    install, _ = env
    feats = many(rw.BATCH_SIZE + 4)
    install(wind=["ok", lambda: http429(MINUTELY)])
    rw.fetch_route_weather(feats)
    p = install()
    records, info = rw.fetch_route_weather(feats)
    assert p.locations("marine") == 0                    # all marine data was cached
    assert p.locations("wind") == 4                      # only the failed batch is asked again
    assert info["weather_status"] == "complete"
    assert all(r["wind_speed_10m"] == 5.0 for r in records)


def test_non_observation_answers_are_not_cached(env):
    install, _ = env
    rw._cache_put("marine", ("1.0", "2.0"), {"error": True})
    rw._cache_put("marine", ("1.0", "3.0"), None)
    assert rw._cache_get("marine", ("1.0", "2.0")) is None and not rw._cache


def test_cache_is_bounded(env, monkeypatch):
    install, _ = env
    monkeypatch.setattr(rw, "CACHE_MAX_ENTRIES", 10)
    install()
    rw.fetch_route_weather(many(8))                      # 16 observations (2 sources)
    assert len(rw._cache) == 10
    newest = many(8)[-1]
    assert rw._cache_get("wind", rw._coord_key(newest)) is not None


def test_cache_key_is_the_exact_request_coordinate_and_source():
    seg = {"midpoint_lat": "10.25", "midpoint_lon": 60}
    assert rw._coord_key(seg) == ("10.25", "60.0")       # identical to what edb sends
    assert set(rw.SOURCES) == {"marine", "wind"}         # one fixed parameter set per source URL


def test_segmentation_unchanged():
    feats = extract_route_features(segment_route([(13.0506, 55.2687), (12.0979, 54.1490)], max_segment_km=50.0))
    assert len(feats) == 3
    import inspect
    from app.ml.eta import dynamic_eta_pipeline as p
    assert "max_segment_km=50.0" in inspect.getsource(p._segments)


def test_requests_stay_sequential_and_batch_size_unchanged(env):
    install, _ = env
    p = install()
    rw.fetch_route_weather(many(45))
    assert rw.BATCH_SIZE == 20 and rw.TOTAL_BUDGET_S == 45.0
    assert [len(r) for r in p.requests["marine"]] == [20, 20, 5]
