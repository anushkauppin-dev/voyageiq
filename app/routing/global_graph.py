import logging
import os
import pickle
import threading
import time
from pathlib import Path
from typing import Tuple, List, Optional
import networkx as nx
import numpy as np
import shapely
from shapely.strtree import STRtree

from app.core.config import settings
from app.geo.spatial_index import spatial_index
from app.geo.geometry import geodesic_distance_km, geodesic_distances_km
from app.routing.chokepoints import get_supported_chokepoints

logger = logging.getLogger(__name__)


class GlobalRoutingGraph:
    def __init__(
        self,
        cache_path: Path = settings.global_graph_cache_path,
        grid_step_deg: float = settings.global_grid_step_deg
    ):
        self.cache_path = Path(cache_path)
        self.grid_step_deg = grid_step_deg
        self._graph: Optional[nx.Graph] = None
        self._node_tree: Optional[STRtree] = None
        self._nodes_list: Optional[List[Tuple[float, float]]] = None
        self._lock = threading.Lock()

    @property
    def graph(self) -> nx.Graph:
        if self._graph is None:
            self.load_or_build()
        return self._graph

    @property
    def nodes_list(self) -> List[Tuple[float, float]]:
        if self._nodes_list is None:
            self._nodes_list = list(self.graph.nodes)
        return self._nodes_list

    @property
    def node_tree(self) -> STRtree:
        if self._node_tree is None:
            self._node_tree = STRtree(shapely.points(self.nodes_list))
        return self._node_tree

    @property
    def is_loaded(self) -> bool:
        """True once the graph is in memory. Never triggers loading."""
        return self._graph is not None

    def working_copy(self) -> nx.Graph:
        """A private copy for one request.

        Finding a route adds temporary port nodes. Requests run in parallel threads, so doing that
        on the shared graph let one request route through, or remove, another request's ports.
        """
        return self.graph.copy()

    def load_or_build(self) -> nx.Graph:
        """Load global routing graph from cache if exists, otherwise construct and cache it."""
        if self._graph is not None:
            return self._graph
        with self._lock:  # concurrent first requests must not each build the graph
            if self._graph is None:
                self._graph = self._load_cache() or self._build()
            return self._graph

    def _load_cache(self) -> Optional[nx.Graph]:
        """The cached graph, or None when there is no usable cache."""
        if not self.cache_path.exists():
            return None
        logger.info(f"Loading global routing graph from cache: {self.cache_path}")
        t0 = time.time()
        try:
            with open(self.cache_path, "rb") as f:
                graph = pickle.load(f)
            if not isinstance(graph, nx.Graph) or graph.number_of_nodes() == 0:
                raise ValueError("not a routing graph")
        except Exception as e:  # truncated file, other networkx version, ...
            logger.warning(f"Ignoring unusable graph cache {self.cache_path} ({type(e).__name__}: {e}); rebuilding")
            return None
        logger.info(
            f"Loaded graph with {graph.number_of_nodes()} nodes and "
            f"{graph.number_of_edges()} edges in {time.time()-t0:.2f}s"
        )
        return graph

    def _build(self) -> nx.Graph:
        """Construct the graph from the water polygons and cache it."""

        logger.info("Building global sparse maritime graph from scratch...")
        t0 = time.time()
        G = nx.Graph()

        # 1. Generate coarse ocean grid
        logger.info(f"Sampling global grid at {self.grid_step_deg} deg spacing...")
        lats = np.arange(-70.0, 75.0, self.grid_step_deg)
        lons = np.arange(-180.0, 180.0, self.grid_step_deg)

        grid = [(round(float(lon), 4), round(float(lat), 4)) for lat in lats for lon in lons]
        ocean_nodes = [c for c, ok in zip(grid, spatial_index.are_points_in_water(grid)) if ok]
        G.add_nodes_from(ocean_nodes, node_type="ocean_grid")

        logger.info(f"Found {len(ocean_nodes)} navigable ocean grid nodes.")

        # 2. Add verified chokepoint corridor nodes and edges
        chokepoints = get_supported_chokepoints()
        chokepoint_endpoints = []
        for chk_key, chk_data in chokepoints.items():
            corridor = chk_data["corridor"]
            logger.info(f"Adding chokepoint '{chk_data['name']}' with {len(corridor)} waypoints...")
            for i, pt in enumerate(corridor):
                coord = (round(float(pt[0]), 4), round(float(pt[1]), 4))
                G.add_node(coord, node_type="chokepoint", chokepoint=chk_key)
                if i > 0:
                    prev = (round(float(corridor[i - 1][0]), 4), round(float(corridor[i - 1][1]), 4))
                    dist = geodesic_distance_km(prev, coord)
                    G.add_edge(prev, coord, weight=dist, edge_type="chokepoint_corridor")

            chokepoint_endpoints.append((round(float(corridor[0][0]), 4), round(float(corridor[0][1]), 4)))
            chokepoint_endpoints.append((round(float(corridor[-1][0]), 4), round(float(corridor[-1][1]), 4)))

        # 3. Build spatial index over all nodes to quickly find candidate edges
        all_nodes = list(G.nodes)
        node_pts = shapely.points(all_nodes)
        tree = STRtree(node_pts)

        # Max edge connection distance: ~1.8x grid step in degrees
        max_search_deg = self.grid_step_deg * 1.8
        logger.info(f"Connecting grid edges (search radius {max_search_deg:.1f} deg)...")

        is_ocean = [G.nodes[n].get("node_type") == "ocean_grid" for n in all_nodes]

        def connect(pairs, max_km, step_km, edge_type):
            if not pairs:
                return
            lengths = geodesic_distances_km([a for a, _ in pairs], [b for _, b in pairs]).tolist()
            edges = [(pair, d_km) for pair, d_km in zip(pairs, lengths) if d_km < max_km]
            valid = spatial_index.are_edges_valid([pair for pair, _ in edges], max_step_km=step_km)
            for ((n1, n2), d_km), ok in zip(edges, valid):
                if ok:
                    G.add_edge(n1, n2, weight=d_km, edge_type=edge_type)

        first, second = tree.query(shapely.buffer(node_pts, max_search_deg))
        connect([(all_nodes[i], all_nodes[c]) for i, c in zip(first.tolist(), second.tolist())
                 if c > i and is_ocean[i] and is_ocean[c]],
                max_km=700.0, step_km=15.0, edge_type="ocean_edge")

        # Connect chokepoint endpoints to nearest visible ocean nodes
        first, second = tree.query(shapely.buffer(shapely.points(chokepoint_endpoints), max_search_deg * 2.0))
        connect([(chokepoint_endpoints[i], all_nodes[c]) for i, c in zip(first.tolist(), second.tolist())
                 if is_ocean[c] and all_nodes[c] != chokepoint_endpoints[i]],
                max_km=900.0, step_km=10.0, edge_type="portal_connection")

        logger.info(
            f"Global graph constructed in {time.time()-t0:.2f}s with "
            f"{G.number_of_nodes()} nodes and {G.number_of_edges()} edges."
        )

        # Save to cache
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        # Written under another name first: an interrupted write must not leave a broken cache.
        partial = self.cache_path.with_suffix(".partial")
        with open(partial, "wb") as f:
            pickle.dump(G, f)
        os.replace(partial, self.cache_path)
        logger.info(f"Saved global graph cache to {self.cache_path}")
        return G


# Singleton instance
global_graph = GlobalRoutingGraph()
