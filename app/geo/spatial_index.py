import logging
import math
import threading
from collections import OrderedDict
from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np
import shapely
from shapely.geometry import Point, box
from shapely.strtree import STRtree
from shapely.ops import nearest_points

from app.geo.data_loader import data_loader
from app.geo.geometry import interpolate_geodesic
from app.core.config import settings

logger = logging.getLogger(__name__)

# A point this close to a polygon (degrees, ~1 cm) counts as in the water: the dataset is split
# into tiles, and a point exactly on a tile edge is strictly inside neither tile.
TILE_EDGE_TOLERANCE_DEG = 1e-7

# GEOS builds a search index for each polygon that is tested ("preparing" it). The indexes are
# kept for reuse, least recently used dropped first once they cover this many vertices
# (roughly 90 bytes of memory per vertex).
MAX_PREPARED_VERTICES = 3_000_000

# Edges checked together in are_edges_valid; bounds the size of the temporary arrays.
EDGE_BATCH_SIZE = 2000


class SpatialIndex:
    def __init__(self, loader=data_loader):
        self.loader = loader
        self._tree: Optional[STRtree] = None
        self._geometries: Optional[np.ndarray] = None
        self._init_lock = threading.Lock()
        # GEOS fills prepared geometries lazily and shapely releases the GIL while using them,
        # so preparing, testing and dropping them happen under one lock.
        self._prepared_lock = threading.Lock()
        self._prepared: "OrderedDict[int, int]" = OrderedDict()  # polygon index -> vertex count
        self._prepared_vertices = 0

    def initialize(self):
        """Build the STRtree spatial index on the water polygons."""
        if self._tree is not None:
            return
        with self._init_lock:
            if self._tree is not None:
                return
            geoms = self.loader.geometries
            self._geometries = geoms
            logger.info(f"Building STRtree over {len(geoms)} water polygons...")
            self._tree = STRtree(geoms)
            logger.info("STRtree built successfully.")

    @property
    def is_ready(self) -> bool:
        """True once the index is built. Never triggers loading."""
        return self._tree is not None

    @property
    def tree(self) -> STRtree:
        if self._tree is None:
            self.initialize()
        return self._tree

    @property
    def geometries(self) -> np.ndarray:
        if self._geometries is None:
            self.initialize()
        return self._geometries

    def is_point_in_water(self, lon: float, lat: float) -> bool:
        """Check if (lon, lat) is strictly inside a navigable water polygon."""
        return bool(self.are_points_in_water([(lon, lat)])[0])

    def _prepare(self, idx: int):
        """The polygon, prepared for repeated tests. Call with _prepared_lock held."""
        geom = self.geometries[idx]
        if idx in self._prepared:
            self._prepared.move_to_end(idx)
            return geom
        shapely.prepare(geom)
        vertices = int(shapely.get_num_coordinates(geom))
        self._prepared[idx] = vertices
        self._prepared_vertices += vertices
        while self._prepared_vertices > MAX_PREPARED_VERTICES and len(self._prepared) > 1:
            oldest, count = self._prepared.popitem(last=False)
            shapely.destroy_prepared(self.geometries[oldest])
            self._prepared_vertices -= count
        return geom

    def are_points_in_water(self, coords: Sequence[Tuple[float, float]]) -> np.ndarray:
        """is_point_in_water for many (lon, lat) points at once, as a boolean array."""
        xy = np.asarray(coords, dtype=float).reshape(-1, 2)
        in_water = np.zeros(len(xy), dtype=bool)
        if len(xy) == 0:
            return in_water
        points = shapely.points(xy)
        point_idx, geom_idx = self.tree.query(points)
        if len(point_idx) == 0:
            return in_water

        order = np.argsort(geom_idx, kind="stable")
        point_idx, geom_idx = point_idx[order], geom_idx[order]
        starts = np.flatnonzero(np.r_[True, geom_idx[1:] != geom_idx[:-1]])
        with self._prepared_lock:
            for idx, members in zip(geom_idx[starts], np.split(point_idx, starts[1:])):
                members = members[~in_water[members]]  # already found in a neighbouring tile
                if len(members) == 0:
                    continue
                geom = self._prepare(int(idx))
                inside = shapely.contains_xy(geom, xy[members, 0], xy[members, 1])
                in_water[members[inside]] = True
                outside = members[~inside]
                if len(outside):
                    near = shapely.dwithin(geom, points[outside], TILE_EDGE_TOLERANCE_DEG)
                    in_water[outside[near]] = True
        return in_water

    def is_edge_valid(
        self,
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        max_step_km: float = settings.edge_validation_step_km
    ) -> bool:
        """Validate whether the geodesic route segment between p1 and p2 traverses only navigable water.

        Rejects any edge that crosses land or invalid areas.
        """
        return bool(self.are_points_in_water(interpolate_geodesic(p1, p2, max_step_km=max_step_km)).all())

    def are_edges_valid(
        self,
        edges: Iterable[Tuple[Tuple[float, float], Tuple[float, float]]],
        max_step_km: float = settings.edge_validation_step_km,
    ) -> np.ndarray:
        """is_edge_valid for many (start, end) edges at once, as a boolean array."""
        edges = list(edges)
        valid = np.ones(len(edges), dtype=bool)
        for first in range(0, len(edges), EDGE_BATCH_SIZE):
            points: List[Tuple[float, float]] = []
            offsets = []
            for p1, p2 in edges[first:first + EDGE_BATCH_SIZE]:
                offsets.append(len(points))
                points.extend(interpolate_geodesic(p1, p2, max_step_km=max_step_km))
            valid[first:first + len(offsets)] = np.logical_and.reduceat(self.are_points_in_water(points), offsets)
        return valid

    def snap_to_water(
        self,
        lon: float,
        lat: float,
        max_radius_deg: float = settings.port_snap_radius_deg
    ) -> Tuple[Tuple[float, float], bool]:
        """If (lon, lat) is already in water, returns it directly.

        Otherwise, searches within max_radius_deg to snap to the nearest navigable water point,
        safely nudged into the water interior.
        """
        if self.is_point_in_water(lon, lat):
            return (lon, lat), True

        pt = Point(lon, lat)
        search_box = box(
            lon - max_radius_deg,
            lat - max_radius_deg,
            lon + max_radius_deg,
            lat + max_radius_deg
        )
        candidates = self.tree.query(search_box)
        if len(candidates) == 0:
            return (lon, lat), False

        best_pt = None
        min_dist = float("inf")

        for idx in candidates:
            geom = self.geometries[idx]
            nearest_water_pt, _ = nearest_points(geom, pt)
            d = pt.distance(nearest_water_pt)
            if d < min_dist:
                min_dist = d
                best_pt = (nearest_water_pt.x, nearest_water_pt.y)

        if best_pt is not None and min_dist <= max_radius_deg:
            # Vector from land point to nearest water point
            dx = best_pt[0] - lon
            dy = best_pt[1] - lat
            norm = math.hypot(dx, dy)

            # Try nudging further in the direction of water
            if norm > 1e-7:
                ux = dx / norm
                uy = dy / norm
                for step in [0.015, 0.02, 0.01, 0.005]:
                    nudged = (best_pt[0] + ux * step, best_pt[1] + uy * step)
                    if self.is_point_in_water(nudged[0], nudged[1]):
                        return (round(nudged[0], 5), round(nudged[1], 5)), True

            # Fallback search directions
            for step in [0.01, 0.02, 0.005]:
                for d_x, d_y in [(0, step), (0, -step), (step, 0), (-step, 0),
                                (step, step), (-step, -step), (step, -step), (-step, step)]:
                    test_coord = (round(best_pt[0] + d_x, 5), round(best_pt[1] + d_y, 5))
                    if self.is_point_in_water(test_coord[0], test_coord[1]):
                        return test_coord, True

            return (round(best_pt[0], 5), round(best_pt[1], 5)), True

        return (lon, lat), False


# Singleton instance
spatial_index = SpatialIndex()
