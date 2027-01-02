"""Shared HTTP client for external data providers.

`urlopen(url, timeout)` has the contract of urllib.request.urlopen as the weather code uses it
(readable response; HTTPError, URLError or TimeoutError on failure), on top of one pooled client:
connections are kept open and reused, the timeout covers the whole request instead of each
socket operation, and the size of an answer is limited.
"""

from __future__ import annotations

import io
import threading
import time
from urllib.error import HTTPError, URLError

import httpx

MAX_RESPONSE_BYTES = 10 * 1024 * 1024
LIMITS = httpx.Limits(max_connections=10, max_keepalive_connections=5, keepalive_expiry=30.0)

_lock = threading.Lock()
_client: httpx.Client | None = None


def _get_client() -> httpx.Client:
    global _client
    with _lock:
        if _client is None or _client.is_closed:
            _client = httpx.Client(limits=LIMITS, follow_redirects=True)
        return _client


def close() -> None:
    """Close the pooled connections (application shutdown). The next request opens a new client."""
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None


def _os_error(exc: BaseException) -> OSError | None:
    """The operating-system error behind an httpx exception, e.g. ConnectionResetError."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, OSError):
            return seen
        seen = seen.__cause__ or seen.__context__
    return None


def urlopen(url: str, timeout: float) -> io.BytesIO:
    deadline = time.monotonic() + timeout
    body = bytearray()
    try:
        with _get_client().stream("GET", url, timeout=timeout) as response:
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_RESPONSE_BYTES:
                    raise URLError("response too large")
                if time.monotonic() > deadline:
                    raise TimeoutError("timed out")
    except httpx.TimeoutException as exc:
        raise TimeoutError("timed out") from exc
    except httpx.HTTPError as exc:
        raise URLError(_os_error(exc) or type(exc).__name__) from exc
    if response.status_code >= 400:
        raise HTTPError(url, response.status_code, response.reason_phrase, response.headers, io.BytesIO(bytes(body)))
    return io.BytesIO(bytes(body))
