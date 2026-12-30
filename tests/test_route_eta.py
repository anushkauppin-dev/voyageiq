"""
/route/eta integration tests using real routing-engine output and the live
Open-Meteo API (environmental summary). Needs network access.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

# Trelleborg -> Rostock: most frequent route in the AIS training data.
TRELLEBORG = {"lon": 13.0506, "lat": 55.2687}
ROSTOCK = {"lon": 12.0979, "lat": 54.1490}


def _post(**extra):
    payload = {"origin": TRELLEBORG, "destination": ROSTOCK, "refinement_level": 1, **extra}
    r = client.post("/route/eta", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


def test_route_eta_passenger_ml():
    d = _post(vessel_type="passenger", departure_time="2026-06-15T08:00:00Z")
    assert d["route_found"] is True and len(d["coordinates"]) >= 2
    assert d["prediction_source"] in ("ml", "baseline")
    if d["prediction_source"] == "ml":
        assert d["model_version"].startswith("eta-v1")
        assert d["predicted_effective_speed_knots"] > 0
        assert d["eta_distance_basis"] == "straight_line"
    assert d["eta_hours"] > 0 and d["weather_used_in_eta"] is False
    assert "avg_wind_speed_ms" in d["environmental_summary"]


def test_route_eta_full_characteristics():
    d = _post(vessel_type="ro_ro", dwt=6000, power_kw=20000, draft_m=6.0, breadth_m=28.0,
              vessel_max_speed_knots=20.0, ice_class="IA")
    assert d["eta_hours"] > 0
    if d["prediction_source"] == "ml":
        assert d["model_variant"] == "full"


def test_route_eta_existing_contract_unchanged():
    """Old-style request (container + speed) still returns the original baseline result."""
    d = _post(vessel_type="container", speed_knots=18)
    assert d["prediction_source"] == "baseline"
    assert d["speed_source"] == "user_provided"
    assert d["eta_hours"] == round(d["total_distance_km"] / (18 * 1.852), 2)
    for key in ["voyage_id", "total_segments", "vessel_type", "speed_knots", "eta_days",
                "environmental_summary", "total_distance_km"]:
        assert key in d


def test_route_eta_rejects_unknown_type():
    r = client.post("/route/eta", json={"origin": TRELLEBORG, "destination": ROSTOCK,
                                        "vessel_type": "submarine"})
    assert r.status_code == 422
