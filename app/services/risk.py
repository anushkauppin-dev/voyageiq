"""Weather risk of a route, from the observed wind and waves of its segments.

This is a rule, not a prediction or a probability. Each segment gets the worse of its wind and wave
levels, and the route gets the level of its WORST segment: an average would hide a short dangerous one.

Level      Wave height (Douglas sea scale)   Wind (Beaufort scale)
low        below 2.5 m                       below 10.8 m/s  (up to Bft 5)
moderate   2.5 m  rough                      10.8 m/s  Bft 6, strong breeze
high       4 m    very rough                 17.2 m/s  Bft 8, gale
severe     6 m    high                       24.5 m/s  Bft 10, storm

Conditions beyond a ship's own operating limit are at least "high". Missing observations are never
"low": such segments are "unknown" and the assessment is marked incomplete.
"""
from __future__ import annotations

from typing import Any, Optional, Sequence

from app.ml.features.observations import valid_observation

LEVELS = ("low", "moderate", "high", "severe")
UNKNOWN = "unknown"
WAVE_LIMITS_M = (2.5, 4.0, 6.0)
WIND_LIMITS_MS = (10.8, 17.2, 24.5)
MAX_LISTED_SEGMENTS = 10


def rank(level: str) -> int:
    """Position of a level; unknown sorts below low."""
    return LEVELS.index(level) if level in LEVELS else -1


def _level(value: Optional[float], limits: Sequence[float], ship_limit: Optional[float]) -> int:
    if value is None:
        return -1
    level = sum(value >= limit for limit in limits)
    return max(level, 2) if ship_limit is not None and value > ship_limit else level


def assess_route_risk(
    records: Sequence[dict[str, Any]],
    max_wave_height_m: Optional[float] = None,
    max_wind_speed_ms: Optional[float] = None,
) -> dict[str, Any]:
    """Assess environmental records (one per segment, with distance_km)."""
    km = dict.fromkeys((*LEVELS, UNKNOWN), 0.0)
    worst, complete = -1, bool(records)
    elevated = []
    for index, record in enumerate(records):
        wave = valid_observation("wave_height", record.get("wave_height"))
        wind = valid_observation("wind_speed_10m", record.get("wind_speed_10m"))
        wave_level = _level(wave, WAVE_LIMITS_M, max_wave_height_m)
        wind_level = _level(wind, WIND_LIMITS_MS, max_wind_speed_ms)
        level = max(wave_level, wind_level)
        if wave is None or wind is None:
            complete = False
            if level == 0:          # calm in one respect says nothing about the other
                level = -1
        worst = max(worst, level)
        km[LEVELS[level] if level >= 0 else UNKNOWN] += float(record.get("distance_km") or 0.0)
        if level >= 1:
            elevated.append((-level, index, {
                "segment_id": record.get("segment_id", index + 1),
                "level": LEVELS[level],
                "causes": [name for name, value in (("waves", wave_level), ("wind", wind_level)) if value == level],
                "midpoint": [record.get("midpoint_lon"), record.get("midpoint_lat")],
                "wave_height_m": wave,
                "wind_speed_ms": wind,
            }))
    elevated.sort(key=lambda item: item[:2])
    return {
        "level": LEVELS[worst] if worst >= 0 else UNKNOWN,
        "complete": complete,
        "distance_km_by_level": {level: round(value, 1) for level, value in km.items()},
        "elevated_segment_count": len(elevated),
        "worst_segments": [segment for *_, segment in elevated[:MAX_LISTED_SEGMENTS]],
    }
