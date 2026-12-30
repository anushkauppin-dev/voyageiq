"""Signatures that tie a phase-2 analysis request to a route returned by phase 1.

POST /route/plan signs every route it returns (voyage id, exact coordinates and
distance). POST /route/analysis only accepts a route whose signature matches, so it
never processes a route this server did not produce, an altered route, or a route
paired with another route's voyage id. It never generates a route itself.

The key is an HMAC key held only by the server: VOYAGEIQ_ROUTE_SIGNING_KEY when set
(keeps signatures valid across restarts), otherwise a random key per server process
(signatures from before a restart are then rejected and the route must be re-planned).
"""

import hashlib
import hmac
import json
import os
import secrets
from typing import Iterable, Sequence

SIGNATURE_VERSION = "v1"

_env_key = os.environ.get("VOYAGEIQ_ROUTE_SIGNING_KEY")
_KEY = _env_key.encode("utf-8") if _env_key else secrets.token_bytes(32)


def _canonical(voyage_id: str, coordinates: Iterable[Sequence[float]], total_distance_km: float) -> bytes:
    coords = [[round(float(lon), 6), round(float(lat), 6)] for lon, lat in coordinates]
    payload = {
        "v": SIGNATURE_VERSION,
        "voyage_id": str(voyage_id),
        "coordinates": coords,
        "total_distance_km": round(float(total_distance_km), 3),
    }
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def sign_route(voyage_id: str, coordinates: Iterable[Sequence[float]], total_distance_km: float) -> str:
    digest = hmac.new(_KEY, _canonical(voyage_id, coordinates, total_distance_km), hashlib.sha256).hexdigest()
    return f"{SIGNATURE_VERSION}.{digest}"


def verify_route(signature: str, voyage_id: str, coordinates: Iterable[Sequence[float]], total_distance_km: float) -> bool:
    expected = sign_route(voyage_id, coordinates, total_distance_km)
    # Compared as bytes: compare_digest raises TypeError on non-ASCII text.
    return hmac.compare_digest(str(signature or "").encode("utf-8", "replace"), expected.encode("ascii"))
