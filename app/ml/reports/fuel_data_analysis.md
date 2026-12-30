# Fuel consumption: data audit and feasibility (VoyageIQ)

Numbers come from `app/ml/fuel/fuel_data_audit.py` → `app/ml/reports/fuel_data_audit.json`
(read-only; no dataset was modified).

## 1. Conclusion first

* **No actual fuel-consumption measurements exist** in the project or in the AIS source data:
  no fuel mass, rate, per-distance consumption, SFOC, engine load, fuel type, bunker or
  emission column in any of the 23 dataset files (19 unique).
* They **cannot be obtained reliably from outside sources for these vessels**: the only
  identifier is MMSI (no IMO number, ship name, gross tonnage or build year), so the public EU MRV
  data (annual, aggregated per ship; ships > 5,000 GT; from 2018) cannot be linked. Even if
  linked, MRV is annual totals, not voyage-level.
* Therefore **a supervised ML fuel model cannot be trained or validated honestly. None was
  trained.** Engine power is not fuel consumption, and AIS speed is not a fuel measurement.
* What the data *does* support is the published **bottom-up engineering method** (ICCT 2017,
  following the Third IMO GHG Study 2014), which needs exactly the two vessel fields present:
  installed power and maximum speed. VoyageIQ v1 fuel is therefore an
  **engineering estimate**, clearly labelled as such (`fuel_prediction_source = "engineering_estimate"`).

## 2. Datasets inspected

| File | Size | Fuel-related columns |
|---|---|---|
| raw `training_set.csv` (AIS points, 2017-11 to 2018-10) | 1.77 GB, 14,185,046 rows, 1,833 vessels | none |
| raw `validation_set_summer.csv` / `validation_set_winter.csv` | 14.2 / 7.4 MB | none |
| raw `ports.csv`, `ports_calculated_from_ais.csv`, `dirways_all_2018_2019.csv` (icebreaker routes) | small | none |
| `ais_training_voyages.csv` (+ `_fast`, backup), `ais_voyages_flagged.csv` | 1.8–6.3 MB | none |
| `eta_training_dataset_v1.csv`, `eta_validation_dataset_v1.csv` | 7.4 MB / 0.1 MB | none |
| environmental / route feature CSVs, `voyage_training_data.csv` (empty template) | small | none |

`app/ml/fuel/` was an empty folder before this work.

## 3. Vessel characteristics available (per vessel, from raw AIS)

| Field | Meaning / unit | Missing | Invalid |
|---|---|---|---|
| `power` | installed (main-engine) power, kW (median 3,500; 0.17% rows missing) | 6 vessels | 3 zero |
| `vessel_max_speed` | listed **maximum** speed, kn (not service speed) | 41 | 1 below 5 kn |
| `dwt` | deadweight, t | 7 | 8 zero |
| `draft` | static listed draught, m (not the voyage draught) | 9 | 16 zero |
| `breadth`, `iceclass` | m; Finnish-Swedish class | 0; 213 | – |
| `speed` | speed over ground, **m/s** (× 1.943844 → kn) | 0.08% of rows | – |

* **1,789 of 1,833 vessels** have both valid power and maximum speed; **18,534 of the 18,605**
  included ETA voyages can be estimated.
* Missing entirely: gross tonnage, TEU capacity, engine type / stroke / rpm, fuel type, SFOC,
  build year, IMO number, hull form. These limit auxiliary-engine and SFOC choices (see §5).
* It is not stated whether `power` is main-engine only or total installed power; the method
  assumes main-engine MCR (documented assumption).

| Type | Vessels | Median power kW (p10–p90) | Median max speed kn | Median dwt |
|---|---|---|---|---|
| CONT | 139 | 8,400 (6,095–61,336) | 18.5 | 13,031 |
| GC | 858 | 2,000 (1,103–5,430) | 12.5 | 4,516 |
| PAS | 153 | 7,943 (386–41,580) | 18.0 | 2,047 |
| RORO | 81 | 13,386 (4,174–22,320) | 20.0 | 10,407 |
| T | 602 | 6,099 (1,980–13,456) | 14.5 | 16,512 |

**Listed maximum speed is not always the real maximum:** for 374 vessels the 95th-percentile AIS
speed exceeds it (median ratio p95-speed / listed max = 0.94, p90 = 1.04). The method caps
engine load at 98% MCR in that case, as the ICCT method does.

## 4. External sources checked

* **ICCT (Olmer et al. 2017), Detailed methodology** — read from the PDF (equations checked on
  rendered pages): load factor = (SOG/Vmax)³ × hull-fouling × weather × draught factors, capped
  at 0.98; SFOC base 185/195 (slow-speed, distillate/residual) and 205/215 g/kWh (medium-speed);
  load-dependent SFOC curve; hull fouling +7% (2–11%); weather +10% coastal / +15% open sea;
  draught factors by ship class; auxiliary power by class and capacity (Appendix C); CO₂
  intensities 3.206 / 3.114 t CO₂ per t fuel (Table 14). The SFOC values are consistent with
  Appendix E CO₂ factors ÷ Table 14 (checked in tests).
* **Discrepancy found:** the ICCT PDF prints the SFOC-curve coefficient as 0.405; the commonly
  cited IMO value is 0.455. 0.455 is used (only it makes the curve minimum ≈ 1.00 at optimum
  load). Effect on the estimate: −0.2% to −3.6%. The primary IMO PDF exceeded the fetch limit and
  could not be checked.
* **EU MRV (Regulation (EU) 2015/757)**: ships > 5,000 GT, monitoring from 1 January 2018, public
  data limited to annual averages/aggregates. Per-ship field list and identifier could not be
  verified (the EMSA site is a JavaScript application). Not usable here without IMO numbers.
* Open-Meteo weather: current conditions only at request time (see ETA reports); there is no
  validated added-resistance model for wind/waves without hull data, so weather is not used
  numerically in fuel v1 (the ICCT fixed weather factor is used instead).

## 5. Limitations that affect any fuel estimate here

1. **No ground truth**: accuracy against real fuel burn cannot be measured. The evaluation can
   only check the API's simplifications against the same method applied to AIS speed profiles.
2. Engine type and fuel type unknown → SFOC uncertainty ±7.5% (185–215 g/kWh) unless supplied.
3. Auxiliary engines need GT (passenger, ro-ro) or TEU (container), which are not in the data;
   without them the estimate is main-engine only (labelled `fuel_scope`).
4. Listed maximum speed is a weak proxy for the propulsion reference speed (see §3).
5. Ambiguous vessel classes: AIS "T" covers oil and chemical tankers, "PAS" covers
   passenger-only and ro-pax ferries — reflected in the range.
6. Baltic Sea 2017–2018 only; no February–April data (no ice-season speed profiles).
7. The fuel estimate inherits ETA error, amplified: fuel ∝ (distance/time)³ × time, so a 13%
   shorter ETA gives ~25% more main-engine fuel.

## 6. What would enable a genuine ML fuel model

* Voyage-level fuel labels: noon reports, flow-meter logs or bunker delivery notes from an
  operator, or EU MRV per-voyage records (reported to the Commission, not published).
* At minimum, IMO numbers for the AIS vessels to link annual EU MRV fuel totals (a weak,
  annual-level label), plus GT, engine type/rpm and fuel type from a ship registry.
