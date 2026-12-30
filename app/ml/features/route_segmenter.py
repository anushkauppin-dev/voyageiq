
from typing import List, Tuple

from app.geo.geometry import (
    geodesic_distance_km,
    interpolate_geodesic,
)


def segment_route(
    route_coords: List[Tuple[float, float]],
    max_segment_km: float = 50.0,
) -> List[dict]:
    """
    Divide an ordered maritime route into smaller segments.

    Coordinates must be provided as (longitude, latitude).
    Each generated segment will be approximately max_segment_km
    or shorter.
    """

    if len(route_coords) < 2:
        raise ValueError(
            "A route must contain at least two coordinates."
        )

    if max_segment_km <= 0:
        raise ValueError(
            "Maximum segment distance must be greater than zero."
        )

    segments = []

    for i in range(len(route_coords) - 1):

        start_point = route_coords[i]
        end_point = route_coords[i + 1]

        # Generate intermediate points if this route section
        # is longer than the maximum segment distance.
        points = interpolate_geodesic(
            start_point,
            end_point,
            max_step_km=max_segment_km,
        )

        # Create smaller segments between consecutive points.
        for j in range(len(points) - 1):

            segment_start = points[j]
            segment_end = points[j + 1]

            distance = geodesic_distance_km(
                segment_start,
                segment_end,
            )

            # Ignore duplicate consecutive coordinates.
            if distance < 0.001:
                continue

            segments.append({
                "segment_id": len(segments) + 1,
                "start": segment_start,
                "end": segment_end,
                "distance_km": round(distance, 3),
            })

    return segments


if __name__ == "__main__":

    # Example route with two geographical sections.
    example_route = [
        (32.3, 31.2),
        (33.0, 30.5),
        (34.0, 29.5),
    ]

    result = segment_route(
        route_coords=example_route,
        max_segment_km=50.0,
    )

    print("\nVOYAGEIQ ROUTE SEGMENTATION")
    print("--------------------------")

    print(f"Original coordinates: {len(example_route)}")
    print(f"Generated segments: {len(result)}")

    total_distance = sum(
        segment["distance_km"]
        for segment in result
    )

    print(f"Total segmented distance: {total_distance:.2f} km")

    print("\nFirst five segments:")

    for segment in result[:5]:
        print(segment)
