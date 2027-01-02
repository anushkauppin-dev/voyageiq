"""Scheduled weather checks of active voyages.

One background thread per server process looks for due voyages. A voyage is claimed by moving its
next_check_at forward with a conditional UPDATE, which only one process can win, so several workers
never check the same voyage twice. Each scheduled time is stored at most once (unique constraint).

The ship's position is not known, so the whole route is assessed. Alerts are stored with the check
(GET /voyages/{id}/checks?alerts_only=true) and logged; nothing is sent by email or message.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import select, update
from sqlalchemy.orm import joinedload, undefer

from app.core.config import settings
from app.db.models import Voyage, VoyageCheck, utcnow
from app.db.session import new_session
from app.ml.eta.dynamic_eta_pipeline import analyze_route_environment
from app.services.risk import UNKNOWN, rank

logger = logging.getLogger(__name__)

POLL_S = 30.0
PAUSE_BETWEEN_VOYAGES_S = 1.0        # Open-Meteo rate limits, as between route options
RETRY_AFTER_FAILURE = timedelta(minutes=15)
MAX_VOYAGES_PER_RUN = 100


def _monitored_until(voyage: Voyage) -> datetime:
    """A voyage nobody completed is not checked for ever: half the sailing time plus a day of delay."""
    return voyage.departure_time + timedelta(hours=min(voyage.eta_hours * 1.5 + 24, 24 * 365))


def _next_level(previous: str, risk: dict[str, Any]) -> str:
    """A higher level always counts; a lower one only when no observation is missing."""
    level = risk["level"]
    return level if rank(level) > rank(previous) or (risk["complete"] and level != UNKNOWN) else previous


class VoyageMonitor:
    def __init__(self, interval: timedelta) -> None:
        self.interval = interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._run_lock = threading.Lock()
        self._state: dict[str, Any] = {"checks": 0, "failures": 0, "alerts": 0, "last_run_at": None}

    def start(self) -> None:
        if self.interval <= timedelta(0) or (self._thread and self._thread.is_alive()):
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="voyage-monitor", daemon=True)
        self._thread.start()
        logger.info("Voyage monitoring started: every %s", self.interval)

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)

    def metrics(self) -> dict[str, Any]:
        return {"running": bool(self._thread and self._thread.is_alive()), **self._state}

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:  # noqa: BLE001 - e.g. database unavailable: try again at the next poll
                logger.exception("Voyage monitoring run failed")
            self._stop.wait(POLL_S)

    def run_once(self) -> int:
        """Check every due voyage. Returns the number checked; 0 if a run is already in progress."""
        if not self._run_lock.acquire(blocking=False):
            return 0
        try:
            self._state["last_run_at"] = utcnow().isoformat()
            with new_session() as db:
                due = db.scalars(select(Voyage.id).where(Voyage.status == "active", Voyage.next_check_at <= utcnow())
                                 .order_by(Voyage.next_check_at).limit(MAX_VOYAGES_PER_RUN)).all()
            checked = 0
            for voyage_id in due:
                if self._stop.is_set():
                    break
                if checked:
                    time.sleep(PAUSE_BETWEEN_VOYAGES_S)
                try:
                    checked += self._check(voyage_id)
                except Exception:  # noqa: BLE001 - one voyage must not stop the others
                    self._state["failures"] += 1
                    logger.exception("Check of voyage %d failed", voyage_id)
            return checked
        finally:
            self._run_lock.release()

    def _claim(self, voyage_id: int) -> Optional[tuple[Voyage, datetime]]:
        now = utcnow()
        with new_session() as db:
            voyage = db.get(Voyage, voyage_id, options=[joinedload(Voyage.ship), undefer(Voyage.coordinates)])
            if voyage is None or voyage.next_check_at is None:
                return None
            scheduled = voyage.next_check_at
            expired = now > _monitored_until(voyage)
            won = db.execute(
                update(Voyage).where(Voyage.id == voyage_id, Voyage.status == "active",
                                     Voyage.next_check_at == scheduled, Voyage.next_check_at <= now)
                .values(next_check_at=None if expired else now + self.interval)
                .execution_options(synchronize_session=False)).rowcount
            db.commit()
        if expired and won:
            logger.info("Voyage %d is long past its arrival time; monitoring ended", voyage_id)
        return (voyage, scheduled) if won and not expired else None

    def _check(self, voyage_id: int) -> bool:
        claim = self._claim(voyage_id)
        if claim is None:
            return False
        voyage, scheduled = claim
        risk, weather_status = None, None
        try:
            # No database connection is held during the weather lookup.
            result = analyze_route_environment(
                [tuple(c) for c in voyage.coordinates], voyage.total_distance_km,
                ship_limits={"max_wave_height_m": voyage.ship.max_wave_height_m,
                             "max_wind_speed_ms": voyage.ship.max_wind_speed_ms})
            risk, weather_status = result["route_risk"], result["weather_status"]
        except Exception:  # noqa: BLE001 - recorded as a failed check
            logger.exception("Weather check of voyage %d failed", voyage_id)
        succeeded = risk is not None and weather_status != "unavailable"
        level = _next_level(voyage.risk_level, risk) if succeeded else voyage.risk_level
        alert = rank(level) >= rank("high") and rank(level) > rank(voyage.risk_level)

        now = utcnow()
        values: dict[str, Any] = {"last_checked_at": now, "risk_level": level}
        if not succeeded:
            values["next_check_at"] = now + min(self.interval, RETRY_AFTER_FAILURE)
        with new_session() as db:
            db.add(VoyageCheck(voyage_id=voyage_id, scheduled_for=scheduled, checked_at=now, succeeded=succeeded,
                               risk_level=risk["level"] if risk else UNKNOWN, alert=alert,
                               weather_status=weather_status, risk=risk))
            # Not if it was completed or cancelled meanwhile.
            db.execute(update(Voyage).where(Voyage.id == voyage_id, Voyage.status == "active").values(**values))
            db.commit()
        self._state["checks"] += 1
        self._state["failures"] += not succeeded
        self._state["alerts"] += alert
        logger.log(logging.WARNING if alert or not succeeded else logging.INFO,
                   "Voyage %d checked: weather %s, risk %s%s", voyage_id, weather_status or "failed", level,
                   " (ALERT: risk increased)" if alert else "")
        return True


voyage_monitor = VoyageMonitor(timedelta(minutes=settings.monitor_interval_minutes))
