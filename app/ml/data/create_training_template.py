
import csv
from pathlib import Path

OUTPUT_FILE = Path("app/ml/data/voyage_training_data.csv")

# One row represents one completed voyage.
columns = [
    "voyage_id",
    "vessel_type",
    "speed_knots",
    "distance_km",
    "avg_wind_speed_ms",
    "avg_wind_along_route_ms",
    "avg_current_velocity_ms",
    "avg_current_along_route_ms",
    "avg_wave_height_m",
    "avg_sea_surface_temperature_c",
    "actual_duration_hours",
]

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

with OUTPUT_FILE.open("w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(file, fieldnames=columns)
    writer.writeheader()

print("VOYAGEIQ TRAINING TEMPLATE")
print("--------------------------")
print("Columns created:", len(columns))
print("Output file:", OUTPUT_FILE.resolve())
print("\nAdd one row for each completed voyage.")
print("Use actual recorded voyage duration as the target.")
