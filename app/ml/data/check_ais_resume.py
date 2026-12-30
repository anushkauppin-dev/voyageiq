
import json
import pandas as pd
from pathlib import Path

base = Path(__file__).resolve().parent
ais_dir = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data")

csv_file = base / "ais_training_voyages.csv"
checkpoint_file = base / "ais_training_voyages.checkpoint.json"
training_file = ais_dir / "training_set.csv"

# Check saved output
df = pd.read_csv(csv_file)
checkpoint = json.loads(checkpoint_file.read_text())

print("\n--- EXISTING OUTPUT ---")
print("Voyages:", len(df))
print("Unique MMSIs:", df["mmsi"].nunique())
print("Maximum MMSI:", df["mmsi"].max())
print("Duplicate voyage IDs:",
      df.duplicated(["mmsi", "voyage_id"]).sum())
print("Checkpoint:", checkpoint)

# Check whether source AIS data is sorted by MMSI
print("\n--- CHECKING SOURCE ORDER ---")

previous_mmsi = None
out_of_order = 0
rows_checked = 0

for chunk in pd.read_csv(
    training_file,
    usecols=["mmsi"],
    chunksize=500_000
):
    values = pd.to_numeric(
        chunk["mmsi"], errors="coerce"
    ).dropna()

    if values.empty:
        continue

    if previous_mmsi is not None:
        if values.iloc[0] < previous_mmsi:
            out_of_order += 1

    out_of_order += int(
        (values.diff().dropna() < 0).sum()
    )

    previous_mmsi = values.iloc[-1]
    rows_checked += len(values)

print("Rows checked:", f"{rows_checked:,}")
print("MMSI order violations:", out_of_order)

if out_of_order == 0:
    print("RESULT: Source is sorted by MMSI.")
else:
    print("RESULT: Source is NOT sorted by MMSI.")
