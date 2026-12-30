
import csv
import math
from pathlib import Path


INPUT_PATH = (
    "app/ml/data/environmental_route_features.csv"
)

OUTPUT_PATH = (
    "app/ml/data/engineered_environmental_features.csv"
)


def direction_to_components(speed, direction_degrees):
    """
    Convert speed and compass direction into
    eastward and northward components.

    Directions are interpreted as the direction
    TOWARD which the vector points.
    """

    if speed is None or direction_degrees is None:
        return None, None

    radians = math.radians(float(direction_degrees))

    east_component = float(speed) * math.sin(radians)
    north_component = float(speed) * math.cos(radians)

    return east_component, north_component


def safe_float(value):
    """Convert a CSV value to float, preserving missing values."""

    if value is None or str(value).strip().lower() in (
        "", "none", "null"
    ):
        return None

    return float(value)


def engineer_features(record):

    # Read environmental values
    wind_speed = safe_float(record["wind_speed_10m"])
    wind_direction = safe_float(record["wind_direction_10m"])

    current_speed = safe_float(
        record["ocean_current_velocity"]
    )

    current_direction = safe_float(
        record["ocean_current_direction"]
    )

    wave_height = safe_float(record["wave_height"])
    wave_period = safe_float(record["wave_period"])

    sea_temperature = safe_float(
        record["sea_surface_temperature"]
    )

    # Convert wind speed from m/s to km/h
    wind_speed_kmh = (
        wind_speed * 3.6
        if wind_speed is not None else None
    )

    # Convert current speed from m/s to km/h
    current_speed_kmh = (
        current_speed * 3.6
        if current_speed is not None else None
    )

    # Calculate environmental vector components
    wind_east, wind_north = direction_to_components(
        wind_speed, wind_direction
    )

    current_east, current_north = direction_to_components(
        current_speed, current_direction
    )

    # Preserve original data and add engineered features
    engineered = {
        **record,

        "wind_speed_kmh": (
            round(wind_speed_kmh, 3)
            if wind_speed_kmh is not None else None
        ),

        "current_speed_kmh": (
            round(current_speed_kmh, 3)
            if current_speed_kmh is not None else None
        ),

        "wind_east_component": (
            round(wind_east, 4)
            if wind_east is not None else None
        ),

        "wind_north_component": (
            round(wind_north, 4)
            if wind_north is not None else None
        ),

        "current_east_component": (
            round(current_east, 4)
            if current_east is not None else None
        ),

        "current_north_component": (
            round(current_north, 4)
            if current_north is not None else None
        ),

        "wave_height_missing": int(
            wave_height is None
        ),

        "wave_period_missing": int(
            wave_period is None
        ),

        "current_speed_missing": int(
            current_speed is None
        ),

        "sea_temperature_missing": int(
            sea_temperature is None
        ),
    }

    return engineered


def build_engineered_dataset():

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
        engineer_features(record)
        for record in records
    ]

    output_path.parent.mkdir(
        parents=True, exist_ok=True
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

    print("\nVOYAGEIQ FEATURE ENGINEERING")
    print("----------------------------")
    print("Original records:", len(records))
    print("Engineered records:", len(engineered_records))
    print("New features added:", len(fieldnames) - 18)
    print("Output file:", output_path)

    print("\nFIRST ENGINEERED RECORD")
    print("-----------------------")
    print(engineered_records[0])


if __name__ == "__main__":
    build_engineered_dataset()
