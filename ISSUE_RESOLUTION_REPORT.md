# Issue resolution report

Covers all 16 issues open on 2 January 2027 (#5 to #20). The issues have no labels, priorities, comments or
explicit acceptance criteria, so each was judged against its "Changes Made" and "Testing" lists.

**12 resolved, 1 partly addressed, 3 not applicable to the current code.**

| Issue | Title | Problem | Implementation | Tests | Status |
|---|---|---|---|---|---|
| #5 | Optimize API response performance | Routes checked thousands of points one at a time; every endpoint repeated the same mapping code; large uncompressed JSON; the first ETA request loaded the models | Batched geospatial checks, shared request mapping, gzip, model warm-up at startup | `test_api_contract.py`, golden routes | Resolved |
| #6 | Optimize SQLAlchemy queries | The backend has no database, SQLAlchemy models or queries | None | None | Not applicable |
| #7 | Asynchronous external communication | A new connection per weather request; the timeout applied to each socket read, so a slow answer could take far longer | One pooled HTTP client with connection reuse, a deadline for the whole request and a clean shutdown. Lookups run in worker threads, so they do not block other requests | `test_external_data.py` (local server), `test_slow_weather_does_not_block_other_requests` | Resolved |
| #8 | Caching for external data | A 15-minute bounded cache existed, but expired entries stayed until the cache was full, and a full cache was scanned on every insert | Expired entries are dropped from the front on insert; hit, miss and size counters | `test_external_data.py`, `test_weather_limits_cache.py` | Resolved |
| #9 | Optimize A* route generation | Parallel requests added temporary ports to one shared graph and could use or remove each other's; a failed destination left its origin port behind; a damaged graph cache stopped startup | Private graph per request, batched edge checks, vectorised distances, cache recovery and atomic writes. The heuristic was reviewed: it is admissible and unchanged | `test_routing_isolation.py`, `test_geospatial.py`, golden routes | Resolved |
| #10 | Optimize route segmentation | One distance call per segment; midpoints of segments crossing 180° landed on the other side of the globe; NaN coordinates accepted | One distance call per route, correct midpoints, finite-coordinate check | `test_features_and_models.py` | Resolved |
| #11 | External API reliability | A null or non-object answer raised an exception; NaN reached the response; answers without any value counted as complete; Retry-After was ignored | Answers are validated, unusable values are missing data, Retry-After is honoured within the time budget, response size is limited | `test_external_data.py` | Resolved |
| #12 | Model loading and inference | Concurrent first requests each loaded the models; each route option repeated the same prediction | Load once under a lock, reuse identical predictions, warm-up, reject non-finite inputs. Applies to the ETA models, the only ML models in the repository | `test_features_and_models.py`, `test_eta_model.py` | Resolved |
| #13 | Environmental feature engineering | Two copies of the number parser; NaN, text and impossible values were accepted or raised errors | One validation module for the live API and the offline datasets | `test_features_and_models.py` | Resolved |
| #14 | Segment-level risk aggregation | There is no risk model and there are no segment risk predictions to aggregate. The averages that do exist hid short dangerous stretches | `environmental_summary` also reports the highest wind, current and waves of any segment | `test_one_rough_segment_is_not_hidden_by_the_average` | Partly addressed; keep open |
| #15 | Fuel prediction pipeline | Non-numeric capacities raised TypeError and a 100% ETA error divided by zero, although the function promises never to raise; an incomplete calibration file failed late | Inputs and the calibration file are validated | `test_features_and_models.py`, `test_fuel_estimator.py` | Resolved |
| #16 | Background voyage monitoring | The backend has no scheduler, background jobs or stored voyages | None | None | Not applicable |
| #17 | JWT authentication and authorization | The backend has no users, tokens, roles or protected endpoints | None | None | Not applicable |
| #18 | Request validation and error handling | NaN in a request caused a 500; error responses contained internal text and file paths; a missing dataset was reported as "no route" | Finite-number and range validation, one error mapping, 503 for missing data | `test_api_contract.py` | Resolved |
| #19 | Test coverage | Routing and API tests needed a 1.2 GB dataset | 213 tests in `tests/unit` that need neither the dataset nor the network. The only authorization mechanism, route signatures, is covered; there is no login to test (see #17) | `tests/unit` | Resolved |
| #20 | Logging and health monitoring | No request IDs or metrics; `/health` always said "healthy" and crashed without data | Request IDs, optional JSON logs, `/health/live`, `/health/ready`, `/metrics`; request content is not logged | `test_api_contract.py` | Resolved |

## Issues that stay open

#6, #16 and #17 describe improvements to parts that do not exist here. Adding a database, a scheduler or user
accounts would be new product features that need decisions from the repository owner (which data to store, who may
see it, how users sign in), so they were not invented in this contribution. #14 needs a defined risk model first.

No open issue is frontend-only, and no frontend file was changed.

## Known problems not changed here

* Routes across the 180° meridian go the long way round (documented in `tests/golden_routes.py`). Fixing it
  changes routes, which needs the routing owner's review.
* Four tests need training CSV files that are not in the repository and fail on any fresh copy, before and after
  this work: `test_reference_dataset_is_consistent` and three `test_dataset_*` tests in `test_eta_model.py`.
