"""Weather risk rules: the worst segment decides, and missing data is never "low"."""
import pytest

from app.services.alternative_routes import compare_route_results
from app.services.risk import assess_route_risk


def seg(wave=1.0, wind=5.0, km=50.0):
    return {"wave_height": wave, "wind_speed_10m": wind, "distance_km": km, "midpoint_lon": 1, "midpoint_lat": 2}


@pytest.mark.parametrize("wave,wind,level", [
    (0, 0, "low"), (2.49, 10.7, "low"), (2.5, 5, "moderate"), (1, 10.8, "moderate"), (4, 5, "high"),
    (1, 17.2, "high"), (6, 5, "severe"), (1, 24.5, "severe"), (2.5, 24.5, "severe"),
])
def test_levels(wave, wind, level):
    assert assess_route_risk([seg(wave, wind)])["level"] == level


def test_one_dangerous_segment_in_a_long_calm_route_decides():
    r = assess_route_risk([seg()] * 99 + [seg(wave=7)])
    assert r["level"] == "severe" and r["complete"]
    assert r["distance_km_by_level"] == {"low": 4950, "moderate": 0, "high": 0, "severe": 50, "unknown": 0}
    assert r["elevated_segment_count"] == 1
    worst = r["worst_segments"][0]
    assert (worst["segment_id"], worst["level"], worst["causes"]) == (100, "severe", ["waves"])


@pytest.mark.parametrize("bad", [None, float("nan"), -1, "x", 999])
def test_missing_or_invalid_values_are_unknown_not_low(bad):
    for record in (seg(wave=bad), seg(wind=bad), seg(bad, bad)):
        r = assess_route_risk([record])
        assert r["level"] == "unknown" and not r["complete"] and r["distance_km_by_level"]["low"] == 0
    r = assess_route_risk([seg(), seg(wave=bad)])
    assert r["level"] == "low" and not r["complete"]
    r = assess_route_risk([seg(wave=bad, wind=30)])            # what is known still counts
    assert r["level"] == "severe" and not r["complete"]


def test_empty_route_is_unknown():
    r = assess_route_risk([])
    assert r["level"] == "unknown" and not r["complete"]


def test_ship_limits_raise_but_never_lower_the_level():
    assert assess_route_risk([seg(wave=1.5)], max_wave_height_m=1.2)["level"] == "high"
    assert assess_route_risk([seg(wind=9)], max_wind_speed_ms=8)["level"] == "high"
    assert assess_route_risk([seg(wave=7)], max_wave_height_m=10)["level"] == "severe"


def test_worst_segments_are_sorted_and_limited():
    r = assess_route_risk([seg(wave=3)] * 12 + [seg(wave=5)])
    assert [s["level"] for s in r["worst_segments"]] == ["high"] + ["moderate"] * 9
    assert r["elevated_segment_count"] == 13


def test_route_comparison_names_the_lowest_risk():
    def lowest(*routes):
        return compare_route_results([{"route_risk": r and assess_route_risk(r)} for r in routes])["lowest_weather_risk_route"]
    calm, rough = [seg()] * 3, [seg(), seg(wave=4), seg()]
    assert lowest(rough, calm) == 1
    assert lowest([seg(wave=4, km=90)], rough) == 1              # same level, shorter dangerous stretch
    assert lowest(calm, calm) is None
    assert lowest(calm) is None
    assert lowest(calm, None) is None
    assert lowest(rough, [seg(wave=None)] * 3) is None           # incomplete data is not "safer"
