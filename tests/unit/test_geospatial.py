"""Batched geospatial checks must give exactly what the one-at-a-time definitions give."""
import threading

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Point

from app.geo import data_loader as dl
from app.geo import spatial_index as si
from app.geo.geometry import geodesic_distance_km, geodesic_distances_km, interpolate_geodesic, route_total_distance_km


def reference_in_water(index, lon, lat):
    """The original definition: strictly inside a polygon, or within 1e-7 degrees of one."""
    pt = Point(lon, lat)
    return any(g.contains(pt) or g.distance(pt) < 1e-7 for g in index.geometries)


def test_points_match_the_reference_definition(tiny_index):
    rng = np.random.default_rng(1)
    special = [(10, 5), (10, 0), (0, 0), (4, 5), (5, 5), (4 - 1e-9, 5), (20, 10), (20.1, 5), (-1, -1)]
    pts = special + [tuple(p) for p in rng.uniform(-2, 22, (500, 2))]
    expected = [reference_in_water(tiny_index, *p) for p in pts]
    assert tiny_index.are_points_in_water(pts).tolist() == expected
    assert [tiny_index.is_point_in_water(*p) for p in pts] == expected


def test_shared_tile_edge_is_water(tiny_index):
    assert tiny_index.is_point_in_water(10.0, 5.0) is True


def test_no_points():
    assert si.SpatialIndex().are_points_in_water([]).tolist() == []


def test_edges_across_land_are_rejected(tiny_index, monkeypatch):
    edges = [((1, 1), (19, 1)), ((2, 5), (8, 5)), ((1, 1), (5, 5)), ((15, 5), (25, 5))]
    assert tiny_index.are_edges_valid(edges).tolist() == [True, False, False, False]
    assert [tiny_index.is_edge_valid(*e) for e in edges] == [True, False, False, False]
    monkeypatch.setattr(si, "EDGE_BATCH_SIZE", 1)
    assert tiny_index.are_edges_valid(edges).tolist() == [True, False, False, False]
    assert tiny_index.are_edges_valid([]).tolist() == []


def test_prepared_polygons_are_bounded_without_changing_answers(tiny_index, monkeypatch):
    monkeypatch.setattr(si, "MAX_PREPARED_VERTICES", 1)
    for _ in range(3):
        assert tiny_index.are_points_in_water([(1, 1), (5, 5), (15, 5)]).tolist() == [True, False, True]
    assert len(tiny_index._prepared) == 1


def test_concurrent_lookups_agree(tiny_index):
    pts = np.random.default_rng(2).uniform(0, 20, (400, 2))
    expected = tiny_index.are_points_in_water(pts).tolist()
    results = []
    threads = [threading.Thread(target=lambda: results.append(tiny_index.are_points_in_water(pts).tolist()))
               for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results == [expected] * 8


def test_vectorised_distances_equal_single_distances():
    pts = [tuple(p) for p in np.random.default_rng(3).uniform((-180, -85), (180, 85), (50, 2))]
    pts.append(pts[-1])                                            # duplicate: exactly zero
    single = [geodesic_distance_km(a, b) for a, b in zip(pts, pts[1:])]
    assert geodesic_distances_km(pts[:-1], pts[1:]).tolist() == single
    assert single[-1] == 0.0
    assert route_total_distance_km(pts) == sum(single)
    assert geodesic_distances_km([], []).tolist() == []


def test_interpolation_keeps_ends_and_step():
    pts = interpolate_geodesic((0, 0), (5, 5), max_step_km=50)
    assert pts[0] == (0, 0) and pts[-1] == (5, 5)
    assert max(geodesic_distances_km(pts[:-1], pts[1:])) <= 50.001


@pytest.mark.parametrize("batch", [1, 2, 1000])
def test_parquet_is_streamed_with_geometry_and_crs(tmp_path, monkeypatch, tiny_index, batch):
    geoms = tiny_index.geometries
    path = tmp_path / "water.parquet"
    gpd.GeoDataFrame(geometry=list(geoms), crs="EPSG:4326").to_parquet(path)
    monkeypatch.setattr(dl, "PARQUET_BATCH_ROWS", batch)
    loader = dl.WaterDataLoader(tmp_path / "none.shp", path)
    assert not loader.is_loaded
    assert all(a.equals(b) for a, b in zip(loader.geometries, geoms)) and len(loader.geometries) == 2
    assert "4326" in loader.crs and loader.is_loaded


def test_shapefile_fallback_writes_a_usable_cache(tmp_path, tiny_index):
    shp, cache = tmp_path / "w.shp", tmp_path / "cache" / "w.parquet"
    gpd.GeoDataFrame({"id": [1, 2]}, geometry=list(tiny_index.geometries), crs="EPSG:4326").to_file(shp)
    assert len(dl.WaterDataLoader(shp, cache).geometries) == 2
    assert [p.name for p in cache.parent.iterdir()] == ["w.parquet"]      # no partial file left
    assert len(dl.WaterDataLoader(tmp_path / "none.shp", cache).geometries) == 2


def test_missing_dataset_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        dl.WaterDataLoader(tmp_path / "a", tmp_path / "b").load()
