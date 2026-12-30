# AIS voyage quality report

Generated 2026-12-09 18:40 UTC by `app/ml/data/flag_ais_voyages.py`.
Input `app/ml/data/ais_training_voyages_fast.csv`; output `app/ml/data/ais_voyages_flagged.csv`.
No voyage was removed or changed; flags only mark voyages for review.

## Totals
- Voyages: **18,902**
- Unique vessels: **1,316**
- Period: 2017-11-01 09:22:43 to 2018-10-21 16:22:27
- Voyages needing review (any flag): **941** (5.0%)
- Clean voyages (no flag): **17,961** (95.0%)

## Vessel types
| AIS type | Meaning | Voyages | % | Vessels | Clean voyages | Median duration (h) | Median distance (km) |
|---|---|---|---|---|---|---|---|
| PAS | Passenger / ferry | 6,651 | 35.2 | 83 | 6,463 | 6.3 | 162 |
| GC | General cargo | 6,429 | 34.0 | 714 | 6,078 | 19.1 | 328 |
| T | Tanker | 2,694 | 14.3 | 352 | 2,507 | 13.0 | 238 |
| RORO | Roll-on/roll-off | 1,759 | 9.3 | 52 | 1,669 | 9.1 | 250 |
| CONT | Container | 1,369 | 7.2 | 115 | 1,244 | 12.4 | 272 |

## Flags
| Flag | Exact rule | Voyages | % |
|---|---|---|---|
| `overspeed` | implied speed > vessel's listed `vessel_max_speed` | 335 | 1.8 |
| `severe_overspeed` | implied speed > 1.2 x listed max speed | 54 | 0.3 |
| `excessive_track_distance` | distance_km / straight-line km > 3.0 | 142 | 0.8 |
| `unusual_duration` | |robust z| of log(duration) > 5.0 within the same directed port pair (pairs with >= 10 voyages) | 172 | 0.9 |
| `sparse_ais_observations` | ais_observation_count <= 3 | 159 | 0.8 |
| `low_average_speed` | implied speed < 3.0 kn | 219 | 1.2 |
| `speed_distance_mismatch` | abs(implied speed - avg_speed_knots) > 0.5 x avg_speed_knots | 75 | 0.4 |
| `distance_under_1km` | distance_km < 1.0 | 30 | 0.2 |
| `klaipeda_harbour_movement` | start/end ports are 8728 and 8176, either direction | 173 | 0.9 |
| `needs_review` | any of the flags above | 941 | 5.0 |

Implied speed = `distance_km / 1.852 / actual_duration_hours` (knots). Robust z = (log duration - route median) / (1.4826 x median absolute deviation).

### Voyages that some checks could not evaluate
- overspeed checks (vessel has no listed max speed): 70
- unusual_duration (port pair has < 10 voyages): 5,752
- unusual_duration (route has zero spread, MAD = 0): 0

### How many flags each voyage has
| Flags | Voyages |
|---|---|
| 0 | 17,961 |
| 1 | 675 |
| 2 | 158 |
| 3 | 70 |
| 4 | 32 |
| 5 | 6 |

## Possible filtering rules (counts remaining, nothing is deleted)
| Rule | Voyages kept | Vessels kept | Voyages excluded |
|---|---|---|---|
| A. Keep everything | 18,902 | 1,316 | 0 |
| B. Exclude Klaipeda harbour movements | 18,729 | 1,314 | 173 |
| C. Exclude sparse + severe overspeed + Klaipeda | 18,605 | 1,307 | 297 |
| D. C + distance < 1 km + speed/distance mismatch | 18,572 | 1,305 | 330 |
| E. D + excessive track distance | 18,433 | 1,301 | 469 |
| F. Clean only (exclude any flag) | 17,961 | 1,285 | 941 |

Voyages kept per vessel type under each rule:

| Rule | PAS | GC | T | RORO | CONT |
|---|---|---|---|---|---|
| A. Keep everything | 6,651 | 6,429 | 2,694 | 1,759 | 1,369 |
| B. Exclude Klaipeda harbour movements | 6,651 | 6,348 | 2,686 | 1,759 | 1,285 |
| C. Exclude sparse + severe overspeed + Klaipeda | 6,619 | 6,310 | 2,655 | 1,758 | 1,263 |
| D. C + distance < 1 km + speed/distance mismatch | 6,607 | 6,304 | 2,644 | 1,755 | 1,262 |
| E. D + excessive track distance | 6,575 | 6,275 | 2,575 | 1,753 | 1,255 |
| F. Clean only (exclude any flag) | 6,463 | 6,078 | 2,507 | 1,669 | 1,244 |

## Notable anomalies
- Fastest implied speed: 458 kn (MMSI 229378000, voyage 7606, 454 km in 0.54 h from only 2 observations). This is an AIS position jump, not a real voyage.
- Longest voyage: 379 h, 5841 km sailed between ports 674 km apart (MMSI 230664000, voyage 10957). No AIS gap over 2 h, so the extraction rules accepted it; it is probably several legs or long waiting.
- Klaipeda ports 8728/8176: 173 voyages, median 1.95 km and 0.50 h. These are moves inside one harbour, not port-to-port voyages.
- Other port pairs with voyages under 1 km: 421815->27668 (5).
- 24 vessels have a listed max speed below their own median voyage speed, so their listing is probably wrong; 144 of the 335 overspeed flags come from these vessels.

## Threshold justification
- Overspeed uses each vessel's own listed top speed from the source data instead of a guessed fixed limit. A ship cannot average faster than its top speed over a whole voyage; small excesses can come from favourable currents or an inaccurate listing.
- Severe overspeed allows a 20% margin above the listed top speed. Baltic surface currents are weak compared with ship speeds, so going more than 20% faster than the listed maximum is very unlikely to be real and points to position jumps or a wrong listing. 1.2 is a judgement call, documented so it can be changed.
- Excessive track distance: a ship rarely sails more than 3 times the straight-line distance between two ports. In this data the median ratio is 1.11 and the 99th percentile is about 2.7, so > 3 picks out the most extreme ~1% (waiting areas, loitering, chained legs).
- Unusual duration compares a voyage only with other voyages on the same directed port pair, because a normal duration depends on the route. A log scale is used because durations are skewed; median and MAD are used because they are not distorted by the outliers being searched for. |z| > 5 is far outside normal variation, so only extreme cases are flagged.
- Sparse observations: with 3 or fewer AIS positions the track is at most two straight lines, so the sailed distance cannot be trusted.
- Low average speed: merchant ships and ferries normally transit at about 10-20 kn (median here 11.8 kn). Under 3 kn for a whole voyage means the ship was mostly stopped or manoeuvring, which is about the slowest 1% of voyages.
- Speed/distance mismatch compares two independent measurements of the same thing: speed from distance and time, and the ships' own reported speeds. A disagreement of more than half suggests position jumps or bad speed readings.
- Distance under 1 km cannot be a voyage between two different ports.
- Klaipeda harbour movement uses the two port IDs identified during validation (neighbouring grid cells at about 55.65 N, 21.15 E). The IDs are kept unchanged.

## Limitations
- Thresholds are documented judgement calls, not industry standards. The qc_* columns allow them to be changed without re-running the extraction.
- vessel_max_speed is a static listing per vessel. It is missing for some vessels, and for a few it is clearly wrong (for example 1.0 kn for a container ship).
- Unusual duration is only checked on port pairs with at least 10 voyages.
- Distance is the AIS track from the first position outside the departure port to the first slow position inside the arrival port. It is not a berth-to-berth distance.
- These flags only find bad data. A voyage with no flags can still include waiting time, weather delays or ice, which are real and should not be removed automatically.
