# VoyageIQ fuel module: handover

Status as of 2026-12-15. Method version `fuel-eng-v1.0.0`.

> **What this module is:** a physics-based **engineering estimate** of voyage fuel, following
> the published ICCT / IMO bottom-up method. **It is not a trained ML model.** No measured fuel
> data exists for these vessels, so nothing was trained on fuel and **the estimate has not been
> validated against real fuel consumption.** All accuracy figures below compare the API's
> shortcut with the same engineering method applied to real AIS speed profiles.

Detailed background: `fuel_data_analysis.md` (why no ML model is possible),
`fuel_model_evaluation.md` (method, results, thresholds, routing findings),
`fuel_route_distance_check_tables.md` / `.json` (router vs AIS distance, all failed routes).

---

## 1. Architecture and place in `/route/eta`

```
POST /route/eta  (app/api/routes.py)
  └─ routing_service.calculate_route(...)            routing: NOT part of this module
  └─ predict_dynamic_route_eta(...)                  app/ml/eta/dynamic_eta_pipeline.py
        1. segment route (50 km) + Open-Meteo weather (fault-tolerant, route_weather.py)
        2. predict_eta(...)                          app/ml/eta/eta_model.py  (ML ETA or baseline)
        3. estimate_fuel_for_voyage(route km, ETA result, vessel data, fuel inputs, route coordinates)
              └─ estimate_fuel(...)                  app/ml/fuel/fuel_estimator.py
                    └─ physics constants/functions   app/ml/fuel/fuel_method.py
                    └─ calibration config            app/ml/models/fuel_v1/fuel_estimator_config.json
        4. response = route + ETA fields + weather fields + fuel_* fields
```

Design rules:

* Fuel runs **after** the ETA and only reads it; it never changes the route or the ETA.
* `estimate_fuel_for_voyage` **never raises**. Any problem returns
  `fuel_prediction_available: false` with a reason, and route and ETA are still returned.
* Weather is fetched for `environmental_summary` but is **not used in fuel**
  (`weather_used_in_fuel: false`); a weather outage does not affect fuel.
* All new request fields are optional; old requests work unchanged.

## 2. Method and formulas

Source: Olmer et al. (2017), ICCT, *Greenhouse gas emissions from global shipping, 2013–2015:
Detailed methodology* (Third IMO GHG Study 2014). Page references are in `fuel_method.py`.

```
average speed V (kn)   = route distance (km) / 1.852 / ETA (h)
load factor LF         = min( (V / Vmax)^3 × HFF × W × DAF , 0.98 );  LF = 0 below 1 kn
SFOC (g/kWh)           = SFOC_base × (0.455 LF² − 0.710 LF + 1.280)
main engine (kg)       = P_ME (kW) × LF × SFOC × ETA (h) / 1000 × k_profile
auxiliary (kg)         = P_AE,cruise (kW) × SFC_AE (g/kWh) × ETA (h) / 1000   (only if capacity is known)
total (t)              = (main + auxiliary) / 1000
```

| Symbol | Central value (range) | Source |
|---|---|---|
| P_ME | request `power_kw` (required) | user / vessel database |
| Vmax | request `vessel_max_speed_knots` (required) | user / vessel database |
| SFOC_base | 185 / 195 slow-speed, 205 / 215 medium-speed (distillate / residual); unknown → 200 (185–215) | ICCT p.41 |
| HFF (hull fouling) | 1.07 (1.02–1.11) | ICCT p.17 |
| W (weather) | 1.125 (1.10–1.15) | ICCT p.18 |
| DAF (draught) | ICCT class value, e.g. ro-ro 0.911, general cargo 0.845 | ICCT Table 13 |
| k_profile | per-type median, 1.06–1.13 (range: inter-quartile) | this project (section 3) |
| P_AE | cruise demand by ship class and dwt / gross tonnage / TEU | ICCT Appendix C |
| SFC_AE | 217 (distillate) / 227 (residual) g/kWh | ICCT Appendix G / Table 14 |

Vessel type → ICCT class: container → container; oil_tanker → oil tanker; general_cargo →
general cargo; ro_ro → ro-ro; passenger → passenger ferry **and** ro-pax ferry (spread goes into
the range); bulk_cargo → bulk carrier.

Uncertainty: `assumption_range_tonnes` combines all low and all high assumptions (SFOC, HFF, W,
DAF, k quartiles). `range_including_eta_error_tonnes` also moves the duration by the ETA source's
median error (ML ≈ 12.7–12.8%, calibrated baseline 15.6%) and always contains the assumption
range. **Neither is a statistical confidence interval.**

## 3. Calibration and its limits

* **The only fitted value is k_profile**, the speed-profile factor. Fuel grows with the cube of
  speed, so a voyage with slow and fast legs burns more than one at a constant average speed.
  For each 2017–18 Baltic AIS voyage the method was run on the real speed profile and on the
  average speed; k is the median ratio per type (`calibrate_fuel_estimator.py`, from
  `fuel_reference_voyages_v1.csv`, 18,530 voyages, 1,289 vessels):

  | Type | container | general cargo | passenger | ro-ro | oil tanker | all (bulk uses this) |
  |---|---|---|---|---|---|---|
  | k median (p25–p75) | 1.104 (1.056–1.207) | 1.063 (1.032–1.141) | 1.127 (1.083–1.195) | 1.085 (1.049–1.142) | 1.104 (1.048–1.253) | 1.098 (1.050–1.183) |

* No fuel measurement is involved: k corrects a simplification of the method, it does not fit
  the method to real fuel.
* Limits: Baltic Sea only, Nov 2017 – Oct 2018 (no Feb–Apr); vessels 224–75,600 kW and
  7.5–45 kn; no bulk carriers; computed with the AIS *sailed* distance, while the API uses the
  router distance (section 9). On 2019 voyages k over-corrects slightly (+3.9% median bias).
* Unverified assumptions: the SFOC curve coefficient 0.455 (the ICCT document prints 0.405;
  effect −0.2 to −3.6%); the dataset's "listed max speed" is used where ICCT uses design speed;
  database power and max speed are of unknown quality (374 vessels exceeded their listed max speed
  in AIS).
* Nothing has been recalibrated since `fuel-eng-v1.0.0`; the config also stores the ETA error
  figures and the Baltic bounding box used for the region warning.

## 4. Inputs and when fuel is unavailable

**Required:** `power_kw`, `vessel_max_speed_knots`, a supported `vessel_type`, and a usable ETA.
**Optional:** `dwt` (auxiliary engines of cargo, tankers, bulk), `gross_tonnage` (passenger,
ro-ro), `teu_capacity` (container), `engine_type` (`slow_speed` | `medium_speed`), `fuel_type`
(`distillate` | `residual`), `speed_knots` (planned speed; also drives the ETA). Nothing is ever
filled in with invented defaults.

| `fuel_unavailable_reason` | When |
|---|---|
| `missing_vessel_characteristics` | power or max speed missing or invalid (≤ 0, max speed < 5 kn) |
| `implausible_vessel_characteristics` | power outside 50–120,000 kW or max speed outside 5–50 kn |
| `unsupported_vessel_type` | vessel type has no ICCT class mapping |
| `invalid_engine_type` / `invalid_fuel_type` | value not in the allowed list (the API schema rejects these first) |
| `invalid_route_or_eta` | route distance or ETA not positive |
| `eta_from_default_speed` | the ETA came from a fixed default speed (container / oil tanker / bulk outside the ML ETA's range, e.g. outside the Baltic): those ETAs were ~40% too short, so fuel would be ~2–3× too high. Supplying `speed_knots` gives an estimate |
| `average_speed_too_low` | average speed below 3 kn (section 5) |
| `speed_inconsistent_with_vessel` | average speed more than 1.3 × listed max speed |
| `fuel_config_unavailable` | calibration file missing or unreadable |
| `invalid_estimate` | the calculation produced a non-finite or negative value |
| `fuel_estimation_error` | any unexpected exception (logged); route and ETA still returned |

## 5. Minimum-speed safeguards

Average speed = route distance / ETA. At low average speed a voyage is mostly waiting or slow
manoeuvring, and one average speed no longer represents it. On Baltic AIS voyages
(straight-line basis, as the API sees it) the real-profile fuel divided by average-speed fuel was
a median 2.1–2.7 below 3 kn, 1.2–1.3 (p75 1.7–2.8) at 3–5 kn, and 1.09–1.14 at 5 kn and above
(the calibrated k is 1.06–1.13).

| Average speed | Behaviour | Constant |
|---|---|---|
| < 3 kn | no estimate, `average_speed_too_low`; the warning states the speed and asks for `speed_knots` | `MIN_AVG_SPEED_KN = 3.0` |
| 3 to < 5 kn | estimate returned + "fuel may be underestimated" warning + `fuel_outside_calibration_range: true` | `LOW_AVG_SPEED_KN = 5.0` |
| ≥ 5 kn | unchanged behaviour | — |

Effect on historical voyages: below 3 kn 223 of 18,605 training voyages (1.2%) and 2 of 330
validation voyages; 3–5 kn 856 (4.6%) and 23. The saved ML ETA never implied less than 4.87 kn
on 2019 voyages, so in practice the floor catches very low `speed_knots` and unrealistic ETAs.
A 6 kn floor was rejected because it would block many genuinely slow cargo and tanker voyages.
Full tables: `fuel_model_evaluation.md` section 7.

## 6. Straight-route warning (no correction)

When the route has exactly two coordinates (a single straight segment), the estimate is returned
unchanged with a warning that the router distance may be shorter than the distance actually
sailed. Measured on 511 Baltic voyages (`check_route_distance.py`): real tracks were a median 6%
longer than the straight line, and on straight-segment routes fuel was a median 16% below the
AIS-profile reference (about 55–60% below for containers and tankers).

**Why no distance correction is applied:** the router found routes for only 44% of the sampled
voyages, and those are biased towards passenger ships, so any factor would be fitted on an
unrepresentative sample; multi-segment routes show the *opposite* bias (+14%), so one factor
would not fit both; and the correct fix belongs in routing, not in a fuel multiplier. A correction
should only be considered after the routing failures are understood, and it is a decision for
the project owner.

## 7. API output fields

| Field | Meaning |
|---|---|
| `fuel_prediction_available` | `true` if an estimate is returned |
| `fuel_prediction_source` | always `"engineering_estimate"` when available |
| `fuel_model_version` | method version, `fuel-eng-v1.0.0` |
| `fuel_consumption_tonnes` / `_kg` | central estimate, 3 significant figures |
| `fuel_consumption_per_nm` / `_per_hour` | kg per nautical mile / kg per hour |
| `fuel_main_engine_tonnes` / `fuel_auxiliary_tonnes` | split; auxiliary is `null` if capacity is unknown |
| `fuel_scope` | `main_and_auxiliary_engines` or `main_engine_only` |
| `fuel_duration_hours_used` / `fuel_average_speed_knots_used` | ETA hours and average speed actually used |
| `fuel_estimation_method` | text naming the ICCT method and "Not a trained ML model" |
| `fuel_uncertainty` | `assumption_range_tonnes`, `range_including_eta_error_tonnes`, `eta_relative_error_used`, `interpretation` |
| `fuel_assumptions` | load factor, SFOC, factors and k used for this request |
| `fuel_warnings` | human-readable caveats (below) |
| `fuel_unavailable_reason` | machine-readable reason when unavailable (section 4) |
| `fuel_outside_calibration_range` | `true` for vessel values outside calibration ranges, route endpoints outside the Baltic box, or average speed 3–5 kn |
| `weather_used_in_fuel` | always `false` |

Warnings an estimate can carry: average speed 3–5 kn (may be underestimated); route is a single
straight segment (may be underestimated); route endpoints outside the Baltic (calibration is
Baltic-only), plus, when the ETA uses the per-type median Baltic AIS speed, a recommendation to
provide `speed_knots`; route
shorter than 50 km (~30% underestimate); average speed above listed max (load capped at 98%);
vessel values outside the calibration ranges; no AIS calibration for the type (bulk, all-type k);
type maps to several ICCT classes; engine / fuel type not given (SFOC range used); auxiliary
engines not included (capacity missing); a faster voyage in the ETA-error range would exceed max
speed; ETA based on a user speed (its error is not in the range).

The current frontend deliberately strips all `fuel_*` fields
(`frontend/src/services/api.ts`), so fuel is visible only through the API.

## 8. Tests and verification

**Verified (automated, repeatable):**

* Full suite: **114 passed, 0 failed** (`.venv\Scripts\python.exe -m pytest -q`), of which fuel
  56: `tests/test_fuel_estimator.py` (48 incl. parametrized cases) and
  `tests/test_route_eta_fuel.py` (8 API tests with the real router); weather fault tolerance
  `tests/test_route_weather.py` (12).
* Covered: formulas and units, SFOC curve, load-factor cap, engine-off rule, auxiliary bins,
  rounding, reference dataset consistency, config labelling, every vessel type, every fallback
  reason, range containment, Baltic region detection, speed tiers (< 3, 3–5, ≥ 5 kn, including a
  check against the hand formula), straight-route warning (present, number unchanged, absent when
  unavailable), old request format, fuel failure not breaking route/ETA, weather outage,
  `/route` and `/route/debug` unchanged.
* A hand calculation (ro-ro, 134.32 km, 7 h, 20,000 kW, 20 kn) matched the code (6.955 t vs 6.95 t).
* Before/after comparison of 28 `/route`, `/route/debug` and ETA responses on four routes: identical
  apart from the debug timing field. With Open-Meteo failing every request, `/route/eta` returned
  HTTP 200 with correct fuel handling.
* Checksums confirmed that routing, API, schema, ETA model, pipeline, fuel config, frontend and
  datasets were unchanged by the safeguard work.

**Engineering-reference evaluation (not real fuel):** 2017–18 vessel-grouped CV MdAPE 4.7%
(bias −0.1%); 2019 held-out 4.4% (+3.9%); 2019 end-to-end with the ML ETA 11.6% (tankers 29%);
routes under 50 km −31%; with router instead of AIS distance −6.6% median bias, MdAPE 16.6%.

**Pending, not done:** any comparison with measured fuel consumption; an external plausibility
check against EU MRV reported data (needs a manual download because of the site's reCAPTCHA).

## 9. Known limitations

1. **No measured fuel labels.** The data has no fuel, engine-load or bunker columns, and vessels
   are identified only by MMSI, so external reports (EU MRV, keyed by IMO, annual totals) cannot be
   linked. A supervised fuel model cannot be trained honestly; none was.
2. **No real-world validation.** All accuracy figures are against the engineering reference.
   Treat estimates as engineering values with uncertainty of tens of percent.
3. **749 routing failures.** Of 1,330 sampled real Baltic voyages, the router could not route 749
   (56.3%): 698 ports could not be connected to the water network without crossing land, 41
   points were inland, 10 had no navigable path (tankers between the Baltic and the Swedish west
   coast / Skagerrak). Most frequent failing berths: Kiel fjord, Trelleborg, Gothenburg, Naantali,
   Rostock, St Petersburg, Riga. These stop `/route/eta` entirely (ETA and fuel) and belong to the
   routing owner. Success by type: passenger 82.8%, ro-ro 49.3%, container 27.0%, general cargo
   28.4%, tanker 28.0%.
4. **Router vs AIS distance mismatch.** 62% of found routes are one straight segment; router km /
   sailed km median 0.976 (p90 1.287). Fuel bias with router distance: −6.6% median overall,
   −34.3% container, −31.4% tanker; +14.0% on multi-segment routes. Warned, not corrected.
5. **Baltic-only calibration** (2017–18, no Feb–Apr); outside the Baltic a warning is added, and
   fixed-default-speed ETAs are refused.
6. **Short routes** (< 50 km) are underestimated by ~30%; **3–5 kn** voyages are likely
   underestimated; below 3 kn no estimate is given.
7. **Scope:** auxiliary engines only at cruise load and only with capacity data; boilers,
   manoeuvring and port time are excluded; weather is a fixed factor; no CO2 output.
8. **Input quality:** power and max speed come from a database of unknown quality; the SFOC
   coefficient and max-speed-vs-design-speed assumptions are unverified (section 3).
9. **Not visible in the UI** (frontend strips fuel fields) and **not under version control**.

Path to a real ML model: voyage-level fuel data (operator noon reports or flow meters) or IMO
numbers to link reported data; then train and validate against measured fuel.

## 10. Files

**Fuel module (owned here):**

| File | Role |
|---|---|
| `app/ml/fuel/fuel_method.py` | ICCT constants and physics functions |
| `app/ml/fuel/fuel_estimator.py` | API-facing estimator, safeguards, warnings |
| `app/ml/models/fuel_v1/fuel_estimator_config.json` | calibration config (k, ETA errors, ranges, Baltic box) |
| `app/ml/fuel/fuel_data_audit.py` | data audit → `fuel_data_audit.json` |
| `app/ml/fuel/build_fuel_reference_dataset.py` | engineering reference → `app/ml/data/fuel_reference_voyages_v1.csv` |
| `app/ml/fuel/calibrate_fuel_estimator.py` | writes the config |
| `app/ml/fuel/evaluate_fuel_estimator.py` | evaluation → `fuel_model_evaluation.json` / `_tables.md` |
| `app/ml/fuel/check_route_distance.py` | read-only router check → `fuel_route_distance_check.json` / `_tables.md` |
| `app/ml/reports/fuel_data_analysis.md`, `fuel_model_evaluation.md`, this file | documentation |
| `tests/test_fuel_estimator.py`, `tests/test_route_eta_fuel.py` | tests |

**Shared integration points (minimal, keep backward compatible):** `app/ml/eta/dynamic_eta_pipeline.py`
(calls the estimator), `app/api/routes.py` (`/route/eta` handler passes fuel inputs),
`app/api/schemas.py` (optional fuel request and response fields).

**Must remain untouched by fuel work:**

* Routing: `app/routing/`, `app/geo/`, `app/services/` (global graph construction, water
  snapping, regional refinement, A*, route straightening, land checks), and the `/route` and
  `/route/debug` endpoints.
* ETA: `app/ml/eta/eta_model.py`, `eta_features.py`, `eta_modeling.py`, the training and
  evaluation scripts, and the artifacts in `app/ml/models/eta_v1/`. Do not retrain the ETA model
  for fuel work.
* Data: the raw AIS files, the AIS voyage extraction outputs and the ETA datasets in
  `app/ml/data/` (do not regenerate or overwrite).
* Frontend: `frontend/`.

**Regenerating outputs** (from the project root, in this order; only needed if the method changes):

```
.venv\Scripts\python.exe app\ml\fuel\build_fuel_reference_dataset.py
.venv\Scripts\python.exe app\ml\fuel\calibrate_fuel_estimator.py
.venv\Scripts\python.exe app\ml\fuel\evaluate_fuel_estimator.py
.venv\Scripts\python.exe app\ml\fuel\check_route_distance.py
.venv\Scripts\python.exe -m pytest -q
```
