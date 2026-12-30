
import csv
from pathlib import Path

def validate_dataset():

    path = Path(
        "app/ml/data/environmental_route_features.csv"
    )

    with path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        records = list(reader)

    print("\nVOYAGEIQ DATASET VALIDATION")
    print("--------------------------")

    print("Total records:", len(records))

    segment_ids = [
        record["segment_id"] for record in records
    ]

    print("Unique segment IDs:", len(set(segment_ids)))
    print("Duplicate segment IDs:",
          len(segment_ids) - len(set(segment_ids)))

    print("\nMISSING VALUES")
    print("--------------")

    fields = [
        "wave_height",
        "wave_direction",
        "wave_period",
        "ocean_current_velocity",
        "ocean_current_direction",
        "sea_surface_temperature",
        "wind_speed_10m",
        "wind_direction_10m",
    ]

    for field in fields:

        missing = sum(
            1 for record in records
            if record[field] in ("", "None", "null")
        )

        print(f"{field}: {missing} missing values")

    print("\nTIMESTAMP CHECK")
    print("---------------")

    marine_times = set(
        record["marine_time"] for record in records
    )

    wind_times = set(
        record["wind_time"] for record in records
    )

    print("Marine timestamps:", len(marine_times))
    print("Wind timestamps:", len(wind_times))

    print("\nDataset validation finished.")


if __name__ == "__main__":
    validate_dataset()
