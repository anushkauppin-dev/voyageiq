# AIS voyages: suitability for VoyageIQ ETA prediction

Numbers come from `app/ml/data/assess_ais_eta_suitability.py`, saved in
`ais_eta_suitability_data.json`. They use the 17,961 clean voyages (no quality
flag) unless stated otherwise. No model was trained.

How the AIS data relates to VoyageIQ:
- **Routing engine (teammate):** global A* on a 3.5° grid, corridor refinement, route validation, chokepoints.
- **ETA layer (you):** `/route/eta`, 50 km segmentation, Open-Meteo weather, along-route wind and current components, baseline ETA.
- **Planned ML:** a duration model called from `dynamic_eta_pipeline.py`, with the baseline kept as fallback.

## 1. Can AIS vessel types map to the API types?

| AIS type | Voyages (all) | API type | Mapping |
|---|---|---|---|
| CONT (container) | 1,369 | `container` | **Reliable.** Same category. |
| T (tanker) | 2,694 | `oil_tanker` | **Partial.** "T" means any tanker: oil, chemical, product or gas. The data has no subtype. Deadweight ranges from 349 to 158,253 t, so it mixes very different ships. |
| GC (general cargo) | 6,429 | `bulk_cargo` | **Not reliable.** General cargo ships are not bulk carriers. The data has no bulk-carrier category. |
| PAS (passenger/ferry) | 6,651 | none | No API type. |
| RORO (roll-on/roll-off) | 1,759 | none | No API type. |

PAS and RORO make up 44.5% of voyages and have no matching API type. **Decision needed:** either add API types (for example `general_cargo`, `ro_ro`, `passenger`), or train only on CONT and T and accept that `bulk_cargo` has no historical data.

Static vessel details from the source data can serve as features. They are one value per vessel, not per voyage:
- `dwt` (deadweight tonnage)
- `draft` (listed, not the draught on that voyage)
- `power`
- `breadth`
- `vessel_max_speed`
- `iceclass`

Very few are missing: `dwt` for 3 vessels, `vessel_max_speed` for 17, `iceclass` for 95. **The API doesn't currently ask the user for any of them.**

## 2. Do Baltic voyages represent global ocean routes?

**Not well.**

| | AIS voyages | Typical VoyageIQ route |
|---|---|---|
| Area | Baltic Sea only (53.9–65.8°N, 9.4–30.3°E) | Global oceans and canals |
| Distance | median 211 km; 90% under 931 km; longest 2,127 km; **none over 2,000 km** | e.g. 9,504 km (earlier test) |
| Straight line under 400 km | 76.6% | rare |
| Conditions | sheltered sea; ice in winter (6,021 voyages Nov–Apr) | open ocean swell, long-range weather systems |

Speeds per type are realistic for coastal trading:
- **Container:** median 13.4 kn (10th–90th percentile 9.1–15.9).
- **Tanker:** median 10.2 kn.
- **General cargo:** median 9.6 kn.

A model trained on this data can learn how vessel type and size, ports, season, waiting and port approaches affect duration. It **cannot** be trusted to extrapolate to 10,000 km ocean crossings. It should be applied to routes of similar length, or the API should say clearly when a request is outside the training range.

## 3. Is AIS sailed distance comparable to planned routing distance?

I ran the routing engine as-is (`routing_service.calculate_route`, refinement level 1) on a random sample of 300 clean voyages, using each voyage's start and end positions.

| Result | Count |
|---|---|
| Route found | **144 / 300 (48%)** |
| …of which a straight two-point line (the under-400 km line-of-sight shortcut) | 103 |
| Failed: origin could not connect to the global water network | 87 |
| Failed: destination could not connect | 62 |
| Failed: point inland, or no path | 7 |

Success rate by straight-line distance:

| Straight-line distance | Routes found |
|---|---|
| Under 100 km | 70% |
| 100–200 km | 55% |
| 200–400 km | 41% |
| Over 400 km | about 23% |

Where a route was found, **sailed distance ÷ planned distance** had a median of 1.016 (25–75%: 1.00–1.05; 10–90%: 0.86–1.13). That's close, but mostly because the planned "route" was a straight line.

What this means:
- **The routing engine can't yet produce planned distances for most Baltic voyages.** The 3.5° global grid is too coarse for an enclosed, island-rich sea, so ports inside the Baltic often can't connect to it. This is a routing-engine limitation for your teammate to know about. I made no changes to routing code.
- **At prediction time `/route/eta` uses the planned distance, but AIS gives the sailed distance.** The two are different quantities. Options:
  - (a) Train on planned distances computed by the routing engine. This needs better Baltic coverage first.
  - (b) Train on straight-line distance, which is available for every voyage, and give the model the same at prediction time.
  - (c) Train on sailed distance and correct with a measured sailed/planned ratio.

  (b) is the simplest way to be consistent today.

## 4. How can historical weather be matched to the AIS voyages?

What Open-Meteo documents (checked against its documentation pages during this work):

| Variable | Available for Nov 2017–Oct 2018? |
|---|---|
| Wind speed/direction at 10 m | **Yes.** Historical Weather API (`archive-api.open-meteo.com/v1/archive`, hourly, ERA5 0.25° and ECMWF IFS 9 km from 2017, `start_date`/`end_date`, several coordinates per request). |
| Ocean currents | **No** through Open-Meteo. The marine API's current source (MeteoFrance SMOC) starts January 2022. |
| Sea surface temperature | **No** through Open-Meteo. It starts January 2022. |
| Wave height/direction/period | **Unclear.** The marine API lists ERA5-Ocean (1940 onwards, 0.5°), but the docs don't show how to select it. Needs a test request. |

Open-Meteo doesn't state request limits on these pages; check them before a bulk download. A likely source for Baltic currents, SST and waves in 2017–18 is the Copernicus Marine Service Baltic reanalysis products. **I haven't verified this.**

Recommended matching method:
1. The extracted CSV has only start and end points. Read each voyage's AIS positions between `atd` and `ata` from `training_set.csv` for that MMSI.
2. Take a point about every 50 km along the track (the same spacing as your segmentation), each with its **actual time**.
3. Get the weather at that place and hour, then reuse your along-route wind and current code (`calculate_route_components` in `route_relative_features.py`).
4. Average per voyage into the same six summary values `dynamic_eta_pipeline.py` already returns.

There's also a timing mismatch between training and prediction. Training would use the weather when the ship actually sailed. `/route/eta` currently uses **current** conditions at every segment. For the model to be consistent, prediction should use forecasts for each segment's expected passage time.

## 5. Are the available features enough for an initial ETA model?

| Feature | Usable? | Notes |
|---|---|---|
| Distance (straight line, or sailed via ratio) | Yes | See section 3 for the consistency issue. |
| Vessel type | Partly | See the mapping problem in section 1. |
| dwt, power, breadth, listed draft, listed max speed, iceclass | Yes | Join from the source by MMSI. Not collected by the API yet. |
| Start/end port, port pair | Yes | Only useful for ports in the training data, which are all Baltic. |
| Departure month/hour, winter flag | Yes | Ice and seasonal effects. |
| User-supplied speed | Partly | AIS has no "planned speed". The listed max speed or the vessel's past median speed are possible stand-ins. |
| Weather along the voyage | **Not yet** | Section 4. |
| **`avg_speed_knots`, `ais_observation_count`, `distance_km` ÷ duration, the `qc_*` speed columns** | **No: leakage** | Measured on the voyage itself, so unknown before departure. `distance ÷ avg_speed_knots` reproduces the real duration with a median error of **1.1%** (95.8% of voyages within 10%). A model given this feature would look almost perfect in testing and fail in real use. |

For context, the existing baseline formula, applied to AIS voyages with the API's default speeds and without fitting anything:
- **Container (18 kn):** predicts trips 25.7% shorter than reality (median).
- **Tanker as oil tanker (13 kn):** predicts trips 21.8% shorter.

The defaults are faster than these ships actually sail in the Baltic. Port approaches and waiting also add time. That gap is what an ML model would try to close.

## 6. Avoiding data leakage

The voyages are very concentrated:
- 1,285 vessels.
- The top 10 vessels have 21.7% of the clean voyages, and the top 50 have 46.6%.
- One vessel has 434 voyages, while the median is 4 per vessel.

Ferries repeat the same route many times.

| Split method | Test voyages whose vessel also appears in training |
|---|---|
| Random split by voyage | **97.4%** (leaks: the model memorises each ship) |
| Split by vessel (MMSI), as illustrated here | **0%** |

Recommendations:
- **Split by vessel.** Every voyage of a ship goes entirely into training or entirely into test, for example with grouped cross-validation on `mmsi`.
- Even with a vessel split, 79.9% of test voyages use a port pair that also appears in training. That's realistic for repeat Baltic trades, but it overstates performance on new routes. Also report results on **port pairs not seen in training**.
- Add a **time-based check** (train on earlier months, test on later ones), so the model isn't evaluated on the past while trained on the future.
- Use the quality flags **before** splitting, with the same rule on both sides.
- Never use the leakage columns listed in section 5 as inputs.

## 7. What must happen before training
1. Choose a filtering rule from the quality report. **C** (exclude sparse observations, severe overspeed and Klaipėda harbour moves) keeps 18,605 voyages.
2. Decide the vessel-type strategy: extend the API types, or limit to CONT and T.
3. Decide which distance definition is used in both training and prediction (section 3).
4. Extract the per-voyage AIS tracks and match historical weather (section 4). Wind is available now; currents, SST and waves need another source or a confirmed ERA5-Ocean path.
5. Build the training table: features from section 5 plus vessel details, target `actual_duration_hours`, no leakage columns.
6. Define the evaluation: vessel-grouped splits, unseen-route and time-based checks, compared against the current baseline.
7. Agree how the API handles requests outside the training range (non-Baltic, over 2,000 km): fall back to the baseline and say so in the response.
