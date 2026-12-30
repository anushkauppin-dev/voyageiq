
import csv
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from app.ml.data.weather_fetcher import (
    fetch_marine_conditions,
    fetch_wind_conditions,
)


def load_route_features(
    input_path="app/ml/data/route_features.csv"
):
    path = Path(input_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    with path.open("r", newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        features = list(reader)

    if not features:
        raise ValueError("Route features CSV is empty")

    print(f"Loaded {len(features)} route segments")
    return features


def fetch_multiple_locations(url, segments, timeout=60):

    latitudes = ",".join(
        str(float(s["midpoint_lat"])) for s in segments
    )

    longitudes = ",".join(
        str(float(s["midpoint_lon"])) for s in segments
    )

    params = {
        "latitude": latitudes,
        "longitude": longitudes,
        "timezone": "UTC",
    }

    if "marine-api" in url:
        params.update({
            "current": (
                "wave_height,wave_direction,wave_period,"
                "ocean_current_velocity,ocean_current_direction,"
                "sea_surface_temperature"
            ),
            "cell_selection": "sea",
        })
    else:
        params.update({
            "current": "wind_speed_10m,wind_direction_10m",
            "wind_speed_unit": "ms",
        })

    request_url = url + "?" + urlencode(params)

    with urlopen(request_url, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))

    if isinstance(data, dict):
        data = [data]

    if len(data) != len(segments):
        raise ValueError(
            "API response count does not match requested locations"
        )

    return data


def build_environmental_dataset(route_features):

    marine_url = "https://marine-api.open-meteo.com/v1/marine"
    wind_url = "https://api.open-meteo.com/v1/forecast"

    environmental_records = []
    batch_size = 20

    total = len(route_features)

    for start in range(0, total, batch_size):

        batch = route_features[start:start + batch_size]

        print(
            f"\nFetching segments {start + 1} "
            f"to {start + len(batch)} of {total}"
        )

        marine_results = fetch_multiple_locations(
            marine_url, batch
        )

        wind_results = fetch_multiple_locations(
            wind_url, batch
        )

        for segment, marine, wind in zip(
            batch, marine_results, wind_results
        ):
            environmental_records.append(
                make_environmental_record(segment, marine, wind)
            )

    return environmental_records


def make_environmental_record(segment, marine, wind):
    """
    Combine one route segment with its marine and wind API results.
    `marine` or `wind` may be None (data unavailable): the fields are then None.
    """

    marine_current = (marine or {}).get("current", {})
    wind_current = (wind or {}).get("current", {})

    # Open-Meteo reports ocean current in km/h unless asked otherwise; VoyageIQ uses m/s.
    current_velocity = marine_current.get("ocean_current_velocity")
    if current_velocity is not None and ((marine or {}).get("current_units") or {}).get("ocean_current_velocity") == "km/h":
        current_velocity = current_velocity / 3.6

    return {
        **segment,

        "marine_time": marine_current.get("time"),
        "wave_height": marine_current.get("wave_height"),
        "wave_direction": marine_current.get("wave_direction"),
        "wave_period": marine_current.get("wave_period"),

        "ocean_current_velocity": current_velocity,

        "ocean_current_direction":
            marine_current.get("ocean_current_direction"),

        "sea_surface_temperature":
            marine_current.get("sea_surface_temperature"),

        "wind_time": wind_current.get("time"),
        "wind_speed_10m":
            wind_current.get("wind_speed_10m"),

        "wind_direction_10m":
            wind_current.get("wind_direction_10m"),
    }


def save_environmental_dataset(
    records,
    output_path="app/ml/data/environmental_route_features.csv"
):

    if not records:
        raise ValueError("No environmental records to save")

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = list(records[0].keys())

    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)

    print(f"\nSaved {len(records)} records to {path}")


if __name__ == "__main__":

    route_features = load_route_features()

    environmental_records = build_environmental_dataset(
        route_features
    )

    save_environmental_dataset(environmental_records)

    print("\nVOYAGEIQ ENVIRONMENTAL DATASET COMPLETE")
    print("---------------------------------------")
    print("Total segments:", len(environmental_records))
    print("First record:")
    print(environmental_records[0])
