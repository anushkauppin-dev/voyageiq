
import csv
import math
from pathlib import Path


INPUT_PATH = (
    "app/ml/data/environmental_route_features.csv"
)

OUTPUT_PATH = (
    "app/ml/data/route_relative_environmental_features.csv"
)


def safe_float(value):
    """Convert values to float while preserving missing data."""

    if value is None or str(value).strip().lower() in (
        "", "none", "null"
    ):
        return None

    return float(value)


def calculate_bearing(start_lon, start_lat, end_lon, end_lat):
    """
    Calculate initial travel bearing from start to end.

    Returns bearing in degrees clockwise from true north.
    """

    lat1 = math.radians(start_lat)
    lat2 = math.radians(end_lat)
    delta_lon = math.radians(end_lon - start_lon)

    y = math.sin(delta_lon) * math.cos(lat2)

    x = (
        math.cos(lat1) * math.sin(lat2)
        - math.sin(lat1) * math.cos(lat2)
        * math.cos(delta_lon)
    )

    bearing = math.degrees(math.atan2(y, x))

    return (bearing + 360) % 360


def calculate_route_components(speed, direction, bearing):
    """
    Calculate along-route and cross-route components.

    All speeds must use the same unit.

    Positive along-route:
        Environmental vector points forward.

    Negative along-route:
        Environmental vector points backward.

    Positive cross-route:
        Environmental vector points to the right
        of the direction of travel.
    """

    if speed is None or direction is None:
        return None, None

    direction_rad = math.radians(direction)
    bearing_rad = math.radians(bearing)

    # Convert environmental direction into east/north
    east = speed * math.sin(direction_rad)
    north = speed * math.cos(direction_rad)

    # Project environmental vector onto route direction
    along_route = (
        east * math.sin(bearing_rad)
        + north * math.cos(bearing_rad)
    )

    # Project environmental vector across route
    cross_route = (
        east * math.cos(bearing_rad)
        - north * math.sin(bearing_rad)
    )

    return along_route, cross_route


def engineer_route_relative_features(record):

    start_lon = float(record["start_lon"])
    start_lat = float(record["start_lat"])
    end_lon = float(record["end_lon"])
    end_lat = float(record["end_lat"])

    # 1. Calculate ship's route bearing
    bearing = calculate_bearing(
        start_lon,
        start_lat,
        end_lon,
        end_lat
    )

    # 2. Read wind information
    wind_speed = safe_float(record["wind_speed_10m"])
    wind_direction_from = safe_float(
        record["wind_direction_10m"]
    )

    # Meteorological wind direction is FROM.
    # Convert it to the direction the wind moves TOWARD.
    wind_direction_to = (
        (wind_direction_from + 180) % 360
        if wind_direction_from is not None
        else None
    )

    # 3. Read ocean current information
    current_speed = safe_float(
        record["ocean_current_velocity"]
    )

    current_direction_to = safe_float(
        record["ocean_current_direction"]
    )

    # Open-Meteo marine current direction is TOWARD.
    # Do not reverse it.

    # 4. Calculate wind components
    wind_along, wind_cross = calculate_route_components(
        wind_speed,
        wind_direction_to,
        bearing
    )

    # 5. Calculate current components
    current_along, current_cross = calculate_route_components(
        current_speed,
        current_direction_to,
        bearing
    )

    # 6. Convert along-route components to km/h
    wind_along_kmh = (
        wind_along * 3.6
        if wind_along is not None else None
    )

    current_along_kmh = (
        current_along * 3.6
        if current_along is not None else None
    )

    # 7. Preserve original data and add new features
    engineered = {
        **record,

        "route_bearing_deg": round(bearing, 3),

        "wind_direction_to_deg": (
            round(wind_direction_to, 3)
            if wind_direction_to is not None else None
        ),

        "wind_along_route_ms": (
            round(wind_along, 4)
            if wind_along is not None else None
        ),

        "wind_cross_route_ms": (
            round(wind_cross, 4)
            if wind_cross is not None else None
        ),

        "wind_along_route_kmh": (
            round(wind_along_kmh, 4)
            if wind_along_kmh is not None else None
        ),

        "current_along_route_ms": (
            round(current_along, 4)
            if current_along is not None else None
        ),

        "current_cross_route_ms": (
            round(current_cross, 4)
            if current_cross is not None else None
        ),

        "current_along_route_kmh": (
            round(current_along_kmh, 4)
            if current_along_kmh is not None else None
        ),
    }

    return engineered


def build_route_relative_dataset():

    input_path = Path(INPUT_PATH)
    output_path = Path(OUTPUT_PATH)

    if not input_path.exists():
        raise FileNotFoundError(
            f"Input dataset not found: {input_path}"
        )

    with input_path.open(
        "r", newline="", encoding="utf-8"
    ) as file:

        reader = csv.DictReader(file)
        records = list(reader)

    if not records:
        raise ValueError("Input dataset is empty")

    engineered_records = [
        engineer_route_relative_features(record)
        for record in records
    ]

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    fieldnames = list(engineered_records[0].keys())

    with output_path.open(
        "w", newline="", encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(engineered_records)

    print("\nVOYAGEIQ ROUTE-RELATIVE FEATURE ENGINEERING")
    print("-------------------------------------------")

    print("Original records:", len(records))
    print("Engineered records:", len(engineered_records))
    print("New features added:", len(fieldnames) - len(records[0]))
    print("Output file:", output_path)

    print("\nFIRST ROUTE-RELATIVE RECORD")
    print("---------------------------")
    print(engineered_records[0])


if __name__ == "__main__":
    build_route_relative_dataset()
