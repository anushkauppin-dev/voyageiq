"""Fixtures for tests that need neither the 1.2 GB water dataset nor the network."""
import numpy as np
import pytest
from shapely.geometry import Polygon, box

from app.geo.spatial_index import SpatialIndex


class TinyLoader:
    """Two adjoining water tiles; the western one has an island."""

    geometries = np.array([
        Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], holes=[[(4, 4), (6, 4), (6, 6), (4, 6)]]),
        box(10, 0, 20, 10),
    ], dtype=object)


@pytest.fixture
def tiny_index():
    return SpatialIndex(loader=TinyLoader())
