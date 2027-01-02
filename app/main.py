import logging
import os
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse

from app.api.errors import validation_error_handler
from app.core.config import settings
from app.core.observability import REQUEST_ID_HEADER, RequestContextMiddleware, configure_logging
from app.geo.data_loader import data_loader
from app.geo.spatial_index import spatial_index
from app.routing.global_graph import global_graph
from app.api.routes import router
from app.ml.data import http_client
from app.ml.eta import eta_model

configure_logging(settings.log_level, settings.log_format)
logger = logging.getLogger("voyageiq")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler: Preloads data and global routing graph upon server startup."""
    logger.info("Initializing VoyageIQ Maritime Routing Engine...")
    try:
        # 1. Load water polygons data
        data_loader.load()
        # 2. Build STRtree spatial index
        spatial_index.initialize()
        # 3. Load or build global routing graph
        global_graph.load_or_build()
        logger.info("Initialization complete. Engine ready for queries.")
    except Exception:
        # Keep serving: /health and /health/ready report the problem, routing answers 503.
        logger.exception("Map data or routing graph unavailable; routes cannot be calculated")
    # 4. Load the ETA models, which otherwise delays the first request
    eta_model.warm_up()
    if len(os.environ.get("VOYAGEIQ_ROUTE_SIGNING_KEY") or "") < 32:
        logger.warning("VOYAGEIQ_ROUTE_SIGNING_KEY is not set or shorter than 32 characters. Without a key, "
                       "planned routes are rejected after a restart and by other workers.")
    yield
    logger.info("Shutting down VoyageIQ Maritime Routing Engine...")
    http_client.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Hierarchical Maritime Shortest-Path Routing Engine MVP with Narrow Strait Navigation",
    lifespan=lifespan
)

app.add_exception_handler(RequestValidationError, validation_error_handler)

# The last one added runs first. Long routes are large, repetitive JSON.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    # With "*", credentials would let every website make requests as the signed-in user.
    allow_credentials="*" not in settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[REQUEST_ID_HEADER],
)
app.add_middleware(RequestContextMiddleware)

# Mount API routes at both root and /api prefix for seamless frontend integration
app.include_router(router)
app.include_router(router, prefix="/api")

# Static frontend assets mount
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if (frontend_dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    @app.get("/ui", response_class=FileResponse)
    async def get_ui():
        """Serve the VoyageIQ Interactive Maritime Navigation Dashboard."""
        return FileResponse(frontend_dist / "index.html")

    @app.get("/map", response_class=RedirectResponse)
    async def redirect_map():
        """Redirect /map to /ui."""
        return RedirectResponse(url="/ui")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=False)
