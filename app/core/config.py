"""Application settings. Deployment settings come from VOYAGEIQ_* variables (see .env.example)."""
import os
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, SecretStr, field_validator

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = Path(os.environ.get("VOYAGEIQ_DATA_DIR") or BASE_DIR / "data").expanduser().resolve()
SHAPEFILE_DIR = DATA_DIR / "water-polygons-split-4326"
SHAPEFILE_PATH = SHAPEFILE_DIR / "water_polygons.shp"
CACHE_DIR = DATA_DIR / "cache"
PARQUET_CACHE_PATH = CACHE_DIR / "water_polygons.parquet"
GLOBAL_GRAPH_CACHE_PATH = CACHE_DIR / "global_graph.pickle"


class Settings(BaseModel):
    app_name: str = "VoyageIQ — Maritime Routing Engine"
    app_version: str = "1.0.0"
    base_dir: Path = BASE_DIR
    data_dir: Path = DATA_DIR
    shapefile_path: Path = SHAPEFILE_PATH
    cache_dir: Path = CACHE_DIR
    parquet_cache_path: Path = PARQUET_CACHE_PATH
    global_graph_cache_path: Path = GLOBAL_GRAPH_CACHE_PATH

    # Deployment settings
    cors_origins: List[str] = ["*"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["text", "json"] = "text"
    database_url: SecretStr = SecretStr(f"sqlite:///{DATA_DIR / 'voyageiq.db'}")   # may contain a password
    jwt_secret: Optional[SecretStr] = Field(default=None, min_length=32)
    access_token_minutes: int = Field(default=60, ge=1, le=7 * 24 * 60)
    allow_registration: bool = True
    monitor_interval_minutes: int = Field(default=60, ge=0, description="0 turns voyage monitoring off")

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, v):
        if isinstance(v, str):
            v = [origin.strip().rstrip("/") for origin in v.split(",") if origin.strip()]
        return v

    @classmethod
    def from_environment(cls) -> "Settings":
        """Settings with VOYAGEIQ_* overrides. An invalid value stops the server with a clear error."""
        names = {"cors_origins": str, "log_level": str.upper, "log_format": str.lower, "database_url": str,
                 "jwt_secret": str, "access_token_minutes": str, "allow_registration": str,
                 "monitor_interval_minutes": str}
        values = {name: os.environ.get(f"VOYAGEIQ_{name.upper()}", "").strip() for name in names}
        return cls(**{name: names[name](value) for name, value in values.items() if value})

    # Routing settings
    global_grid_step_deg: float = 3.5  # coarse grid for global connectivity
    corridor_buffer_km: float = 200.0  # corridor buffer width around coarse route
    refinement_grid_step_deg: float = 1.0  # finer grid inside corridor
    max_refinement_levels: int = 3
    edge_validation_step_km: float = 15.0  # step size when checking line points against water
    port_snap_radius_deg: float = 0.5  # search radius to snap dock coordinate to water (~55km)


settings = Settings.from_environment()
