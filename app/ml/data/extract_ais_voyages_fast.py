"""
Fast, resumable extraction of completed port-to-port AIS voyages.

This is an optimized re-implementation of extract_ais_voyages.py. The voyage
detection rules are the same, step for step:

  * departure: previous observation in a mapped port, current one outside it,
    and the forward 3-observation mean speed > 0
  * arrival: in a mapped port different from the start port and the forward
    3-observation mean speed < 0.1 (m/s)
  * a gap of more than 2 hours between observations discards the voyage
  * returning to the start port discards the voyage
  * a forward 5-observation mean speed < 0.1 during a voyage discards it

The grid, node mapping and Haversine formula are imported from the original
script, so both scripts use exactly the same definitions. The speed-up comes
from running the same per-observation rules over plain Python/NumPy values
instead of pandas Series objects.

Safety:
  * the original output CSV and checkpoint are never opened for writing
  * a new run refuses to start if its output or checkpoint already exists
  * every vessel's voyages are flushed and fsync'ed before the checkpoint is
    replaced atomically (write temp file, then os.replace)
  * --resume truncates the output back to the byte length recorded in the
    checkpoint, so voyages from a vessel that was interrupted half-way are
    removed before that vessel is processed again

Run from the project root, for example:
    .venv\\Scripts\\python.exe app\\ml\\data\\extract_ais_voyages_fast.py --max-vessels 580
    .venv\\Scripts\\python.exe app\\ml\\data\\extract_ais_voyages_fast.py --resume
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Same definitions as the original extractor (imported, not copied).
from app.ml.data.extract_ais_voyages import (  # noqa: E402
    CHECKPOINT_FILE as ORIGINAL_CHECKPOINT_FILE,
    OUTPUT_COLUMNS,
    OUTPUT_FILE as ORIGINAL_OUTPUT_FILE,
    PORTS_FILE,
    SPEED_KNOTS_PER_MS,
    TIME_LIMIT_HOURS,
    TRAINING_FILE,
    haversine_km,
    make_grid,
    map_nodes,
)

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "ais_training_voyages_fast.csv"
READ_COLUMNS = ["timestamp", "mmsi", "lat", "lon", "speed", "vessel_type"]


# ---------------------------------------------------------------------------
# Per-vessel voyage detection
# ---------------------------------------------------------------------------

def forward_rolling_mean(speed: np.ndarray, window: int) -> np.ndarray:
    """Mean of the current and next (window - 1) observations.

    Uses the same pandas call as the original so the floating-point results
    (including NaN at the end of a track) are identical.
    """
    series = pd.Series(speed)
    return series.iloc[::-1].rolling(window).mean().iloc[::-1].to_numpy()


def process_vessel(
    mmsi: int,
    timestamps: np.ndarray,      # datetime64 array (NaT allowed)
    lat: np.ndarray,
    lon: np.ndarray,
    speed: np.ndarray,
    node: np.ndarray,
    vessel_type: np.ndarray,     # object array
    ports: dict,
    next_voyage_id: int,
) -> tuple[list[dict], int]:
    """Detect completed voyages for one vessel. Mirrors process_mmsi()."""
    valid = ~np.isnat(timestamps) & ~np.isnan(lat) & ~np.isnan(lon)
    if not valid.any():
        return [], next_voyage_id

    # Stable sort by time, as the original's sort_values(kind="stable").
    idx = np.flatnonzero(valid)
    order = idx[np.argsort(timestamps[idx], kind="stable")]
    ts = timestamps[order]
    lat = lat[order]
    lon = lon[order]
    speed = speed[order]
    node = node[order]
    vessel_type = vessel_type[order]

    long_speed = forward_rolling_mean(speed, 3).tolist()
    really_long_speed = forward_rolling_mean(speed, 5).tolist()

    unit = np.datetime_data(ts.dtype)[0]
    ticks_per_second = int(np.timedelta64(1, "s") / np.timedelta64(1, unit))
    t = ts.view("int64").tolist()
    gap_limit = TIME_LIMIT_HOURS * 3600 * ticks_per_second

    node_list = node.tolist()
    in_port = [n in ports for n in node_list]

    types = pd.Series(vessel_type).dropna()
    vtype = str(types.iloc[0]) if not types.empty else "UNKNOWN"

    completed: list[dict] = []
    voyage_id = next_voyage_id
    atd = -1                 # index of departure observation, -1 = no voyage
    start_port = None
    prev_in_port = False     # original sets previous["in_port"] = False first
    prev_t = t[0]

    for i in range(len(t)):
        cur_in_port = in_port[i]
        cur_t = t[i]

        if not cur_t <= prev_t + gap_limit:          # AIS gap > 2 h
            atd = -1
            prev_in_port, prev_t = cur_in_port, cur_t
            continue

        if (
            atd < 0
            and prev_in_port
            and not cur_in_port
            and long_speed[i] > 0
        ):
            atd = i
            start_port = ports[node_list[i - 1]]

        if atd >= 0:
            if (
                cur_in_port
                and ports[node_list[i]] != start_port
                and long_speed[i] < 0.1
            ):
                summary = build_summary(
                    mmsi, voyage_id, vtype, start_port,
                    ports[node_list[i]], atd, i,
                    ts, t, ticks_per_second, lat, lon, speed,
                )
                if summary is not None:
                    completed.append(summary)
                voyage_id += 1
                atd = -1
                prev_in_port, prev_t = cur_in_port, cur_t
                continue

            if cur_in_port and ports[node_list[i]] == start_port:
                atd = -1
                prev_in_port, prev_t = cur_in_port, cur_t
                continue

            if really_long_speed[i] < 0.1:
                atd = -1

        prev_in_port, prev_t = cur_in_port, cur_t

    # Same rule as the original: the next vessel continues from the last
    # *completed* voyage id.
    if completed:
        next_voyage_id = completed[-1]["voyage_id"] + 1
    return completed, next_voyage_id


def build_summary(
    mmsi, voyage_id, vtype, start_port, end_port, a, b,
    ts, t, ticks_per_second, lat, lon, speed,
) -> dict | None:
    """Mirrors build_voyage_summary(); the voyage covers observations a..b."""
    duration_hours = ((t[b] - t[a]) / ticks_per_second) / 3600.0
    if not math.isfinite(duration_hours) or duration_hours <= 0:
        return None

    start_lat, start_lon = float(lat[a]), float(lon[a])
    end_lat, end_lon = float(lat[b]), float(lon[b])
    if not all(math.isfinite(v) for v in (start_lat, start_lon, end_lat, end_lon)):
        return None
    if not (
        -90 <= start_lat <= 90 and -90 <= end_lat <= 90
        and -180 <= start_lon <= 180 and -180 <= end_lon <= 180
    ):
        return None

    seg_lat = lat[a:b + 1].tolist()
    seg_lon = lon[a:b + 1].tolist()

    # Missing speed counts as 0.0, as in the original. Built-in sum() is
    # used on purpose so the rounding behaviour is identical.
    speeds = [0.0 if math.isnan(s) else s for s in speed[a:b + 1].tolist()]
    avg_speed_knots = sum(speeds) / len(speeds) * SPEED_KNOTS_PER_MS

    distance_km = 0.0
    for j in range(len(seg_lat) - 1):
        distance_km += haversine_km(
            seg_lat[j], seg_lon[j], seg_lat[j + 1], seg_lon[j + 1]
        )

    return {
        "mmsi": int(mmsi),
        "voyage_id": int(voyage_id),
        "vessel_type": vtype,
        "start_port": start_port,
        "end_port": end_port,
        "atd": pd.Timestamp(ts[a]).isoformat(sep=" "),
        "ata": pd.Timestamp(ts[b]).isoformat(sep=" "),
        "actual_duration_hours": duration_hours,
        "distance_km": distance_km,
        "avg_speed_knots": avg_speed_knots,
        "start_lat": start_lat,
        "start_lon": start_lon,
        "end_lat": end_lat,
        "end_lon": end_lon,
        "ais_observation_count": b - a + 1,
    }


# ---------------------------------------------------------------------------
# Safe output and checkpoint handling
# ---------------------------------------------------------------------------

def source_fingerprint() -> dict:
    stat = TRAINING_FILE.stat()
    return {"source_size": stat.st_size, "source_mtime_ns": stat.st_mtime_ns}


def write_checkpoint(path: Path, state: dict) -> None:
    """Atomic replace: a crash leaves either the old or the new checkpoint."""
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(state, file, indent=2)
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, path)


def read_checkpoint(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def guard_paths(output: Path, checkpoint: Path) -> None:
    protected = {ORIGINAL_OUTPUT_FILE.resolve(), ORIGINAL_CHECKPOINT_FILE.resolve()}
    for path in (output, checkpoint):
        if path.resolve() in protected:
            raise SystemExit(
                f"Refusing to write to {path}: it belongs to the original "
                f"extraction and must not be modified."
            )


# ---------------------------------------------------------------------------
# Main extraction loop
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--chunksize", type=int, default=250_000)
    parser.add_argument("--resume", action="store_true",
                        help="Continue from the checkpoint next to --output.")
    parser.add_argument("--max-vessels", type=int, default=None,
                        help="Stop after this many vessels in total "
                             "(counted from the start of the file).")
    args = parser.parse_args()

    output: Path = args.output.resolve()
    checkpoint = output.with_suffix(".checkpoint.json")
    guard_paths(output, checkpoint)

    with PORTS_FILE.open("rb") as file:
        ports = pickle.load(file)
    if not isinstance(ports, dict) or not ports:
        raise SystemExit("ports_dict.pkl is empty or has an invalid format")

    fingerprint = source_fingerprint()

    if args.resume:
        if not checkpoint.exists() or not output.exists():
            raise SystemExit("--resume needs both the output CSV and its checkpoint.")
        state = read_checkpoint(checkpoint)
        if state.get("complete"):
            print("Checkpoint says the extraction is already complete.")
            return 0
        for key, value in fingerprint.items():
            if state.get(key) != value:
                raise SystemExit(
                    "training_set.csv has changed since this extraction "
                    "started; refusing to resume."
                )
        size = output.stat().st_size
        if size < state["output_bytes"]:
            raise SystemExit(
                f"Output is shorter ({size} bytes) than the checkpoint "
                f"records ({state['output_bytes']} bytes); refusing to resume."
            )
        if size > state["output_bytes"]:
            with output.open("r+b") as file:
                file.truncate(state["output_bytes"])
            print(f"Removed {size - state['output_bytes']} bytes written after "
                  f"the last checkpoint (an interrupted vessel).")
    else:
        if output.exists() or checkpoint.exists():
            raise SystemExit(
                f"{output.name} or its checkpoint already exists. Use --resume "
                f"to continue it, or move/delete it yourself to start again."
            )
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", newline="", encoding="utf-8") as file:
            csv.DictWriter(file, fieldnames=OUTPUT_COLUMNS).writeheader()
            file.flush()
            os.fsync(file.fileno())
        state = {
            "last_mmsi": None,
            "processed_mmsi": 0,
            "voyages_written": 0,
            "next_voyage_id": 0,
            "output_bytes": output.stat().st_size,
            "source_rows_read": 0,
            "complete": False,
            **fingerprint,
        }
        write_checkpoint(checkpoint, state)

    resume_mmsi = state["last_mmsi"]
    forward, cols, rows = make_grid()
    started = time.perf_counter()
    stop = False

    with output.open("a", newline="", encoding="utf-8") as out_file:
        writer = csv.DictWriter(out_file, fieldnames=OUTPUT_COLUMNS,
                                extrasaction="ignore")

        def run_vessel(mmsi: int, data: dict, lo: int, hi: int) -> None:
            nonlocal stop
            summaries, state["next_voyage_id"] = process_vessel(
                mmsi,
                data["timestamp"][lo:hi], data["lat"][lo:hi],
                data["lon"][lo:hi], data["speed"][lo:hi],
                data["node"][lo:hi], data["vessel_type"][lo:hi],
                ports, state["next_voyage_id"],
            )
            writer.writerows(summaries)
            out_file.flush()
            os.fsync(out_file.fileno())
            state["processed_mmsi"] += 1
            state["voyages_written"] += len(summaries)
            state["last_mmsi"] = mmsi
            state["output_bytes"] = os.fstat(out_file.fileno()).st_size
            write_checkpoint(checkpoint, state)
            if args.max_vessels is not None and state["processed_mmsi"] >= args.max_vessels:
                stop = True

        def run_groups(data: dict) -> None:
            m = data["mmsi"]
            starts = np.r_[0, np.flatnonzero(m[1:] != m[:-1]) + 1]
            ends = np.r_[starts[1:], len(m)]
            for lo, hi in zip(starts.tolist(), ends.tolist()):
                mmsi = int(m[lo])
                if resume_mmsi is not None and mmsi <= resume_mmsi:
                    continue
                run_vessel(mmsi, data, lo, hi)
                if stop:
                    return

        carry: dict | None = None
        previous_max = None
        rows_read = 0

        reader = pd.read_csv(TRAINING_FILE, chunksize=args.chunksize,
                             usecols=READ_COLUMNS)
        for chunk_index, chunk in enumerate(reader, start=1):
            chunk["mmsi"] = pd.to_numeric(chunk["mmsi"], errors="coerce")
            chunk = chunk.dropna(subset=["mmsi"])
            rows_read += len(chunk)
            for column in ("lat", "lon", "speed"):
                if not pd.api.types.is_float_dtype(chunk[column]):
                    chunk[column] = pd.to_numeric(chunk[column], errors="coerce")

            m = chunk["mmsi"].to_numpy(dtype="int64")
            # The vessel grouping below is only correct for a source sorted
            # by MMSI. Verify that instead of assuming it.
            if len(m) and (np.any(m[1:] < m[:-1])
                           or (previous_max is not None and m[0] < previous_max)):
                raise SystemExit(
                    f"Source is not sorted by MMSI in chunk {chunk_index}; "
                    f"stopping without processing further vessels."
                )
            if len(m):
                previous_max = int(m[-1])
            if resume_mmsi is not None and len(m) and m[-1] < resume_mmsi:
                continue   # every vessel here was finished in an earlier run

            data = {
                "mmsi": m,
                "timestamp": pd.to_datetime(chunk["timestamp"], errors="coerce").to_numpy(),
                "lat": chunk["lat"].to_numpy(dtype=float),
                "lon": chunk["lon"].to_numpy(dtype=float),
                "speed": chunk["speed"].to_numpy(dtype=float),
                "node": map_nodes(chunk, forward, cols, rows),
                "vessel_type": chunk["vessel_type"].to_numpy(dtype=object),
            }
            if carry is not None:
                data = {k: np.concatenate([carry[k], data[k]]) for k in data}
            if not len(data["mmsi"]):
                continue

            # The last vessel may continue into the next chunk: hold it back.
            last = data["mmsi"][-1]
            cut = int(np.searchsorted(data["mmsi"], last, side="left"))
            carry = {k: v[cut:] for k, v in data.items()}
            run_groups({k: v[:cut] for k, v in data.items()})
            if stop:
                break

            if chunk_index % 10 == 0:
                print(f"Chunk {chunk_index}: {state['processed_mmsi']} vessels, "
                      f"{state['voyages_written']:,} voyages, "
                      f"{time.perf_counter() - started:.0f}s", flush=True)

        if not stop and carry is not None and len(carry["mmsi"]):
            run_groups(carry)   # the final vessel of the file is complete here

        if not stop:
            state["complete"] = True
            state["source_rows_read"] = rows_read
            write_checkpoint(checkpoint, state)

    elapsed = time.perf_counter() - started
    print(f"{'Complete' if state['complete'] else 'Stopped (partial)'}: "
          f"{state['processed_mmsi']} vessels, {state['voyages_written']:,} "
          f"voyages, last MMSI {state['last_mmsi']}, {elapsed:.1f}s")
    print(f"Output: {output}")
    print(f"Checkpoint: {checkpoint}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
