import os
import tempfile

# Before the app is imported: tests must never touch the real database or start the monitor.
_tmp = tempfile.TemporaryDirectory(prefix="voyageiq-tests-")
# VOYAGEIQ_TEST_DATABASE_URL runs them on another EMPTY database, e.g. PostgreSQL (its rows are deleted).
os.environ["VOYAGEIQ_DATABASE_URL"] = (
    os.environ.get("VOYAGEIQ_TEST_DATABASE_URL") or f"sqlite:///{_tmp.name}/test.db")
os.environ["VOYAGEIQ_MONITOR_INTERVAL_MINUTES"] = "0"

import pytest  # noqa: E402

from app.ml.eta import route_weather  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh_weather_state():
    """The Open-Meteo cache and rate-limit cooldowns are process-wide; start every test without them."""
    route_weather.reset_state()
    yield
    route_weather.reset_state()
