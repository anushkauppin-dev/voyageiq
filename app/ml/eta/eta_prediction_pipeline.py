
import csv
import uuid
from pathlib import Path
from statistics import mean

from app.ml.eta.eta_baseline import calculate_eta


# Dataset location
DATASET_PATH = Path(
    "app/ml/data/final_route_dataset.csv"
)

SUPPORTED_VESSELS = [
    "container",
    "bulk_cargo",
    "oil_tanker"
]


def read_route_dataset(file_path):
    """Read the final route dataset."""

    if not file_path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {file_path}"
        )

    with file_path.open(
        "r",
        newline="",
        encoding="utf-8"
    ) as file:

        records = list(csv.DictReader(file))

    if not records:
        raise ValueError("Route dataset is empty.")

    return records


def get_average(records, column):
    """Calculate average while ignoring missing values."""

    values = []

    for record in records:
        value = record.get(column, "").strip()

        if value:
            try:
                values.append(float(value))
            except ValueError:
                continue

    if not values:
        return None

    return round(mean(values), 4)


def prepare_route_information(records):
    """Calculate total distance and environmental summaries."""

    total_distance_km = sum(
        float(record["distance_km"])
        for record in records
    )

    environmental_summary = {
        "avg_wind_speed_ms": get_average(
            records, "wind_speed_10m"
        ),

        "avg_wind_along_route_ms": get_average(
            records, "wind_along_route_ms"
        ),

        "avg_current_velocity_ms": get_average(
            records, "ocean_current_velocity"
        ),

        "avg_current_along_route_ms": get_average(
            records, "current_along_route_ms"
        ),

        "avg_wave_height_m": get_average(
            records, "wave_height"
        ),

        "avg_sea_surface_temperature_c": get_average(
            records, "sea_surface_temperature"
        )
    }

    return round(total_distance_km, 2), environmental_summary


def predict_route_eta(
    vessel_type,
    speed_knots=None,
    dataset_path=DATASET_PATH
):
    """Generate an ETA prediction for a complete route."""

    vessel_type = vessel_type.strip().lower()

    if vessel_type not in SUPPORTED_VESSELS:
        raise ValueError(
            f"Unsupported vessel type: {vessel_type}"
        )

    records = read_route_dataset(dataset_path)

    distance_km, environmental_summary = (
        prepare_route_information(records)
    )

    # Use existing ETA baseline
    eta_result = calculate_eta(
        distance_km=distance_km,
        vessel_type=vessel_type,
        speed_knots=speed_knots
    )

    # Generate a unique ID for this prediction request
    voyage_id = "VQ-" + uuid.uuid4().hex[:10].upper()

    return {
        "voyage_id": voyage_id,
        "total_segments": len(records),
        "distance_km": distance_km,
        "vessel_type": eta_result["vessel_type"],
        "speed_knots": eta_result["speed_knots"],
        "speed_source": eta_result["speed_source"],
        "eta_hours": eta_result["eta_hours"],
        "eta_days": eta_result["eta_days"],
        "environmental_summary": environmental_summary
    }


if __name__ == "__main__":

    print("\nVOYAGEIQ ETA PREDICTION")
    print("----------------------")

    print("\nSupported vessel types:")
    print("1. container")
    print("2. bulk_cargo")
    print("3. oil_tanker")

    vessel_input = input(
    "\nEnter vessel type (1/2/3 or name): "
).strip().lower()

    vessel_options = {
    "1": "container",
    "2": "bulk_cargo",
    "3": "oil_tanker"
}

    vessel_type = vessel_options.get(
    vessel_input,
    vessel_input
)
    speed_input = input(
        "Enter vessel speed in knots (press Enter for estimated speed): "
    ).strip()

    if speed_input:
        try:
            speed_knots = float(speed_input)
        except ValueError:
            raise ValueError(
                "Speed must be a valid number."
            )
    else:
        speed_knots = None

    result = predict_route_eta(
        vessel_type=vessel_type,
        speed_knots=speed_knots
    )

    print("\nVOYAGEIQ PREDICTION RESULT")
    print("-------------------------")

    for key, value in result.items():
        print(f"{key}: {value}")
