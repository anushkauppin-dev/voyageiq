from app.ml.features.feature_extractor import extract_route_features
from app.ml.features.dataset_builder import save_features_to_csv
import json
from urllib.request import Request, urlopen

from app.ml.features.route_segmenter import segment_route


BACKEND_URL = "http://127.0.0.1:8000/route"


def fetch_and_segment_route(
    origin: tuple,
    destination: tuple,
    refinement_level: int = 2,
    max_segment_km: float = 50.0,
) -> dict:
    """
    Fetch a route from the VoyageIQ backend
    and divide it into smaller geographical segments.

    Coordinates use (longitude, latitude).
    """

    payload = {
        "origin": {
            "lon": origin[0],
            "lat": origin[1],
        },
        "destination": {
            "lon": destination[0],
            "lat": destination[1],
        },
        "refinement_level": refinement_level,
    }

    request = Request(
        BACKEND_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=120) as response:
        route_data = json.loads(response.read().decode("utf-8"))

    if not route_data.get("route_found"):
        raise RuntimeError(
            f"Backend could not find a route: "
            f"{route_data.get('error_detail')}"
        )

    coordinates = [
        tuple(point)
        for point in route_data["coordinates"]
    ]

    if len(coordinates) < 2:
        raise ValueError("Backend returned insufficient route coordinates.")

    segments = segment_route(
        route_coords=coordinates,
        max_segment_km=max_segment_km,
    )

    features = extract_route_features(segments)

    save_features_to_csv(features)

    segmented_distance = sum(
        segment["distance_km"]
        for segment in segments
    )

    return {
        "route_coordinates_count": len(coordinates),
        "backend_distance_km": route_data["total_distance_km"],
        "segment_count": len(segments),
        "segmented_distance_km": round(segmented_distance, 2),
        "segments": segments,
        "traversed_chokepoints": route_data.get(
            "traversed_chokepoints", []
        ),
        "features": features,
    }


if __name__ == "__main__":

    # Port Said, Egypt
    origin = (32.3, 31.2)

    # Singapore
    destination = (103.8, 1.3)

    result = fetch_and_segment_route(
        origin=origin,
        destination=destination,
        refinement_level=2,
        max_segment_km=50.0,
    )

    print("\nVOYAGEIQ ROUTE INTEGRATION")
    print("-------------------------")

    print(
        "Original route coordinates:",
        result["route_coordinates_count"],
    )

    print(
        "Backend route distance:",
        result["backend_distance_km"],
        "km",
    )

    print(
        "Generated segments:",
        result["segment_count"],
    )

    print(
        "Segmented distance:",
        result["segmented_distance_km"],
        "km",
    )

    print(
        "Detected chokepoints:",
        result["traversed_chokepoints"],
    )

    print("\nFirst five extracted features:")
    for feature in result["features"][:5]:
        print(feature)