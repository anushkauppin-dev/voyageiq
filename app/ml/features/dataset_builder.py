
import csv
from pathlib import Path
from typing import List, Dict


def save_features_to_csv(
    features: List[Dict],
    output_path: str = "app/ml/data/route_features.csv",
):
    if not features:
        raise ValueError("Features list cannot be empty")

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = list(features[0].keys())

    with path.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(features)

    print(f"Saved {len(features)} feature records to {path}")


if __name__ == "__main__":
    print("Dataset builder module is ready.")
