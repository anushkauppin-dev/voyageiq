
import csv
import math
from pathlib import Path


# Locate the project root
PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_FILE = (
    PROJECT_ROOT
    / "app"
    / "ml"
    / "data"
    / "route_relative_environmental_features.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "app"
    / "ml"
    / "data"
    / "final_route_dataset.csv"
)


# Features to retain in the final dataset
FEATURE_COLUMNS = [
    # Segment identification
    "segment_id",

    # Route coordinates
    "start_lon",
    "start_lat",
    "end_lon",
    "end_lat",
    "midpoint_lon",
    "midpoint_lat",
    "distance_km",

    # Environmental observation timestamps
    "marine_time",
    "wind_time",

    # Marine conditions
    "wave_height",
    "wave_direction",
    "wave_period",
    "ocean_current_velocity",
    "ocean_current_direction",
    "sea_surface_temperature",

    # Wind conditions
    "wind_speed_10m",
    "wind_direction_10m",

    # Route-relative features
    "route_bearing_deg",
    "wind_direction_to_deg",
    "wind_along_route_ms",
    "wind_cross_route_ms",
    "wind_along_route_kmh",
    "current_along_route_ms",
    "current_cross_route_ms",
    "current_along_route_kmh",
]


# Columns that should contain numeric values
NUMERIC_COLUMNS = [
    column for column in FEATURE_COLUMNS
    if column not in [
        "segment_id",
        "marine_time",
        "wind_time",
    ]
]


def convert_numeric(value, column_name):
    """
    Convert numeric values to float.
    Keep missing values empty instead of replacing them with zero.
    """

    if value is None or value.strip() == "":
        return ""

    try:
        number = float(value)
    except ValueError:
        raise ValueError(
            f"Invalid numeric value in {column_name}: {value}"
        )

    if not math.isfinite(number):
        raise ValueError(
            f"Non-finite value in {column_name}: {value}"
        )

    return round(number, 6)


def build_final_dataset():

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Input file not found: {INPUT_FILE}"
        )

    final_records = []

    with open(INPUT_FILE, "r", newline="", encoding="utf-8") as file:

        reader = csv.DictReader(file)

        if reader.fieldnames is None:
            raise ValueError("Input CSV has no header row.")

        missing_columns = [
            column for column in FEATURE_COLUMNS
            if column not in reader.fieldnames
        ]

        if missing_columns:
            raise ValueError(
                f"Missing columns in input CSV: {missing_columns}"
            )

        for row in reader:

            final_record = {}

            for column in FEATURE_COLUMNS:

                value = row.get(column, "")

                if column in NUMERIC_COLUMNS:
                    final_record[column] = convert_numeric(
                        value, column
                    )
                else:
                    final_record[column] = (
                        value.strip() if value else ""
                    )

            final_records.append(final_record)

    # Validate segment IDs
    segment_ids = [
        record["segment_id"]
        for record in final_records
    ]

    if len(segment_ids) != len(set(segment_ids)):
        raise ValueError("Duplicate segment IDs found!")

    if not final_records:
        raise ValueError("No records found in input CSV.")

    # Save the final dataset
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(
        OUTPUT_FILE,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=FEATURE_COLUMNS
        )

        writer.writeheader()
        writer.writerows(final_records)

    # Display summary
    print("\nVOYAGEIQ FINAL DATASET")
    print("---------------------")

    print(f"Total segments: {len(final_records)}")
    print(f"Total features: {len(FEATURE_COLUMNS)}")
    print(f"Unique segment IDs: {len(set(segment_ids))}")

    print("\nOutput file:")
    print(OUTPUT_FILE)

    print("\nFirst record:")
    print(final_records[0])


if __name__ == "__main__":
    build_final_dataset()
