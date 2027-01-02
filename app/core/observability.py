"""Request IDs, structured logging and in-process metrics.

Logged per request: method, route template, status, duration and request ID. Query strings, bodies
(voyage coordinates, vessel data, route signatures) and headers are never logged.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime, timezone

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_request_id: ContextVar[str] = ContextVar("request_id", default="-")

access_logger = logging.getLogger("voyageiq.access")


def current_request_id() -> str:
    return _request_id.get()


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", log_format: str = "text") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(_RequestIdFilter())
    handler.setFormatter(JsonFormatter() if log_format == "json" else logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s [%(request_id)s]: %(message)s"))
    logging.basicConfig(level=level, handlers=[handler])
    # httpx logs every request URL, which contains the voyage's coordinates.
    logging.getLogger("httpx").setLevel(logging.WARNING)


class RequestMetrics:
    """Request counts and durations per route since the process started."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started = time.monotonic()
        self._active = 0
        self._routes: dict = defaultdict(lambda: {"count": 0, "errors": 0, "total_s": 0.0, "max_s": 0.0})

    def begin(self) -> None:
        with self._lock:
            self._active += 1

    def end(self, route: str, status: int, seconds: float) -> None:
        with self._lock:
            self._active -= 1
            entry = self._routes[route]
            entry["count"] += 1
            entry["errors"] += status >= 500
            entry["total_s"] += seconds
            entry["max_s"] = max(entry["max_s"], seconds)

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "uptime_seconds": round(time.monotonic() - self._started, 1),
                "requests_in_progress": self._active,
                "requests": {
                    route: {"count": e["count"], "server_errors": e["errors"],
                            "average_ms": round(1000 * e["total_s"] / e["count"], 1),
                            "max_ms": round(1000 * e["max_s"], 1)}
                    for route, e in sorted(self._routes.items())
                },
            }


request_metrics = RequestMetrics()


class RequestContextMiddleware:
    """Assigns the request ID, and logs and counts every HTTP request."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        supplied = dict(scope["headers"]).get(REQUEST_ID_HEADER.lower().encode(), b"").decode("latin-1")
        # Anything else could forge log lines.
        request_id = supplied if _VALID_REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
        token = _request_id.set(request_id)
        status = 500

        async def send_with_id(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {**message, "headers": [*message.get("headers", []),
                                                  (REQUEST_ID_HEADER.lower().encode(), request_id.encode())]}
            await send(message)

        request_metrics.begin()
        start = time.perf_counter()
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            seconds = time.perf_counter() - start
            # The template, not the URL: unknown URLs must not create unlimited metrics or log content.
            path = getattr(scope.get("route"), "path", None) or "unmatched"
            method = scope["method"] if path != "unmatched" else "-"
            request_metrics.end(f"{method} {path}", status, seconds)
            access_logger.info("%s %s %d %.1fms", method, path, status, seconds * 1000, extra={"fields": {
                "method": method, "route": path, "status": status, "duration_ms": round(seconds * 1000, 1)}})
            _request_id.reset(token)
