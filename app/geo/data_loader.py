import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
import pyarrow.parquet as pq
import pyogrio
import shapely
from pyproj import CRS

from app.core.config import settings

logger = logging.getLogger(__name__)

# Rows decoded at a time. The cache is one large row group, so reading it whole keeps the
# compressed file, the WKB and the geometries in memory at once (over 6 GB for ~1.2 GB of data).
PARQUET_BATCH_ROWS = 1000


class DatasetUnavailable(FileNotFoundError):
    """The water polygon dataset is not installed."""


def _read_parquet_geometries(path: Path) -> tuple[np.ndarray, str]:
    """Geometries and CRS of a GeoParquet file, decoded batch by batch to bound peak memory."""
    with pq.ParquetFile(path, buffer_size=1 << 20, pre_buffer=False) as file:
        geo = json.loads((file.schema_arrow.metadata or {}).get(b"geo", b"{}"))
        column = geo.get("primary_column", "geometry")
        crs_definition = geo.get("columns", {}).get(column, {}).get("crs")
        crs = CRS.from_user_input(crs_definition).to_string() if crs_definition else "EPSG:4326"

        geometries = np.empty(file.metadata.num_rows, dtype=object)
        start = 0
        for batch in file.iter_batches(batch_size=PARQUET_BATCH_ROWS, columns=[column]):
            decoded = shapely.from_wkb(batch.column(0).to_numpy(zero_copy_only=False))
            geometries[start:start + len(decoded)] = decoded
            start += len(decoded)
    return geometries, crs


class WaterDataLoader:
    def __init__(
        self,
        shapefile_path: Path = settings.shapefile_path,
        parquet_cache_path: Path = settings.parquet_cache_path
    ):
        self.shapefile_path = Path(shapefile_path)
        self.parquet_cache_path = Path(parquet_cache_path)
        self._geometries: Optional[np.ndarray] = None
        self._crs: str = "EPSG:4326"
        self._is_loaded: bool = False
        self._lock = threading.Lock()

    @property
    def is_loaded(self) -> bool:
        return self._is_loaded

    @property
    def geometries(self) -> np.ndarray:
        if self._geometries is None:
            self.load()
        return self._geometries

    @property
    def crs(self) -> str:
        return self._crs

    def load(self) -> np.ndarray:
        """Load water polygon geometries, using cached parquet if available, otherwise shapefile."""
        if self._geometries is not None:
            return self._geometries
        with self._lock:  # concurrent first requests must not each load the 1.2 GB dataset
            if self._geometries is None:
                self._load()
            return self._geometries

    def _load(self) -> None:
        t0 = time.time()
        if self.parquet_cache_path.exists():
            logger.info(f"Loading water polygons from cache: {self.parquet_cache_path}")
            geometries, self._crs = _read_parquet_geometries(self.parquet_cache_path)
            self._geometries = geometries
            logger.info(f"Loaded {len(geometries)} geometries in {time.time()-t0:.2f}s")
        elif self.shapefile_path.exists():
            logger.info(f"Cache not found. Reading original shapefile: {self.shapefile_path}")
            # Ensure cache dir exists
            self.parquet_cache_path.parent.mkdir(parents=True, exist_ok=True)
            gdf = pyogrio.read_dataframe(self.shapefile_path, columns=[])
            self._crs = str(gdf.crs) if gdf.crs else "EPSG:4326"
            geometries = gdf.geometry.to_numpy()
            logger.info(f"Read shapefile in {time.time()-t0:.2f}s. Saving parquet cache...")
            try:
                # Written under another name first: an interrupted write must not leave a broken cache.
                partial = self.parquet_cache_path.with_suffix(".partial")
                gdf.to_parquet(partial)
                os.replace(partial, self.parquet_cache_path)
                logger.info(f"Saved cache to {self.parquet_cache_path}")
            except Exception as e:
                logger.warning(f"Could not write cache: {e}")
            self._geometries = geometries
        else:
            raise DatasetUnavailable(
                f"Neither parquet cache ({self.parquet_cache_path}) nor shapefile ({self.shapefile_path}) found!"
            )

        self._is_loaded = True


# Singleton instance
data_loader = WaterDataLoader()
