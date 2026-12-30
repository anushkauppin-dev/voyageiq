# ETA training data analysis (dataset v1)

Produced by `app/ml/data/build_eta_training_dataset.py` → `app/ml/data/eta_training_dataset_v1.csv`
and `app/ml/data/prepare_eta_validation_dataset.py` → `app/ml/data/eta_validation_dataset_v1.csv`.
Original files (`ais_training_voyages.csv`, `ais_voyages_flagged.csv`, `ais_validation_voyages.csv`,
`validation_set_summer.csv`, backups) were read only and are unchanged (SHA-256 verified).

## 1. Voyages and quality rule C

| | Voyages | Vessels |
|---|---|---|
| Extracted voyages | 18,902 | 1,833 MMSIs in source, 1,3xx with voyages |
| Included (rule C) | **18,605** (verified: matches the expected count) | 1,307 |
| Excluded | 297 | |

Rule C excludes `sparse_ais_observations` (≤ 3 AIS points), `severe_overspeed`
(implied speed > 1.2 × listed max speed) and `klaipeda_harbour_movement` (ports 8728 ↔ 8176).
Every row stays in the dataset; `include_in_training` and `exclusion_reason` record the decision.

| Exclusion reason | Voyages |
|---|---|
| sparse_ais_observations;klaipeda_harbour_movement | 88 |
| klaipeda_harbour_movement | 85 |
| sparse_ais_observations | 70 |
| severe_overspeed | 53 |
| sparse_ais_observations;severe_overspeed | 1 |

Excluded by type: GC 119, CONT 106, T 39, PAS 32, RORO 1. The other flags
(overspeed < 1.2×, long track, unusual duration, low speed, speed/distance mismatch,
< 1 km) are kept in the training data, as decided.

## 2. Distance basis and target

* `straight_line_km`: WGS-84 geodesic (the routing engine's own `geodesic_distance_km`)
  between the first AIS position after departure and the arrival position.
  The same function is applied at prediction time to the first and last route coordinates.
* `effective_speed_knots = straight_line_km / 1.852 / actual_duration_hours` (model target).
* `sailed_distance_km` (the extractor's summed track distance, originally `distance_km`) is
  kept for analysis only. Median sailed/straight ratio 1.11 (p90 1.53, p99 2.70).
  The navigable route from the routing engine is **not** used as the ETA distance: in an earlier
  300-voyage sample the engine found routes for only 48% of Baltic voyages, so it cannot supply a
  consistent training distance.

| | min | p25 | median | p75 | max |
|---|---|---|---|---|---|
| straight-line km | 0.9 | 104 | 185 | 393 | 1,493 |
| duration h | 0.32 | 5.65 | 9.17 | 23.4 | 379 |
| effective speed kn | 0.18 | 7.64 | 10.08 | 13.04 | 25.07 |

## 3. By vessel type (included voyages)

| Type | Voyages | Vessels | Median km | Median h | Median eff. kn | p10–p90 eff. kn | Median track ratio |
|---|---|---|---|---|---|---|---|
| CONT | 1,263 | 113 | 237 | 13.8 | 10.54 | 6.10–13.50 | 1.21 |
| GC | 6,310 | 713 | 267 | 19.4 | 7.86 | 5.03–10.06 | 1.17 |
| PAS | 6,619 | 83 | 158 | 6.4 | 13.24 | 10.13–16.36 | 1.03 |
| RORO | 1,758 | 52 | 205 | 9.1 | 13.05 | 10.26–17.25 | 1.11 |
| T | 2,655 | 346 | 184 | 13.2 | 7.83 | 4.68–10.56 | 1.20 |

The existing API defaults (container 18 kn, oil tanker 13 kn) are much higher than the
effective speeds observed (10.5 and 7.8 kn); see the evaluation report.

## 4. Vessel characteristics

Joined by MMSI from `training_set.csv` (static per vessel; the maximum is taken for the
one vessel whose values change). Cleaning: zero/negative dwt, power, draught or breadth → missing;
listed max speed < 5 kn → missing. Raw values are kept in `raw_*` columns and every
invalidation is listed in `characteristic_invalid`.

| Invalid → missing (all voyages) | Voyages |
|---|---|
| draft_m = 0 | 124 |
| vessel_max_speed_knots < 5 (one CONT listed at 1 kn) | 20 |
| dwt = 0 | 7 |
| power_kw = 0 | 2 |

Missing among included voyages: ice class 700, max speed 70, draught 124, dwt 12, power 4.
Missing values are left missing (imputed inside the model pipeline, with indicator columns);
no invented defaults.

`vessel_max_speed` is the listed **maximum** speed, not service speed. 67 included voyages
have an effective speed above the listed maximum (straight-line effective speed should be
lower than sailing speed, so these listings are probably wrong or the voyage timing is noisy);
they are kept.

Correlation with effective speed: max speed 0.72, breadth 0.62, power 0.60, ice class 0.20,
draught 0.13, distance 0.08, dwt 0.00, winter −0.03.

## 5. Time coverage — an important gap

Departures run from 2017-11-01 to 2018-10-21, but **there are no voyages in February, March or
April** (the AIS source has no data for those months):

| Month | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Voyages | 1,255 | 0 | 0 | 0 | 1,358 | 2,961 | 3,396 | 2,716 | 961 | 1,016 | 2,524 | 2,418 |

So "winter" (Nov–Apr) in the data means Nov–Jan only, and the hardest ice months are absent.
Median effective speed differs little between winter and summer (≤ 0.3 kn per type).
The API adds a note when the departure month is not in the training data.

## 6. Concentration and splits

* Median 5 voyages per vessel; the top 10 vessels contribute 21.1% of voyages (max 437).
  PAS (83 vessels, 6,619 voyages) is dominated by a few ferry lines.
* **Vessel-grouped 5-fold CV** (`cv_fold`, StratifiedGroupKFold by type, seed 42): folds of
  3,718–3,733 voyages and 253–266 vessels; **0 vessels shared between folds**.
* **Chronological holdout** (`chronological_holdout`, atd ≥ 2018-09-01): 1,977 voyages
  (PAS 765, GC 653, T 268, RORO 182, CONT 109). 95.5% of these are from vessels already seen
  before September, so the holdout tests time drift, not new vessels.
* 2,898 directed port pairs; even with vessel-grouped folds most test voyages sail a port pair
  that appears in training (reported separately in the evaluation).

## 7. Features and leakage

Model inputs (`app/ml/eta/eta_features.py`):

* basic: `straight_line_km`, `vessel_type`, `month_sin`, `month_cos`, `winter`
* full: basic + `dwt`, `power_kw`, `draft_m`, `breadth_m`, `vessel_max_speed_knots`, `ice_class_ordinal`
  (IAS 5, IA 4, IB 3, IC 2, II 1, III 0)

Never inputs: `actual_duration_hours`, `effective_speed_knots`, `avg_speed_knots` (reconstructs
duration within ~1% median), `ais_observation_count`, `sailed_distance_km`, `track_ratio`, `ata`,
QC flags. Port IDs are not used as features (unavailable to the API for arbitrary coordinates).
Weather is not used in v1 (Open-Meteo marine history only starts in 2022, after this data).

## 8. External validation data (2019)

`ais_validation_voyages.csv` / `validation_set_summer.csv`: 330 voyages, May–June 2019.

* Tracks are complete: first observation = ATD, last = ATA and the arrival position, so the
  straight-line distance uses exactly the training definition. The prepared file matches the
  existing summary for every voyage (duration and positions).
* Types: GC 159, PAS 96, T 43, RORO 21, CONT 11. Straight-line median 326 km (9–1,320);
  duration median 18.6 h; effective speed median 9.2 kn.
* **191 voyages (58%) are from vessels in the training data; 139 are from unseen vessels.**
  Characteristics are available for 195 voyages (from the 2017–18 source).
* **Port IDs are inconsistent with training**: 59 of the 101 port IDs are not in `ports_dict.pkl`.
  Routes are therefore matched by location (start and end within 20 km of a training voyage):
  244 seen, 86 unseen.
* The file was never used for training or tuning. Results on it are reported separately by
  seen/unseen vessel and route; it is not a fully independent test (vessel overlap, summer only).
