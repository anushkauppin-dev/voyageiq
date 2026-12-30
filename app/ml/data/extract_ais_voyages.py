"""
Extract completed port-to-port voyages from the Baltic training AIS dataset.

This follows the original portcalls voyage-detection reference implementation.
It uses complete MMSI groups, not arbitrary chunk boundaries, so a vessel's
observations are never split across separate extraction passes.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import pickle
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from pyproj import Transformer


AIS_DATA_DIR = Path(r"C:\Users\Anushka\VoyageIQ_AIS_Data")
TRAINING_FILE = AIS_DATA_DIR / "training_set.csv"
PORTS_FILE = AIS_DATA_DIR / "ports_dict.pkl"
OUTPUT_FILE = Path(__file__).resolve().parent / "ais_training_voyages.csv"
CHECKPOINT_FILE = OUTPUT_FILE.with_suffix(".checkpoint.json")

SIDE_LENGTH = 10_000
SW_LON, SW_LAT = 8.5, 53.0
NE_LON, NE_LAT = 31.5, 66.8
TIME_LIMIT_HOURS = 2
NOT_AVAILABLE = -1
EARTH_RADIUS_KM = 6371.0
SPEED_KNOTS_PER_MS = 1.943844

REQUIRED_COLUMNS = [
    "timestamp",
    "mmsi",
    "lat",
    "lon",
    "speed",
    "vessel_type",
    "iceclass",
]

OUTPUT_COLUMNS = [
    "mmsi",
    "voyage_id",
    "vessel_type",
    "start_port",
    "end_port",
    "atd",
    "ata",
    "actual_duration_hours",
    "distance_km",
    "avg_speed_knots",
    "start_lat",
    "start_lon",
    "end_lat",
    "end_lon",
    "ais_observation_count",
]


def make_grid() -> tuple[object, np.ndarray, np.ndarray]:
    forward = Transformer.from_crs("EPSG:4326", "EPSG:3067", always_xy=True)
    ne_x, ne_y = forward.transform(NE_LON, NE_LAT)
    sw_x, sw_y = forward.transform(SW_LON, SW_LAT)

    col_count = int((ne_x - sw_x) / SIDE_LENGTH)
    row_count = int((ne_y - sw_y) / SIDE_LENGTH)
    cols = np.linspace(sw_x, ne_x, num=col_count)
    rows = np.linspace(sw_y, ne_y, num=row_count)
    return forward, cols, rows


def map_nodes(
    df: pd.DataFrame,
    forward: object,
    cols: np.ndarray,
    rows: np.ndarray,
) -> np.ndarray:
    lat = pd.to_numeric(df["lat"], errors="coerce").to_numpy(dtype=float)
    lon = pd.to_numeric(df["lon"], errors="coerce").to_numpy(dtype=float)
    x = np.full(len(df), np.nan, dtype=float)
    y = np.full(len(df), np.nan, dtype=float)

    valid_coords = (
        np.isfinite(lat)
        & np.isfinite(lon)
        & (lat >= -90)
        & (lat <= 90)
        & (lon >= -180)
        & (lon <= 180)
    )
    if valid_coords.any():
        projected_x, projected_y = forward.transform(
            lon[valid_coords],
            lat[valid_coords],
        )
        x[valid_coords] = projected_x
        y[valid_coords] = projected_y

    row_idx = np.full(len(df), -1, dtype=np.int64)
    col_idx = np.full(len(df), -1, dtype=np.int64)
    valid_projected = np.isfinite(x) & np.isfinite(y)
    if valid_projected.any():
        row_idx[valid_projected] = np.searchsorted(
            rows, y[valid_projected]
        ) - 1
        col_idx[valid_projected] = np.searchsorted(
            cols, x[valid_projected]
        ) - 1

    valid_grid = (
        valid_projected
        & (row_idx >= 0)
        & (row_idx < len(rows) - 1)
        & (col_idx >= 0)
        & (col_idx < len(cols) - 1)
    )
    nodes = np.full(len(df), -1, dtype=np.int64)
    nodes[valid_grid] = (
        row_idx[valid_grid] * len(rows) + col_idx[valid_grid]
    )
    return nodes


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    dlat = lat2_rad - lat1_rad
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(lat1_rad)
        * math.cos(lat2_rad)
        * math.sin(dlon / 2.0) ** 2
    )
    return EARTH_RADIUS_KM * 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def calculate_voyage_distance(rows: Iterable[dict]) -> float:
    observations = list(rows)
    distance = 0.0
    for previous, current in zip(observations, observations[1:]):
        if (
            math.isfinite(previous["lat"])
            and math.isfinite(previous["lon"])
            and math.isfinite(current["lat"])
            and math.isfinite(current["lon"])
        ):
            distance += haversine_km(
                previous["lat"],
                previous["lon"],
                current["lat"],
                current["lon"],
            )
    return distance


def reset_voyage(voyage_id: int) -> dict:
    return {
        "end_port": NOT_AVAILABLE,
        "start_port": NOT_AVAILABLE,
        "end_lat": NOT_AVAILABLE,
        "end_lon": NOT_AVAILABLE,
        "ata": NOT_AVAILABLE,
        "atd": NOT_AVAILABLE,
        "voyage_id": voyage_id,
        "rows": [],
    }


def process_mmsi(
    mmsi: int,
    observations: pd.DataFrame,
    ports: dict,
    next_voyage_id: int,
) -> tuple[list[dict], int]:
    observations = observations.copy()
    observations["timestamp"] = pd.to_datetime(
        observations["timestamp"],
        errors="coerce",
    )
    observations = observations[
        observations["timestamp"].notna()
        & observations["lat"].notna()
        & observations["lon"].notna()
    ].sort_values(["timestamp"], kind="stable").reset_index(drop=True)

    if observations.empty:
        return [], next_voyage_id

    observations["speed"] = pd.to_numeric(
        observations["speed"],
        errors="coerce",
    )
    observations["lat"] = pd.to_numeric(
        observations["lat"],
        errors="coerce",
    )
    observations["lon"] = pd.to_numeric(
        observations["lon"],
        errors="coerce",
    )

    observations["long_speed"] = (
        observations["speed"].iloc[::-1].rolling(3).mean().iloc[::-1]
    )
    observations["really_long_speed"] = (
        observations["speed"].iloc[::-1].rolling(5).mean().iloc[::-1]
    )

    voyage = reset_voyage(next_voyage_id)
    previous = observations.iloc[0].copy()
    previous["in_port"] = False
    completed: list[dict] = []

    for _, observation in observations.iterrows():
        current = observation.copy()
        current["in_port"] = int(current["node"]) in ports

        ais_fresh = current["timestamp"] <= (
            previous["timestamp"]
            + pd.Timedelta(hours=TIME_LIMIT_HOURS)
        )
        if not ais_fresh:
            voyage = reset_voyage(voyage["voyage_id"])
            previous = current
            continue

        if (
            voyage["atd"] == NOT_AVAILABLE
            and bool(previous["in_port"])
            and not bool(current["in_port"])
            and float(current["long_speed"]) > 0
        ):
            voyage["atd"] = current["timestamp"]
            voyage["start_port"] = ports[int(previous["node"])]

        if voyage["atd"] != NOT_AVAILABLE:
            voyage["rows"].append(
                {
                    "timestamp": current["timestamp"],
                    "lat": float(current["lat"]),
                    "lon": float(current["lon"]),
                    "speed": (
                        float(current["speed"])
                        if pd.notna(current["speed"])
                        else 0.0
                    ),
                    "node": int(current["node"]),
                }
            )

        if (
            voyage["atd"] != NOT_AVAILABLE
            and bool(current["in_port"])
            and ports[int(current["node"])] != voyage["start_port"]
            and float(current["long_speed"]) < 0.1
        ):
            voyage["ata"] = current["timestamp"]
            voyage["end_port"] = ports[int(current["node"])]
            voyage["end_lat"] = float(current["lat"])
            voyage["end_lon"] = float(current["lon"])

            summary = build_voyage_summary(
                mmsi,
                voyage,
                observations,
            )
            if summary is not None:
                completed.append(summary)

            voyage = reset_voyage(voyage["voyage_id"] + 1)
            previous = current
            continue

        if (
            voyage["atd"] != NOT_AVAILABLE
            and bool(current["in_port"])
            and ports[int(current["node"])] == voyage["start_port"]
        ):
            voyage = reset_voyage(voyage["voyage_id"])
            previous = current
            continue

        if (
            voyage["atd"] != NOT_AVAILABLE
            and float(current["really_long_speed"]) < 0.1
        ):
            voyage = reset_voyage(voyage["voyage_id"])

        previous = current

    if completed:
        next_voyage_id = completed[-1]["voyage_id"] + 1
    return completed, next_voyage_id


def build_voyage_summary(
    mmsi: int,
    voyage: dict,
    observations: pd.DataFrame,
) -> dict | None:
    atd = pd.Timestamp(voyage["atd"])
    ata = pd.Timestamp(voyage["ata"])
    duration_hours = (ata - atd).total_seconds() / 3600.0
    if not math.isfinite(duration_hours) or duration_hours <= 0:
        return None

    rows = voyage["rows"]
    if not rows:
        return None

    start_lat = rows[0]["lat"]
    start_lon = rows[0]["lon"]
    end_lat = voyage["end_lat"]
    end_lon = voyage["end_lon"]
    if not all(
        math.isfinite(value)
        for value in (start_lat, start_lon, end_lat, end_lon)
    ):
        return None
    if not (
        -90 <= start_lat <= 90
        and -90 <= end_lat <= 90
        and -180 <= start_lon <= 180
        and -180 <= end_lon <= 180
    ):
        return None

    speeds = [
        float(row["speed"])
        for row in rows
        if math.isfinite(row["speed"])
    ]
    avg_speed_knots = (
        sum(speeds) / len(speeds) * SPEED_KNOTS_PER_MS
        if speeds
        else 0.0
    )

    vessel_types = observations["vessel_type"].dropna()
    vessel_type = (
        str(vessel_types.iloc[0])
        if not vessel_types.empty
        else "UNKNOWN"
    )

    distance_km = calculate_voyage_distance(rows)
    return {
        "mmsi": int(mmsi),
        "voyage_id": int(voyage["voyage_id"]),
        "vessel_type": vessel_type,
        "start_port": voyage["start_port"],
        "end_port": voyage["end_port"],
        "atd": atd.isoformat(sep=" "),
        "ata": ata.isoformat(sep=" "),
        "actual_duration_hours": duration_hours,
        "distance_km": distance_km,
        "avg_speed_knots": avg_speed_knots,
        "start_lat": start_lat,
        "start_lon": start_lon,
        "end_lat": end_lat,
        "end_lon": end_lon,
        "ais_observation_count": len(rows),
    }


def load_checkpoint() -> int | None:
    if not CHECKPOINT_FILE.exists():
        return None
    try:
        data = json.loads(CHECKPOINT_FILE.read_text(encoding="utf-8"))
        return int(data["last_mmsi"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


def save_checkpoint(last_mmsi: int, processed_mmsi: int) -> None:
    CHECKPOINT_FILE.write_text(
        json.dumps(
            {
                "last_mmsi": int(last_mmsi),
                "processed_mmsi": int(processed_mmsi),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def validate_output(output_file: Path) -> pd.DataFrame:
    voyages = pd.read_csv(output_file)
    if voyages.empty:
        return voyages

    valid = (
        voyages["mmsi"].notna()
        & voyages["voyage_id"].notna()
        & voyages["actual_duration_hours"].notna()
        & (voyages["actual_duration_hours"] > 0)
        & voyages["distance_km"].notna()
        & (voyages["distance_km"] >= 0)
        & voyages["start_lat"].between(-90, 90)
        & voyages["end_lat"].between(-90, 90)
        & voyages["start_lon"].between(-180, 180)
        & voyages["end_lon"].between(-180, 180)
    )
    return voyages.loc[valid].copy()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract completed AIS voyages from training_set.csv"
    )
    parser.add_argument("--chunksize", type=int, default=250_000)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Append after the MMSI recorded in the checkpoint.",
    )
    parser.add_argument(
        "--limit-chunks",
        type=int,
        default=None,
        help="Process only this many CSV chunks (for testing).",
    )
    args = parser.parse_args()

    if not TRAINING_FILE.exists():
        raise FileNotFoundError(f"Missing training dataset: {TRAINING_FILE}")
    if not PORTS_FILE.exists():
        raise FileNotFoundError(f"Missing ports dictionary: {PORTS_FILE}")

    with PORTS_FILE.open("rb") as file:
        ports = pickle.load(file)
    if not isinstance(ports, dict) or not ports:
        raise ValueError("ports_dict.pkl is empty or has an invalid format")

    forward, cols, rows = make_grid()
    print(
        f"Grid: {len(cols)} columns x {len(rows)} rows "
        f"with 10 km cells",
        flush=True,
    )
    print(f"Loaded {len(ports)} mapped port grid nodes", flush=True)

    resume_mmsi = load_checkpoint() if args.resume else None
    if args.resume and resume_mmsi is None:
        raise RuntimeError(
            "Resume requested but no usable checkpoint was found"
        )

    mode = "a" if resume_mmsi is not None else "w"
    if mode == "w":
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        if CHECKPOINT_FILE.exists():
            CHECKPOINT_FILE.unlink()

    carry: pd.DataFrame | None = None
    processed_mmsi = 0
    processed_rows = 0
    completed_count = 0
    next_voyage_id = 0

    try:
        with OUTPUT_FILE.open(mode, newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=OUTPUT_COLUMNS,
                extrasaction="ignore",
            )
            if mode == "w":
                writer.writeheader()

            def process_complete_groups(df: pd.DataFrame) -> None:
                nonlocal completed_count, next_voyage_id
                nonlocal processed_mmsi

                for mmsi, group in df.groupby("mmsi", sort=False):
                    mmsi_int = int(mmsi)
                    if resume_mmsi is not None and mmsi_int <= resume_mmsi:
                        continue

                    summaries, next_voyage_id = process_mmsi(
                        mmsi_int,
                        group,
                        ports,
                        next_voyage_id,
                    )
                    for summary in summaries:
                        writer.writerow(summary)
                    if summaries:
                        output.flush()

                    completed_count += len(summaries)
                    processed_mmsi += 1
                    save_checkpoint(mmsi_int, processed_mmsi)

            for chunk_index, chunk in enumerate(
                pd.read_csv(
                    TRAINING_FILE,
                    chunksize=args.chunksize,
                    usecols=["timestamp", "mmsi", "lat", "lon", "speed",
                             "vessel_type", "iceclass"],
                ),
                start=1,
            ):
                if args.limit_chunks is not None and chunk_index > args.limit_chunks:
                    break

                chunk["mmsi"] = pd.to_numeric(
                    chunk["mmsi"],
                    errors="coerce",
                )
                chunk = chunk.dropna(subset=["mmsi"]).copy()
                chunk["mmsi"] = chunk["mmsi"].astype("int64")
                processed_rows += len(chunk)

                chunk["node"] = map_nodes(
                    chunk,
                    forward,
                    cols,
                    rows,
                )

                combined = (
                    pd.concat([carry, chunk], ignore_index=True)
                    if carry is not None
                    else chunk
                )
                if combined.empty:
                    continue

                last_mmsi = int(combined["mmsi"].max())
                complete = combined[
                    combined["mmsi"] < last_mmsi
                ].copy()
                carry = combined[
                    combined["mmsi"] == last_mmsi
                ].copy()

                process_complete_groups(complete)

                if chunk_index % 10 == 0:
                    print(
                        f"Chunk {chunk_index}: "
                        f"{processed_rows:,} observations read, "
                        f"{completed_count:,} completed voyages saved",
                        flush=True,
                    )

            if carry is not None and not carry.empty:
                process_complete_groups(carry)

    except Exception as exc:
        print(
            f"ERROR during extraction after {completed_count:,} voyages: "
            f"{exc}",
            file=sys.stderr,
            flush=True,
        )
        print(
            f"Partial output retained at {OUTPUT_FILE}",
            file=sys.stderr,
            flush=True,
        )
        return 1

    if CHECKPOINT_FILE.exists():
        CHECKPOINT_FILE.unlink()

    print(
        f"Extraction complete: {processed_rows:,} observations read",
        flush=True,
    )
    print(
        f"Completed voyages written: {completed_count:,}",
        flush=True,
    )
    print(f"Output: {OUTPUT_FILE}", flush=True)

    valid = validate_output(OUTPUT_FILE)
    print(f"Validated voyages: {len(valid):,}", flush=True)
    if valid.empty:
        print("Vessel-type distribution: none")
        return 0

    print("Vessel-type distribution:")
    print(valid["vessel_type"].value_counts().to_string())
    print("Duration range (hours):")
    print(
        valid["actual_duration_hours"].describe(
            percentiles=[0.5, 0.9, 0.99]
        ).to_string()
    )
    print("Distance range (km):")
    print(
        valid["distance_km"].describe(
            percentiles=[0.5, 0.9, 0.99]
        ).to_string()
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
