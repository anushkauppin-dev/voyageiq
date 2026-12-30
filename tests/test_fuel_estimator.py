"""Tests for the engineering fuel estimator (method, units, dataset, fallbacks)."""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.ml.fuel import fuel_method as fm
from app.ml.fuel.build_fuel_reference_dataset import to_hours
from app.ml.fuel.fuel_estimator import CONFIG_PATH, estimate_fuel, estimate_fuel_for_voyage, load_config, sig

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "app" / "ml" / "data" / "fuel_reference_voyages_v1.csv"
RORO = {"power_kw": 20000, "vessel_max_speed_knots": 20.0, "dwt": 6000}


# ---------------------------------------------------------------- method + units

def test_sfoc_curve_minimum_is_base_value():
    lf = np.linspace(0.05, 1, 1000)
    rel = fm.sfoc_relative(lf)
    assert abs(rel.min() - 1.003) < 0.001 and 0.75 < lf[rel.argmin()] < 0.81


def test_sfoc_base_matches_icct_co2_factors():
    # Appendix E CO2 g/kWh divided by Table 14 CO2 intensity reproduces SFOC_base.
    assert round(593 / 3.206) == fm.SFOC_BASE[("slow_speed", "distillate")]
    assert round(607 / 3.114) == fm.SFOC_BASE[("slow_speed", "residual")]
    assert round(658 / 3.206) == fm.SFOC_BASE[("medium_speed", "distillate")]
    assert round(670 / 3.114) == fm.SFOC_BASE[("medium_speed", "residual")]


def test_load_factor_cube_cap_and_engine_off():
    assert fm.load_factor(10, 20, 1, 1, 1) == pytest.approx(0.125)
    assert fm.load_factor(25, 20, 1.07, 1.125, 0.9) == pytest.approx(fm.LF_CAP)
    assert fm.load_factor(0.5, 20, 1, 1, 1) == 0.0


def test_fuel_units_kw_h_g_per_kwh_to_kg():
    # 10,000 kW at LF 0.5 for 2 h at 200 g/kWh (curve value at 0.5) -> kg
    lf = 0.5
    v = 20 * lf ** (1 / 3)
    kg = fm.me_fuel_average_speed_kg(2.0, v, 10000, 20, 200, 1, 1, 1)
    expected_g = 10000 * lf * 2.0 * 200 * float(fm.sfoc_relative(lf))      # kW * h * g/kWh = g
    assert kg == pytest.approx(expected_g / 1000)


def test_profile_integration_constant_speed_equals_average_method():
    t = np.linspace(0, 10, 101)
    prof = fm.me_fuel_profile_kg(t, np.full_like(t, 12.0), 8000, 16, 200, 1.07, 1.125, 0.85)
    avg = fm.me_fuel_average_speed_kg(10, 12.0, 8000, 16, 200, 1.07, 1.125, 0.85)
    assert prof == pytest.approx(avg)


def test_to_hours_is_resolution_independent():
    h = to_hours(pd.Series(["1970-01-01 01:00:00", "1970-01-02 00:00:00"]))
    assert np.allclose(h, [1.0, 24.0])


def test_ae_power_bins():
    assert fm.ae_cruise_kw("general_cargo", {"dwt": 4000}) == 60
    assert fm.ae_cruise_kw("oil_tanker", {"dwt": 15000}) == 625
    assert fm.ae_cruise_kw("container", {"teu": None}) is None
    assert fm.ae_cruise_kw("ro_ro", {"gt": 30000}) == 950


def test_significant_figures():
    assert sig(9123.4) == 9120.0 and sig(0.012345) == 0.0123 and sig(None) is None


# ---------------------------------------------------------------- dataset + config

def test_reference_dataset_is_consistent():
    ref = pd.read_csv(REFERENCE)
    tr = ref[ref.dataset == "training_2017_2018"]
    assert len(tr) <= 18605 and tr.usable.mean() > 0.99
    u = ref[ref.usable]
    assert np.allclose(u.profile_ratio, u.fuel_profile_kg / u.fuel_avgspeed_kg)
    assert 1.0 < u.profile_ratio.median() < 1.2          # cube law: profile >= average-speed estimate
    assert (tr.groupby("mmsi").cv_fold.nunique() == 1).all()


def test_config_loads_and_is_labelled_engineering():
    cfg = load_config(str(CONFIG_PATH))
    assert "not a trained ML model" in cfg["kind"]
    for t in ["container", "oil_tanker", "general_cargo", "passenger", "ro_ro", "_all"]:
        assert 1.0 < cfg["profile_factor"][t]["median"] < 1.3


# ---------------------------------------------------------------- estimator

@pytest.mark.parametrize("vtype", ["container", "oil_tanker", "general_cargo", "passenger", "ro_ro", "bulk_cargo"])
def test_estimate_all_types(vtype):
    r = estimate_fuel(300.0, 18.0, vtype, {"power_kw": 6000, "vessel_max_speed_knots": 15, "dwt": 8000})
    assert r["fuel_prediction_available"] is True
    assert r["fuel_prediction_source"] == "engineering_estimate"
    assert r["weather_used_in_fuel"] is False
    lo, hi = r["fuel_uncertainty"]["assumption_range_tonnes"]
    assert lo <= r["fuel_consumption_tonnes"] <= hi
    nm = 300.0 / 1.852
    assert r["fuel_consumption_per_nm"] == pytest.approx(r["fuel_consumption_kg"] / nm, rel=0.01)
    assert r["fuel_consumption_per_hour"] == pytest.approx(r["fuel_consumption_kg"] / 18.0, rel=0.01)
    assert r["fuel_consumption_kg"] == pytest.approx(r["fuel_consumption_tonnes"] * 1000, rel=0.01)


def test_auxiliary_included_only_with_capacity():
    with_gt = estimate_fuel(134.32, 5.64, "ro_ro", RORO, gross_tonnage=25000)
    without = estimate_fuel(134.32, 5.64, "ro_ro", RORO)
    assert with_gt["fuel_scope"] == "main_and_auxiliary_engines" and with_gt["fuel_auxiliary_tonnes"] > 0
    assert without["fuel_scope"] == "main_engine_only" and without["fuel_auxiliary_tonnes"] is None
    assert any("gross_tonnage" in w for w in without["fuel_warnings"])
    # general cargo uses dwt, which is a vessel characteristic
    gc = estimate_fuel(300, 20, "general_cargo", {"power_kw": 3000, "vessel_max_speed_knots": 13, "dwt": 4500})
    assert gc["fuel_scope"] == "main_and_auxiliary_engines"


def test_engine_and_fuel_type_narrow_the_range():
    wide = estimate_fuel(300, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    narrow = estimate_fuel(300, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18},
                           engine_type="slow_speed", fuel_type="distillate")
    wl, wh = wide["fuel_uncertainty"]["assumption_range_tonnes"]
    nl, nh = narrow["fuel_uncertainty"]["assumption_range_tonnes"]
    assert nh - nl < wh - wl
    assert narrow["fuel_consumption_tonnes"] < wide["fuel_consumption_tonnes"]   # 185 < 200 g/kWh


def test_faster_eta_means_more_fuel():
    slow = estimate_fuel(300, 24, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    fast = estimate_fuel(300, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    assert fast["fuel_consumption_tonnes"] > slow["fuel_consumption_tonnes"]


@pytest.mark.parametrize("chars", [{}, {"power_kw": 8000}, {"vessel_max_speed_knots": 18},
                                   {"power_kw": 0, "vessel_max_speed_knots": 18},
                                   {"power_kw": 8000, "vessel_max_speed_knots": 1.0}])
def test_missing_or_invalid_characteristics_no_estimate(chars):
    r = estimate_fuel(300, 18, "container", chars)
    assert r["fuel_prediction_available"] is False
    assert r["fuel_unavailable_reason"] == "missing_vessel_characteristics"
    assert r["fuel_consumption_tonnes"] is None


def test_implausible_and_out_of_range_inputs():
    r = estimate_fuel(300, 18, "container", {"power_kw": 500_000, "vessel_max_speed_knots": 18})
    assert r["fuel_unavailable_reason"] == "implausible_vessel_characteristics"
    r = estimate_fuel(300, 18, "container", {"power_kw": 100_000, "vessel_max_speed_knots": 18})
    assert r["fuel_prediction_available"] and r["fuel_outside_calibration_range"] is True
    r = estimate_fuel(3000, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18})  # 90 kn
    assert r["fuel_unavailable_reason"] == "speed_inconsistent_with_vessel"
    r = estimate_fuel(300, 0, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    assert r["fuel_unavailable_reason"] == "invalid_route_or_eta"
    r = estimate_fuel(300, 18, "submarine", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    assert r["fuel_unavailable_reason"] == "unsupported_vessel_type"
    r = estimate_fuel(300, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18}, engine_type="steam")
    assert r["fuel_unavailable_reason"] == "invalid_engine_type"


def test_short_route_warning():
    r = estimate_fuel(30, 3, "passenger", {"power_kw": 8000, "vessel_max_speed_knots": 18})
    assert any("shorter than" in w for w in r["fuel_warnings"])


def test_missing_config_returns_unavailable(tmp_path):
    r = estimate_fuel(300, 18, "container", {"power_kw": 8000, "vessel_max_speed_knots": 18},
                      config_path=str(tmp_path / "none.json"))
    assert r["fuel_unavailable_reason"] == "fuel_config_unavailable"


def test_voyage_wrapper_uses_eta_source_and_never_raises():
    chars = {"power_kw": 8000, "vessel_max_speed_knots": 18}
    ml = estimate_fuel_for_voyage(300, {"eta_hours": 18, "prediction_source": "ml", "model_variant": "basic"},
                                  "container", chars)
    cfg = load_config(str(CONFIG_PATH))
    assert ml["fuel_uncertainty"]["eta_relative_error_used"] == round(cfg["eta_relative_error"]["ml_basic"], 3)
    user = estimate_fuel_for_voyage(300, {"eta_hours": 18, "prediction_source": "baseline",
                                          "speed_source": "user_provided"}, "container", chars)
    assert user["fuel_uncertainty"]["range_including_eta_error_tonnes"] is None
    assert any("speed you supplied" in w for w in user["fuel_warnings"])
    broken = estimate_fuel_for_voyage(300, None, "container", chars)       # bad input -> no exception
    assert broken["fuel_prediction_available"] is False
    assert broken["fuel_unavailable_reason"] == "fuel_estimation_error"


def test_default_speed_eta_refused():
    r = estimate_fuel_for_voyage(2160, {"eta_hours": 64.8, "prediction_source": "baseline",
                                        "speed_source": "estimated"}, "container",
                                 {"power_kw": 25000, "vessel_max_speed_knots": 22})
    assert r["fuel_prediction_available"] is False
    assert r["fuel_unavailable_reason"] == "eta_from_default_speed"
    assert any("speed_knots" in w for w in r["fuel_warnings"])


def test_outside_region_flagged():
    r = estimate_fuel_for_voyage(2160, {"eta_hours": 133.7, "prediction_source": "baseline",
                                        "speed_source": "calibrated_from_ais", "outside_training_region": True},
                                 "general_cargo", {"power_kw": 5000, "vessel_max_speed_knots": 14, "dwt": 8000})
    assert r["fuel_prediction_available"] is True and r["fuel_outside_calibration_range"] is True
    assert any("outside the Baltic" in w for w in r["fuel_warnings"])
    assert any("median Baltic speed" in w for w in r["fuel_warnings"])


@pytest.mark.parametrize("hours", [64.8, 100.0, 300.0])
def test_eta_range_contains_assumption_range(hours):
    r = estimate_fuel(2160, hours, "container", {"power_kw": 25000, "vessel_max_speed_knots": 22},
                      eta_relative_error=0.4)
    al, ah = r["fuel_uncertainty"]["assumption_range_tonnes"]
    el, eh = r["fuel_uncertainty"]["range_including_eta_error_tonnes"]
    assert el <= al and eh >= ah


def test_outside_region_detected_from_route_even_with_user_speed():
    eta = {"eta_hours": 72.9, "prediction_source": "baseline", "speed_source": "user_provided"}
    chars = {"power_kw": 25000, "vessel_max_speed_knots": 22}
    mumbai_dubai = [(72.85, 18.95), (55.20, 25.20)]
    r = estimate_fuel_for_voyage(2160, eta, "container", chars, route_coordinates=mumbai_dubai)
    assert r["fuel_outside_calibration_range"] is True
    baltic = [(13.0506, 55.2687), (12.0979, 54.1490)]
    r = estimate_fuel_for_voyage(134, {**eta, "eta_hours": 7}, "container", chars, route_coordinates=baltic)
    assert r["fuel_outside_calibration_range"] is False


# ---------------------------------------------------------------- minimum speed + straight route

GC = {"power_kw": 3000, "vessel_max_speed_knots": 13, "dwt": 4500}
LOW_SPEED_TEXT = "fuel may be underestimated"


def _at_speed(knots, hours=50.0):
    """Route km that gives the requested average speed over `hours`."""
    return knots * fm.KM_PER_NM * hours


@pytest.mark.parametrize("knots", [0.27, 1.0, 2.0, 2.99])
def test_below_3_knots_no_estimate(knots):
    r = estimate_fuel(_at_speed(knots), 50.0, "general_cargo", GC)
    assert r["fuel_prediction_available"] is False
    assert r["fuel_unavailable_reason"] == "average_speed_too_low"
    assert r["fuel_consumption_tonnes"] is None and r["fuel_uncertainty"] is None
    assert any("speed_knots" in w and f"{knots:.2f} kn" in w for w in r["fuel_warnings"])


@pytest.mark.parametrize("knots", [3.0, 4.0, 4.99])
def test_3_to_5_knots_estimate_with_warning(knots):
    r = estimate_fuel(_at_speed(knots), 50.0, "general_cargo", GC)
    assert r["fuel_prediction_available"] is True and r["fuel_consumption_tonnes"] > 0
    assert r["fuel_prediction_source"] == "engineering_estimate"
    assert r["fuel_outside_calibration_range"] is True
    assert sum(LOW_SPEED_TEXT in w for w in r["fuel_warnings"]) == 1


@pytest.mark.parametrize("knots", [5.0, 8.0, 12.0])
def test_5_knots_and_above_unchanged(knots):
    r = estimate_fuel(_at_speed(knots), 50.0, "general_cargo", GC)
    assert r["fuel_prediction_available"] is True
    assert r["fuel_outside_calibration_range"] is False
    assert not any(LOW_SPEED_TEXT in w for w in r["fuel_warnings"])
    # Same number as the method computed directly (behaviour preserved).
    k = load_config()["profile_factor"]["general_cargo"]["median"]
    me = k * fm.me_fuel_average_speed_kg(50.0, knots, 3000, 13, 200.0, fm.HFF["central"], fm.WEATHER["central"],
                                         fm.DAF["general_cargo"])
    ae = 60 * (fm.AE_SFC["distillate"] + fm.AE_SFC["residual"]) / 2 * 50.0 / 1000
    assert r["fuel_consumption_kg"] == sig(me + ae)


def test_low_speed_guard_in_voyage_wrapper_keeps_eta_untouched():
    eta = {"eta_hours": 200.0, "prediction_source": "baseline", "speed_source": "user_provided"}
    before = dict(eta)
    r = estimate_fuel_for_voyage(_at_speed(2.0, 200.0), eta, "general_cargo", GC)
    assert r["fuel_unavailable_reason"] == "average_speed_too_low"
    assert eta == before


STRAIGHT_TEXT = "single straight segment"
ETA_USER = {"eta_hours": 10.0, "prediction_source": "baseline", "speed_source": "user_provided"}
BALTIC_2PT = [(13.0506, 55.2687), (12.0979, 54.1490)]
BALTIC_3PT = [(13.0506, 55.2687), (12.6, 54.7), (12.0979, 54.1490)]


def test_straight_route_warning():
    r = estimate_fuel_for_voyage(_at_speed(10, 10.0), ETA_USER, "general_cargo", GC, route_coordinates=BALTIC_2PT)
    assert r["fuel_prediction_available"] is True
    assert sum(STRAIGHT_TEXT in w for w in r["fuel_warnings"]) == 1
    assert any("No correction is applied" in w for w in r["fuel_warnings"])


def test_straight_route_warning_does_not_change_the_number():
    with_2pt = estimate_fuel_for_voyage(_at_speed(10, 10.0), ETA_USER, "general_cargo", GC, route_coordinates=BALTIC_2PT)
    with_3pt = estimate_fuel_for_voyage(_at_speed(10, 10.0), ETA_USER, "general_cargo", GC, route_coordinates=BALTIC_3PT)
    without = estimate_fuel_for_voyage(_at_speed(10, 10.0), ETA_USER, "general_cargo", GC)
    assert not any(STRAIGHT_TEXT in w for w in with_3pt["fuel_warnings"] + without["fuel_warnings"])
    for key in ("fuel_consumption_kg", "fuel_uncertainty", "fuel_average_speed_knots_used"):
        assert with_2pt[key] == with_3pt[key] == without[key]


def test_no_straight_route_warning_when_fuel_unavailable():
    r = estimate_fuel_for_voyage(_at_speed(2, 10.0), ETA_USER, "general_cargo", GC, route_coordinates=BALTIC_2PT)
    assert r["fuel_prediction_available"] is False
    assert not any(STRAIGHT_TEXT in w for w in r["fuel_warnings"])
