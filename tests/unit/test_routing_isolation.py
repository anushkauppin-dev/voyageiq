"""Graph search, graph caching, and isolation of concurrent requests (synthetic water, no dataset)."""
import pickle
import threading

import networkx as nx
import pytest

from app.geo.geometry import geodesic_distance_km
from app.routing import global_graph as gg
from app.routing import local_routing, regional_refinement, route_validation
from app.routing.shortest_path import find_shortest_path
from app.services import routing_service as rs


def grid_graph(index):
    """1-degree graph over the synthetic water of tests/unit/conftest.py."""
    nodes = [(float(x), float(y)) for x in range(1, 20) for y in range(1, 10) if index.is_point_in_water(x, y)]
    G = nx.Graph()
    G.add_nodes_from(nodes, node_type="ocean_grid")
    for i, a in enumerate(nodes):
        for b in nodes[i + 1:]:
            if max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= 1 and index.is_edge_valid(a, b):
                G.add_edge(a, b, weight=geodesic_distance_km(a, b))
    return G


@pytest.fixture
def service(tiny_index, monkeypatch):
    for module in (local_routing, regional_refinement, route_validation, rs):
        monkeypatch.setattr(module, "spatial_index", tiny_index)
    svc = rs.RoutingService()
    svc.global_graph = gg.GlobalRoutingGraph()
    svc.global_graph._graph = grid_graph(tiny_index)
    return svc


def test_astar_matches_dijkstra(tiny_index):
    G = grid_graph(tiny_index)
    path, km = find_shortest_path(G, (2.0, 5.0), (18.0, 5.0))
    assert km == pytest.approx(nx.dijkstra_path_length(G, (2.0, 5.0), (18.0, 5.0)))
    assert path[0] == (2.0, 5.0) and path[-1] == (18.0, 5.0)


def test_search_edge_cases():
    G = nx.Graph()
    G.add_nodes_from([(0, 0), (1, 1)])
    assert find_shortest_path(G, (0, 0), (0, 0)) == ([(0, 0)], 0.0)
    assert find_shortest_path(G, (0, 0), (1, 1)) == (None, 0.0)      # not connected
    assert find_shortest_path(G, (0, 0), (9, 9)) == (None, 0.0)      # not in the graph


def test_route_goes_round_land_and_leaves_shared_graph_alone(service, tiny_index):
    before = set(service.global_graph.graph.nodes)
    r = service.calculate_route((2.3, 5.1), (17.7, 5.2))
    assert r["route_found"] and tiny_index.are_edges_valid(zip(r["coordinates"], r["coordinates"][1:])).all()
    assert set(service.global_graph.graph.nodes) == before


def test_failed_connection_leaves_no_port_in_the_shared_graph(service, monkeypatch):
    real, calls = rs.connect_point_to_graph, []

    def second_fails(graph, point):
        calls.append(point)
        if len(calls) == 2:
            raise ValueError("destination unreachable")
        return real(graph, point)
    monkeypatch.setattr(rs, "connect_point_to_graph", second_fails)
    before = set(service.global_graph.graph.nodes)
    assert service.calculate_route((2.3, 5.1), (17.7, 5.2))["route_found"] is False
    assert set(service.global_graph.graph.nodes) == before


def test_concurrent_requests_give_the_same_routes_as_sequential_ones(service):
    trips = [((2.3, 5.1), (17.7, 5.2)), ((2.3, 5.1), (16.5, 8.3)), ((17.7, 5.2), (2.3, 5.1)), ((1.4, 2.2), (17.7, 5.2))]
    expected = [service.calculate_route(*t) for t in trips]
    results, errors = {}, []

    def run(k):
        try:
            results[k] = service.calculate_route(*trips[k % len(trips)])
        except Exception as e:  # noqa: BLE001 - reported below
            errors.append(e)
    threads = [threading.Thread(target=run, args=(k,)) for k in range(16)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert all(results[k] == expected[k % len(trips)] for k in range(16))


@pytest.mark.parametrize("content", [b"", b"not a pickle", pickle.dumps({"nodes": 1}), pickle.dumps(nx.Graph())])
def test_unusable_graph_cache_is_rebuilt(tmp_path, monkeypatch, content):
    cache = tmp_path / "graph.pickle"
    cache.write_bytes(content)
    graph = gg.GlobalRoutingGraph(cache_path=cache)
    rebuilt = nx.path_graph(3)
    monkeypatch.setattr(graph, "_build", lambda: rebuilt)
    assert graph.load_or_build() is rebuilt


def test_graph_is_built_once_by_concurrent_first_requests(tmp_path, monkeypatch):
    graph, builds = gg.GlobalRoutingGraph(cache_path=tmp_path / "none"), []
    monkeypatch.setattr(graph, "_build", lambda: builds.append(1) or nx.path_graph(3))
    threads = [threading.Thread(target=graph.load_or_build) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert builds == [1] and graph.is_loaded


def test_build_writes_a_reloadable_cache(tmp_path, monkeypatch, tiny_index):
    monkeypatch.setattr(gg, "spatial_index", tiny_index)
    monkeypatch.setattr(gg, "get_supported_chokepoints",
                        lambda: {"c": {"name": "C", "corridor": [(2.0, 2.0), (3.0, 2.0)]}})
    built = gg.GlobalRoutingGraph(tmp_path / "g.pickle", grid_step_deg=2.5).load_or_build()
    again = gg.GlobalRoutingGraph(tmp_path / "g.pickle").load_or_build()
    assert nx.utils.graphs_equal(built, again) and built.number_of_edges() > 0
    assert [p.name for p in tmp_path.iterdir()] == ["g.pickle"]
