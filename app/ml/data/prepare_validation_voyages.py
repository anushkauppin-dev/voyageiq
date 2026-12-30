
import pandas as pd
from pathlib import Path

INPUT_FILE = Path(
    r"C:\Users\Anushka\VoyageIQ_AIS_Data\validation_set_summer.csv"
)

OUTPUT_FILE = Path(__file__).parent / "ais_validation_voyages.csv"

# Read validation observations
df = pd.read_csv(INPUT_FILE)

# Convert timestamps
df["atd"] = pd.to_datetime(df["atd"], errors="coerce")
df["ata"] = pd.to_datetime(df["ata"], errors="coerce")

# Keep one record per vessel voyage
voyages = df.groupby(
    ["mmsi", "voyage"],
    as_index=False
).agg(
    vessel_type=("vessel_type", "first"),
    start_port=("start_port", "first"),
    end_port=("end_port", "first"),
    atd=("atd", "first"),
    ata=("ata", "first"),
    start_lat=("lat", "first"),
    start_lon=("lon", "first"),
    end_lat=("end_lat", "first"),
    end_lon=("end_lon", "first")
)

# Calculate actual voyage duration
voyages["actual_duration_hours"] = (
    voyages["ata"] - voyages["atd"]
).dt.total_seconds() / 3600

# Remove invalid duration records
voyages = voyages[
    voyages["actual_duration_hours"].notna()
    & (voyages["actual_duration_hours"] > 0)
].copy()

# Save clean reference dataset
voyages.to_csv(OUTPUT_FILE, index=False)

print("AIS VALIDATION VOYAGES PREPARED")
print("Total voyages:", len(voyages))
print("Output:", OUTPUT_FILE)
print("\nVessel type distribution:")
print(voyages["vessel_type"].value_counts())
print("\nDuration statistics:")
print(voyages["actual_duration_hours"].describe())
