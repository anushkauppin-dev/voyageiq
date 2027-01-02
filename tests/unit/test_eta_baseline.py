"""Input validation and results of the baseline ETA formula."""
import math

import pytest

from app.ml.eta.eta_baseline import VESSEL_DEFAULT_SPEEDS, calculate_eta

NAN, INF = math.nan, math.inf


@pytest.mark.parametrize("speed", [NAN, INF, -INF])
def test_non_finite_speed_is_rejected(speed):
    with pytest.raises(ValueError, match="Speed must be a finite number"):
        calculate_eta(100.0, "container", speed)


@pytest.mark.parametrize("distance", [NAN, INF, -INF])
@pytest.mark.parametrize("speed", [None, 15.0])
def test_non_finite_distance_is_rejected(distance, speed):
    with pytest.raises(ValueError, match="Distance must be a finite number"):
        calculate_eta(distance, "container", speed)


@pytest.mark.parametrize("speed", [0, 0.0, -0.0, -1e-9, -15.0])
def test_zero_and_negative_speed_are_rejected(speed):
    with pytest.raises(ValueError, match="Speed must be greater than zero"):
        calculate_eta(100.0, "container", speed)


@pytest.mark.parametrize("distance", [0, 0.0, -0.0, -1e-9, -100.0])
def test_zero_and_negative_distance_are_rejected(distance):
    with pytest.raises(ValueError, match="Distance must be greater than zero"):
        calculate_eta(distance, "container", 15.0)


@pytest.mark.parametrize("distance, speed", [(100.0, 5e-324), (1e308, 1e-5)])
def test_finite_inputs_that_overflow_are_rejected(distance, speed):
    with pytest.raises(ValueError, match="ETA is too large"):
        calculate_eta(distance, "container", speed)


def test_given_speed_is_used():
    # 1852 km is 1000 nautical miles: 100 hours at 10 knots.
    assert calculate_eta(1852.0, "container", 10.0) == {
        "distance_km": 1852.0, "vessel_type": "container", "speed_knots": 10.0,
        "speed_source": "user_provided", "eta_hours": 100.0, "eta_days": 4.17,
    }


@pytest.mark.parametrize("vessel, speed", VESSEL_DEFAULT_SPEEDS.items())
def test_default_speed_is_used_when_none_is_given(vessel, speed):
    r = calculate_eta(speed * 1.852 * 48, vessel)
    assert (r["speed_knots"], r["speed_source"]) == (speed, "estimated")
    assert (r["eta_hours"], r["eta_days"]) == (48.0, 2.0)


def test_integers_are_accepted():
    assert calculate_eta(1852, "container", 10) == calculate_eta(1852.0, "container", 10.0)


@pytest.mark.parametrize("distance, speed, hours", [
    (1e-9, 15.0, 0.0),           # rounds to zero, but is a valid voyage
    (1.852, 0.01, 100.0),        # very slow
    (40_075.0, 10.0, 2163.88),   # once around the equator
])
def test_small_and_large_valid_inputs(distance, speed, hours):
    assert calculate_eta(distance, "container", speed)["eta_hours"] == hours


def test_vessel_type_is_normalised_and_checked():
    assert calculate_eta(100.0, "  Container ")["vessel_type"] == "container"
    with pytest.raises(ValueError, match="Unsupported vessel type"):
        calculate_eta(100.0, "submarine")
