import math

VESSEL_DEFAULT_SPEEDS = {
    "container": 18.0,
    "bulk_cargo": 12.0,
    "oil_tanker": 13.0,
}


def calculate_eta(
    distance_km: float,
    vessel_type: str,
    speed_knots: float | None = None,
) -> dict:

    vessel_type = vessel_type.lower().strip()

    if vessel_type not in VESSEL_DEFAULT_SPEEDS:
        raise ValueError("Unsupported vessel type")

    # NaN passes every "<= 0" check, and an infinite speed gives an ETA of 0 hours.
    if not math.isfinite(distance_km):
        raise ValueError("Distance must be a finite number")

    if distance_km <= 0:
        raise ValueError("Distance must be greater than zero")

    if speed_knots is not None and not math.isfinite(speed_knots):
        raise ValueError("Speed must be a finite number")

    if speed_knots is not None and speed_knots <= 0:
        raise ValueError("Speed must be greater than zero")

    # Use manual speed when provided.
    # Otherwise, use vessel-type estimate.
    if speed_knots is not None:
        selected_speed = speed_knots
        speed_source = "user_provided"
    else:
        selected_speed = VESSEL_DEFAULT_SPEEDS[vessel_type]
        speed_source = "estimated"

    speed_kmh = selected_speed * 1.852

    eta_hours = distance_km / speed_kmh

    # Finite inputs can still overflow, e.g. a speed very close to zero.
    if not math.isfinite(eta_hours):
        raise ValueError("ETA is too large to calculate for this distance and speed")

    return {
        "distance_km": round(distance_km, 2),
        "vessel_type": vessel_type,
        "speed_knots": selected_speed,
        "speed_source": speed_source,
        "eta_hours": round(eta_hours, 2),
        "eta_days": round(eta_hours / 24, 2),
    }


if __name__ == "__main__":

    # Speed omitted: use vessel-type estimate
    result1 = calculate_eta(
        distance_km=9485.12,
        vessel_type="container",
    )

    # Speed provided: use user-entered speed
    result2 = calculate_eta(
        distance_km=9485.12,
        vessel_type="container",
        speed_knots=15,
    )

    print("ESTIMATED SPEED RESULT")
    print(result1)

    print("\nUSER-PROVIDED SPEED RESULT")
    print(result2)
