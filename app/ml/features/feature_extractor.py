
from typing import List, Dict, Tuple


def extract_route_features(
    segments: List[Dict],
) -> List[Dict]:

    if not segments:
        raise ValueError("Segments list cannot be empty")

    features = []

    for segment in segments:

        start_lon, start_lat = segment["start"]
        end_lon, end_lat = segment["end"]

        # Calculate approximate midpoint
        midpoint_lon = (start_lon + end_lon) / 2
        midpoint_lat = (start_lat + end_lat) / 2

        feature = {
            "segment_id": segment["segment_id"],
            "start_lon": round(start_lon, 6),
            "start_lat": round(start_lat, 6),
            "end_lon": round(end_lon, 6),
            "end_lat": round(end_lat, 6),
            "midpoint_lon": round(midpoint_lon, 6),
            "midpoint_lat": round(midpoint_lat, 6),
            "distance_km": segment["distance_km"],
        }

        features.append(feature)

    return features
  