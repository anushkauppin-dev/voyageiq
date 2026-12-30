
import json
from urllib.parse import urlencode
from urllib.request import urlopen


# 1. Fetch marine conditions
def fetch_marine_conditions(latitude, longitude):

    url = "https://marine-api.open-meteo.com/v1/marine"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "wave_height,"
            "wave_direction,"
            "wave_period,"
            "ocean_current_velocity,"
            "ocean_current_direction,"
            "sea_surface_temperature"
        ),
        "cell_selection": "sea",
        "timezone": "UTC",
    }

    request_url = url + "?" + urlencode(params)

    with urlopen(request_url, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    return data


# 2. Fetch wind conditions
def fetch_wind_conditions(latitude, longitude):

    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "wind_speed_10m,wind_direction_10m",
        "wind_speed_unit": "ms",
        "timezone": "UTC",
    }

    request_url = url + "?" + urlencode(params)

    with urlopen(request_url, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))

    return data


# 3. Test both APIs
if __name__ == "__main__":

    # Midpoint of first route segment
    latitude = 31.00855
    longitude = 32.311

    marine_data = fetch_marine_conditions(latitude, longitude)

    print("\nVOYAGEIQ MARINE WEATHER TEST")
    print("---------------------------")
    print(json.dumps(
        marine_data.get("current", {}),
        indent=4
    ))

    wind_data = fetch_wind_conditions(latitude, longitude)

    print("\nVOYAGEIQ WIND WEATHER TEST")
    print("--------------------------")
    print(json.dumps(
        wind_data.get("current", {}),
        indent=4
    ))
