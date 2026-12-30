"""Build the frontend's global port search index from the World Port Index.

Frontend build tooling only. It reads the backend's water-polygon cache
(data/cache/water_polygons.parquet) read-only and never imports or changes
backend modules.

Steps:
  1. Read every World Port Index entry that has coordinates.
  2. Measure each entry's distance to the nearest OSM water polygon, the same
     dataset the routing backend uses for snapping. Entries farther than
     MAX_WATER_KM are dropped as inland (river or lake ports with no sea
     access in the water dataset, or bad coordinates).
  3. Write a compact JSON file that the frontend lazy-loads.

The distance check is only a search filter. The backend still does its own
water snapping and connectivity validation on whatever coordinates are sent.

Usage (from the repository root, Windows CMD):
  .venv\\Scripts\\python.exe frontend\\scripts\\build_port_index.py ^
      path\\to\\UpdatedPub150.csv

Source: World Port Index (Pub 150), published by the US National
Geospatial-Intelligence Agency (NGA), https://msi.nga.mil/Publications/WPI
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from shapely.ops import nearest_points

REPO_ROOT = Path(__file__).resolve().parents[2]
WATER_PARQUET = REPO_ROOT / "data" / "cache" / "water_polygons.parquet"
OUT_PATH = REPO_ROOT / "frontend" / "src" / "data" / "ports.generated.json"

MAX_WATER_KM = float(__import__("os").environ.get("PORT_INDEX_MAX_WATER_KM", "40"))
LOCODE_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}$")


def clean_locode(raw: str) -> str:
    """Return the UN/LOCODE as five characters, or "" when missing or partial."""
    code = raw.replace(" ", "").upper()
    return code if LOCODE_RE.match(code) else ""


def country_keys(entries: list[dict]) -> dict[str, str]:
    """Map each country name to its two-letter code, so "Rotterdam NL" matches.

    The World Port Index gives country names only, so the code is taken from the
    most common UN/LOCODE prefix of that country's ports. A country with no code,
    or whose code is already used, is keyed by its name.
    """
    prefixes: defaultdict[str, Counter] = defaultdict(Counter)
    for e in entries:
        counter = prefixes[e["country"]]
        if e["locode"]:
            counter[e["locode"][:2]] += 1
    keys: dict[str, str] = {}
    used: set[str] = set()
    ranked = sorted(prefixes.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    for country, counter in ranked:
        code = counter.most_common(1)[0][0] if counter else ""
        keys[country] = code if code and code not in used else country
        used.add(keys[country])
    return keys


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def main(ports_csv: str) -> None:
    candidates: list[dict] = []
    with open(ports_csv, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            name = row["Main Port Name"].strip()
            try:
                lat, lon = float(row["Latitude"]), float(row["Longitude"])
            except ValueError:
                continue
            if not name or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            candidates.append(
                {
                    "name": name,
                    "alt": row["Alternate Port Name"].strip(),
                    "country": row["Country Code"].strip(),  # holds the country name
                    "locode": clean_locode(row["UN/LOCODE"]),
                    "lat": round(lat, 4),
                    "lon": round(lon, 4),
                }
            )

    keys = country_keys(candidates)
    print(f"World Port Index entries with coordinates: {len(candidates)}")

    water = gpd.read_parquet(WATER_PARQUET).geometry.values
    tree = shapely.STRtree(water)
    pts = shapely.points([c["lon"] for c in candidates], [c["lat"] for c in candidates])
    idx = tree.query_nearest(pts, all_matches=False, return_distance=False)
    # idx is (2, n): [input index, tree index]
    nearest_geom = np.empty(len(candidates), dtype=object)
    nearest_geom[idx[0]] = water[idx[1]]

    kept: list[list] = []
    dropped = 0
    for i, c in enumerate(candidates):
        geom = nearest_geom[i]
        p = pts[i]
        if geom is None:
            dropped += 1
            continue
        if geom.covers(p):
            km = 0.0
        else:
            q = nearest_points(p, geom)[1]
            km = haversine_km(c["lat"], c["lon"], q.y, q.x)
        if km > MAX_WATER_KM:
            dropped += 1
            continue
        kept.append([c["name"], c["alt"], keys[c["country"]], "", c["lat"], c["lon"], c["locode"], round(km, 1)])

    kept.sort(key=lambda r: (r[2], r[0]))
    used_cc = sorted({r[2] for r in kept})
    names = {key: country for country, key in keys.items()}
    out = {
        "source": "World Port Index (NGA Pub 150); water-distance filter from OSM water polygons",
        "maxWaterKm": MAX_WATER_KM,
        "fields": ["name", "altName", "countryCode", "subdivision", "lat", "lon", "locode", "waterKm"],
        "countries": {cc: names[cc] for cc in used_cc},
        "ports": kept,
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Kept {len(kept)} ports, dropped {dropped} inland/unmatched -> {OUT_PATH} ({OUT_PATH.stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
