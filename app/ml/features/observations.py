"""Validation of environmental observations, shared by the live API and the offline datasets.

Anything that is not a finite, physically possible number is treated as missing (None). It is
never replaced by zero: "no data" must not look like "calm sea".
"""

from __future__ import annotations

import math
from typing import Any, Optional

# Possible values, deliberately wide (units as stored by VoyageIQ).
PHYSICAL_RANGES = {
    "wave_height": (0.0, 40.0),                  # m
    "wave_direction": (0.0, 360.0),              # degrees
    "wave_period": (0.0, 60.0),                  # s
    "ocean_current_velocity": (0.0, 15.0),       # m/s
    "ocean_current_direction": (0.0, 360.0),     # degrees
    "sea_surface_temperature": (-5.0, 50.0),     # deg C
    "wind_speed_10m": (0.0, 150.0),              # m/s
    "wind_direction_10m": (0.0, 360.0),          # degrees
}


def safe_float(value: Any) -> Optional[float]:
    """value as a finite float, or None when it is missing, not numeric, NaN or infinite."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def valid_observation(name: str, value: Any) -> Optional[float]:
    """An observed value, or None when it is missing or physically impossible."""
    number = safe_float(value)
    if number is None:
        return None
    low, high = PHYSICAL_RANGES[name]
    return number if low <= number <= high else None
