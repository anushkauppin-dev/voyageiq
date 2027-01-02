"""
Fault-tolerant Open-Meteo weather fetching for /route/eta, /route/options and /route/analysis.

The ETA model (version 1) does not use weather, so a weather failure must
never stop the ETA. This module wraps the existing
`environmental_dataset_builder.fetch_multiple_locations` with:

* a short per-request timeout and limited retries for transient errors
  (connection reset such as WinError 10054, timeouts, HTTP 5xx, and HTTP 429
  per-minute or unexplained rate limits);
* the provider's Retry-After header, when it asks for a longer pause than our own backoff
  (no further attempt if that pause does not fit in the time budget);
* no retry for client errors (other HTTP 4xx) or malformed responses;
* independent handling of the two sources (marine and wind), so one failing
  does not discard the other;
* a "circuit breaker": once a source fails all attempts it is skipped for the
  rest of the route, and an overall time budget for the whole route;
* rate-limit handling: an HTTP 429 is classified from the "reason" in Open-Meteo's
  JSON body. A daily or hourly limit is not retried and starts a cooldown for that
  source (until the next 00:00 UTC, or the next full UTC hour) during which no
  request is sent to it;
* exact-coordinate reuse: each distinct midpoint (exactly as sent to Open-Meteo) is
  requested once per source per lookup, and successful observations are kept in
  memory for at most 15 minutes, so a repeated coordinate is not requested again.
  A cached observation keeps the provider's own observation time ("current.time"),
  so it can be up to 15 minutes older than a newly fetched one.

The cooldown and the cache are process-wide: shared by every request handled by ONE
backend process, held in memory only, not shared between processes and lost when the
backend restarts.

Segments without data get None values (and do not count as covered), which the route-relative feature code
and the environmental summary already treat as missing. Nothing is interpolated.
"""

from __future__ import annotations

import json
import logging
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError

from app.ml.data import environmental_dataset_builder as edb

logger = logging.getLogger(__name__)

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
WIND_URL = "https://api.open-meteo.com/v1/forecast"
SOURCES = {"marine": MARINE_URL, "wind": WIND_URL}
SOURCE_LABELS = {"marine": "Marine (waves, currents, sea temperature)", "wind": "Wind"}

# Measured values of each source. A segment is covered when at least one of them is present.
SOURCE_FIELDS = {
    "marine": ("wave_height", "wave_direction", "wave_period", "ocean_current_velocity",
               "ocean_current_direction", "sea_surface_temperature"),
    "wind": ("wind_speed_10m", "wind_direction_10m"),
}

BATCH_SIZE = 20
REQUEST_TIMEOUT_S = 10.0
MAX_ATTEMPTS = 3
BACKOFF_S = (0.5, 1.5)
TOTAL_BUDGET_S = 45.0

# Open-Meteo "current" values are 15-minutely, so an observation is reused for at most 15 minutes.
CACHE_TTL_S = 15 * 60
# About 1.5 kB per entry: bounded at a few tens of MB (both sources of several long voyages).
CACHE_MAX_ENTRIES = 20_000


def _utcnow() -> datetime:
    """Timezone-aware UTC clock for cooldowns (replaced in tests)."""
    return datetime.now(timezone.utc)


def _monotonic() -> float:
    """Clock for cache freshness (replaced in tests)."""
    return time.monotonic()


# ---- Process-wide state (one backend process, in memory, lost on restart) ----------------
_state_lock = threading.Lock()
# (source, lat, lon) -> (stored at, observation). lat/lon are the exact strings sent to
# Open-Meteo. The source fixes the URL and every other request parameter
# (edb.fetch_multiple_locations uses one fixed parameter set per URL), so equal keys
# mean identical requests.
_cache: dict[tuple[str, str, str], tuple[float, dict]] = {}
# source -> {"until": aware UTC datetime, "limit": "daily" | "hourly", "message": str}
_cooldowns: dict[str, dict] = {}
_totals = {"cache_hits": 0, "cache_misses": 0, "provider_requests": 0, "provider_failures": 0}


def metrics() -> dict:
    """Process-wide weather counters, cache size and active cooldowns (for GET /metrics)."""
    cooldowns = {name: cd["until"].isoformat() for name in SOURCES if (cd := _active_cooldown(name))}
    with _state_lock:
        return {**_totals, "cache_entries": len(_cache), "cooldowns_until": cooldowns}


def _count(**increments: int) -> None:
    with _state_lock:
        for name, n in increments.items():
            _totals[name] += n


def reset_state() -> None:
    """Forget cached observations and cooldowns (tests; equivalent to a restart)."""
    with _state_lock:
        _cache.clear()
        _cooldowns.clear()
        _totals.update(dict.fromkeys(_totals, 0))


def _coord_key(segment) -> tuple[str, str]:
    # Exactly the strings edb.fetch_multiple_locations puts in the request: no rounding.
    return str(float(segment["midpoint_lat"])), str(float(segment["midpoint_lon"]))


def _cache_get(source: str, key: tuple[str, str]):
    with _state_lock:
        entry = _cache.get((source, *key))
        if entry is None:
            return None
        if _monotonic() - entry[0] >= CACHE_TTL_S:
            del _cache[(source, *key)]  # expired: never served as current
            return None
        return entry[1]


def _cache_put(source: str, key: tuple[str, str], observation) -> None:
    # Only a real observation is cached, never an error or an empty answer.
    if not isinstance(observation, dict) or not isinstance(observation.get("current"), dict):
        return
    with _state_lock:
        now = _monotonic()
        _cache.pop((source, *key), None)
        _cache[(source, *key)] = (now, observation)
        # Entries are in insertion order, so expired ones are all at the front.
        while _cache:
            oldest = next(iter(_cache))
            if len(_cache) <= CACHE_MAX_ENTRIES and now - _cache[oldest][0] < CACHE_TTL_S:
                break
            del _cache[oldest]


def _active_cooldown(source: str):
    with _state_lock:
        cd = _cooldowns.get(source)
        if cd and _utcnow() >= cd["until"]:
            del _cooldowns[source]
            cd = None
        return dict(cd) if cd else None


# ---- HTTP 429 classification ------------------------------------------------------------

def _rate_limit_reason(exc: HTTPError):
    """The provider's "reason" text from an HTTP 429 JSON body, or None (missing, unreadable
    or not JSON). Only that field is kept, shortened."""
    try:
        body = exc.read()
    except Exception:  # noqa: BLE001 - no body is a normal case
        return None
    if not body:
        return None
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except (ValueError, AttributeError):
        return None
    reason = data.get("reason") if isinstance(data, dict) else None
    if not isinstance(reason, str) or not reason.strip():
        return None
    return " ".join(reason.split())[:200]


def _limit_kind(reason):
    """'daily', 'hourly', 'minutely' or None (unknown), only from the provider's own words."""
    r = (reason or "").lower()
    if "daily" in r:
        return "daily"
    if "hourly" in r:
        return "hourly"
    if "minutely" in r or "per minute" in r:
        return "minutely"
    return None


def _cooldown_until(kind: str, now: datetime) -> datetime:
    if kind == "daily":
        return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)


def _start_cooldown(source: str, kind: str, reason: str) -> str:
    until = _cooldown_until(kind, _utcnow())
    message = (f"Open-Meteo {kind} request limit reached (free tier): \"{reason}\"; "
               f"try again after {until:%Y-%m-%d %H:%M} UTC")
    with _state_lock:
        _cooldowns[source] = {"until": until, "limit": kind, "message": message}
    logger.warning("Open-Meteo %s limit for %s: no %s requests until %s", kind, source, source, until.isoformat())
    return message


def _describe(exc: BaseException) -> str:
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, URLError):
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return "timeout"
        if isinstance(reason, ConnectionResetError):
            return "connection reset by remote host"
        return f"connection error: {reason}"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout"
    if isinstance(exc, ConnectionError):
        return f"connection error: {exc}"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid JSON response"
    return f"{type(exc).__name__}: {exc}"


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, HTTPError):
        return exc.code == 429 or exc.code >= 500
    return isinstance(exc, (URLError, TimeoutError, socket.timeout, ConnectionError))


def _retry_after_s(exc: BaseException) -> float:
    """Seconds the provider asks to wait (Retry-After header), or 0."""
    headers = exc.headers if isinstance(exc, HTTPError) else None
    try:
        seconds = float(headers.get("Retry-After"))
    except (AttributeError, TypeError, ValueError):  # no headers, no such header, or an HTTP date
        return 0.0
    return seconds if 0 < seconds < float("inf") else 0.0


def _fetch_with_retry(source, url, batch, deadline, sleep):
    """Return (results or None, error description or None, attempts used)."""
    last = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None, last or "weather time budget exhausted", attempt - 1
        try:
            return edb.fetch_multiple_locations(url, batch, timeout=min(REQUEST_TIMEOUT_S, remaining)), None, attempt
        except Exception as exc:  # noqa: BLE001 - every failure is reported, none is raised
            if isinstance(exc, HTTPError) and exc.code == 429:
                reason = _rate_limit_reason(exc)
                kind = _limit_kind(reason)
                if kind in ("daily", "hourly"):
                    # Retrying cannot help before the limit resets: stop and start a cooldown.
                    return None, _start_cooldown(source, kind, reason), attempt
                last = (f"HTTP 429 rate limited by Open-Meteo: \"{reason}\"" if reason
                        else "HTTP 429 rate limited by Open-Meteo (no reason given)")
            else:
                last = _describe(exc)
            logger.warning("Open-Meteo request failed (attempt %d/%d, %s): %s",
                           attempt, MAX_ATTEMPTS, url, last)
            if not _is_transient(exc) or attempt == MAX_ATTEMPTS:
                return None, last, attempt
            pause = max(BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)], _retry_after_s(exc))
            if time.monotonic() + pause >= deadline:
                return None, last, attempt
            sleep(pause)
    return None, last, MAX_ATTEMPTS


def fetch_route_weather(route_features, sleep=None, budget_s=TOTAL_BUDGET_S):
    """
    Fetch marine and wind conditions for every route segment without raising.

    Returns (records, status). `records` has one entry per segment, in segment order
    (fields are None where data is unavailable). `status` = {
        "weather_status": "complete" | "partial" | "unavailable",
        "weather_available": bool (any data retrieved),
        "weather_sources": {source: {"status", "segments_with_data", "error"
                            [, "rate_limit", "retry_after_utc" while a cooldown is active]}},
        "weather_warnings": [str],
    }
    Requests stay sequential (marine then wind, batch by batch) with the same batch size,
    but only distinct, uncached coordinates are sent.
    """
    sleep = sleep or time.sleep
    total = len(route_features)
    deadline = time.monotonic() + budget_s
    keys = [_coord_key(seg) for seg in route_features]
    positions: dict[tuple[str, str], list[int]] = {}
    for i, k in enumerate(keys):
        positions.setdefault(k, []).append(i)

    results = {name: [None] * total for name in SOURCES}
    errors = {name: None for name in SOURCES}
    stats = {name: {"hits": 0, "sent": 0, "requests": 0} for name in SOURCES}
    batches = {}
    for name in SOURCES:
        missing = []
        for k, idxs in positions.items():
            obs = _cache_get(name, k)
            if obs is None:
                missing.append((k, idxs))
                continue
            stats[name]["hits"] += 1
            for i in idxs:
                results[name][i] = obs
        _count(cache_hits=stats[name]["hits"], cache_misses=len(missing))
        batches[name] = [missing[s:s + BATCH_SIZE] for s in range(0, len(missing), BATCH_SIZE)]

    broken = set()
    for b in range(max((len(v) for v in batches.values()), default=0)):
        for name, url in SOURCES.items():
            if name in broken or b >= len(batches[name]):
                continue
            cooldown = _active_cooldown(name)
            if cooldown:
                errors[name] = f"{cooldown['message']} (no request sent during the cooldown)"
                broken.add(name)
                continue
            batch = batches[name][b]
            segments = [route_features[idxs[0]] for _, idxs in batch]
            data, err, attempts = _fetch_with_retry(name, url, segments, deadline, sleep=sleep)
            stats[name]["requests"] += attempts
            _count(provider_requests=attempts, provider_failures=attempts - (data is not None))
            if data is None:
                errors[name] = err
                broken.add(name)          # skip this source for the remaining batches
                continue
            stats[name]["sent"] += len(batch)
            for (k, idxs), obs in zip(batch, data):
                _cache_put(name, k, obs)
                for i in idxs:
                    results[name][i] = obs

    records = [edb.make_environmental_record(seg, m, w)
               for seg, m, w in zip(route_features, results["marine"], results["wind"])]

    sources, warnings = {}, []
    for name in SOURCES:
        got = sum(any(record[field] is not None for field in SOURCE_FIELDS[name]) for record in records)
        state = "ok" if got == total else ("partial" if got else "unavailable")
        if state != "ok" and errors[name] is None:
            errors[name] = "no valid observation in the response"
        sources[name] = {"status": state, "segments_with_data": got, "error": errors[name]}
        if name == "marine" and got:
            sources[name]["current_velocity_unit"] = "m/s"  # marks summaries stored after the km/h fix
        cooldown = _active_cooldown(name)
        if cooldown and state != "ok":
            sources[name]["rate_limit"] = cooldown["limit"]
            sources[name]["retry_after_utc"] = cooldown["until"].isoformat().replace("+00:00", "Z")
        if state != "ok":
            warnings.append(f"{SOURCE_LABELS[name]} data {state} from Open-Meteo for {total - got} of {total} "
                            f"segments ({errors[name]}); the ETA is not affected.")

    logger.info(
        "Weather lookup: %d segments, %d distinct midpoints; %s",
        total, len(positions),
        "; ".join(f"{n}: {stats[n]['hits']} cached, {stats[n]['sent']} fetched in {stats[n]['requests']} "
                  f"request(s){', failed: ' + errors[n] if errors[n] else ''}" for n in SOURCES),
    )

    states = {s["status"] for s in sources.values()}
    overall = "complete" if states == {"ok"} else ("unavailable" if states == {"unavailable"} else "partial")
    return records, {
        "weather_status": overall,
        "weather_available": overall != "unavailable",
        "weather_sources": sources,
        "weather_warnings": warnings,
    }
