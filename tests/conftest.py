import pytest

from app.ml.eta import route_weather


@pytest.fixture(autouse=True)
def _fresh_weather_state():
    """The Open-Meteo cache and rate-limit cooldowns are process-wide; start every test without them."""
    route_weather.reset_state()
    yield
    route_weather.reset_state()
