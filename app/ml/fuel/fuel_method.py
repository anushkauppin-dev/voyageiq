"""
Engineering (physics-based) fuel-consumption method for VoyageIQ, version 1.

THIS IS NOT A TRAINED ML MODEL. No measured fuel-consumption data exists in the
project (see app/ml/reports/fuel_data_analysis.md). The method is the bottom-up
AIS method used in the ICCT global shipping inventory, which follows the Third
IMO GHG Study 2014:

  Olmer N., Comer B., Roy B., Mao X., Rutherford D. (2017). Greenhouse gas
  emissions from global shipping, 2013-2015: Detailed methodology. ICCT.
  https://theicct.org/wp-content/uploads/2022/01/Global-shipping-GHG-emissions-2013-2015_Methodology_17102017_vF.pdf

Page numbers below are the printed page numbers of that document.

Main engine (ME), per unit of time:
  LF   = (V / Vmax)^3 * HFF * W * DAF, capped at 0.98          [p.15-16]
  SFOC = SFOC_base * (0.455 LF^2 - 0.710 LF + 1.280)  g/kWh    [p.40, see note]
  fuel rate (kg/h) = P_ME (kW) * LF * SFOC (g/kWh) / 1000
Auxiliary engines (AE), only when the ship class capacity bin is known:
  fuel rate (kg/h) = P_AE (kW, cruise demand, Appendix C) * SFC_AE (g/kWh) / 1000

Units: kW (power) x h (time) = kWh (energy); kWh x g/kWh = g; /1000 = kg;
/1,000,000 = tonnes. Speeds in knots; distances in nautical miles (1 nm = 1.852 km).

Note on the SFOC load curve: the ICCT document prints the quadratic
coefficient as 0.405 (p.40) while citing Smith et al. (2015); the formula is
commonly cited from that study as 0.455 LF^2 - 0.710 LF + 1.280. With 0.455 the
curve's minimum is 1.003 (at LF = 0.78), i.e. SFOC_base is the optimum-load
value; with 0.405 the minimum would be 0.969 (3% below the stated base). 0.455
is used; the primary source could not be checked. The effect on the estimate is
-0.2% to -3.6% (evaluation section C) and is documented as an uncertainty.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

KM_PER_NM = 1.852
LF_CAP = 0.98                     # p.16: ships do not typically operate above 98% MCR
ME_OFF_BELOW_KNOTS = 1.0          # p.6 Table 5/6: < 1 kn = berth/anchor, main engine off

# Baseline SFOC (g fuel / kWh) - p.41 (Appendix F). Cross-check: Appendix E CO2
# factors (SSD 593 / 607, MSD 658 / 670 g CO2/kWh) / Table 14 CO2 intensities
# (distillate 3.206, residual 3.114) reproduce these values (185, 195, 205, 215).
SFOC_BASE = {
    ("slow_speed", "distillate"): 185.0,
    ("slow_speed", "residual"): 195.0,
    ("medium_speed", "distillate"): 205.0,
    ("medium_speed", "residual"): 215.0,
}
SFOC_CURVE = (0.455, -0.710, 1.280)

# Auxiliary engine SFC (g/kWh) = Appendix G CO2 factor / Table 14 CO2 intensity.
AE_SFC = {"distillate": 696.0 / 3.206, "residual": 707.0 / 3.114}      # 217.1, 227.0
CO2_PER_FUEL = {"distillate": 3.206, "residual": 3.114}                 # t CO2 / t fuel, Table 14

# Hull fouling factor: "on average ... about 7%, ranges from 2%-11%" (p.17).
HFF = {"low": 1.02, "central": 1.07, "high": 1.11}
# Weather factor: +10% coastal (<= 5 nm from shore), +15% further out (p.18).
# Distance to shore is not computed here, so the range spans both.
WEATHER = {"low": 1.10, "central": 1.125, "high": 1.15}

# Draught adjustment factor by ICCT ship class, 2015 column of Table 13 (p.20).
DAF = {
    "general_cargo": 0.8448, "oil_tanker": 0.8226, "chemical_tanker": 0.8483,
    "container": 0.8689, "ferry_pax_only": 0.9322, "ferry_ro_pax": 0.9459,
    "ro_ro": 0.9113, "bulk_carrier": 0.7982,
}

# Auxiliary engine power demand while cruising (kW), Appendix C (p.34):
# (capacity unit, [(upper bound of bin, kW), ...]); last bin has bound inf.
AE_CRUISE_KW = {
    "general_cargo": ("dwt", [(5000, 60), (10000, 170), (math.inf, 490)]),
    "oil_tanker": ("dwt", [(5000, 250), (10000, 375), (20000, 625), (60000, 750), (80000, 750),
                           (120000, 1000), (200000, 1250), (math.inf, 1500)]),
    "chemical_tanker": ("dwt", [(5000, 80), (10000, 230), (20000, 230), (math.inf, 550)]),
    "bulk_carrier": ("dwt", [(10000, 190), (35000, 190), (60000, 260), (100000, 420),
                             (200000, 420), (math.inf, 420)]),
    "container": ("teu", [(1000, 300), (2000, 820), (3000, 1230), (5000, 1390), (8000, 1420),
                          (12000, 1630), (14500, 1960), (math.inf, 2160)]),
    "ferry_pax_only": ("gt", [(2000, 186), (math.inf, 524)]),
    "ferry_ro_pax": ("gt", [(2000, 105), (math.inf, 710)]),
    "ro_ro": ("gt", [(5000, 600), (math.inf, 950)]),
}

# Vessel type -> candidate ICCT ship classes. Where the type is ambiguous
# (AIS "T" = oil or chemical tanker; "PAS" = passenger-only or ro-pax ferry)
# both classes are used and the spread becomes part of the uncertainty range.
API_TO_CLASSES = {
    "container": ["container"],
    "oil_tanker": ["oil_tanker"],
    "general_cargo": ["general_cargo"],
    "passenger": ["ferry_pax_only", "ferry_ro_pax"],
    "ro_ro": ["ro_ro"],
    "bulk_cargo": ["bulk_carrier"],
}
AIS_TO_CLASSES = {"CONT": ["container"], "T": ["oil_tanker", "chemical_tanker"],
                  "GC": ["general_cargo"], "PAS": ["ferry_pax_only", "ferry_ro_pax"], "RORO": ["ro_ro"]}


def sfoc_relative(lf):
    a, b, c = SFOC_CURVE
    lf = np.asarray(lf, float)
    return a * lf ** 2 + b * lf + c


def load_factor(speed_kn, vmax_kn, hff, weather, daf):
    """Main-engine load factor (fraction of installed power). 0 when ME is off."""
    v = np.asarray(speed_kn, float)
    lf = (v / vmax_kn) ** 3 * hff * weather * daf
    lf = np.minimum(lf, LF_CAP)
    return np.where(v < ME_OFF_BELOW_KNOTS, 0.0, lf)


def me_fuel_rate_kg_per_h(speed_kn, power_kw, vmax_kn, sfoc_base, hff, weather, daf):
    lf = load_factor(speed_kn, vmax_kn, hff, weather, daf)
    return power_kw * lf * sfoc_base * sfoc_relative(lf) / 1000.0


def me_fuel_profile_kg(times_h, speeds_kn, power_kw, vmax_kn, sfoc_base, hff, weather, daf):
    """Main-engine fuel (kg) over a speed time series (trapezoidal integration)."""
    t = np.asarray(times_h, float)
    if len(t) < 2:
        return math.nan
    r = me_fuel_rate_kg_per_h(np.nan_to_num(np.asarray(speeds_kn, float)), power_kw, vmax_kn,
                              sfoc_base, hff, weather, daf)
    return float(np.sum((r[1:] + r[:-1]) / 2.0 * np.diff(t)))


def me_fuel_average_speed_kg(hours, avg_speed_kn, power_kw, vmax_kn, sfoc_base, hff, weather, daf):
    """Main-engine fuel (kg) assuming one constant average speed for the voyage."""
    return float(me_fuel_rate_kg_per_h(avg_speed_kn, power_kw, vmax_kn, sfoc_base, hff, weather, daf)) * hours


def ae_cruise_kw(ship_class: str, capacity: dict) -> float | None:
    """Cruise AE demand (kW) for the class, or None if its capacity is unknown."""
    unit, bins = AE_CRUISE_KW[ship_class]
    value = capacity.get(unit)
    if value is None or not math.isfinite(value) or value <= 0:
        return None
    for upper, kw in bins:
        if value < upper:
            return float(kw)
    return float(bins[-1][1])


@dataclass(frozen=True)
class Scenario:
    sfoc_base: float
    hff: float
    weather: float
    daf: float
