"""One mapping from failures to API error responses, used by every endpoint.

Bodies keep FastAPI's shape, {"detail": ...}. Internal error text is logged, never returned:
it can contain file paths and other details of the server.
"""

from __future__ import annotations

import logging
import math
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.observability import current_request_id
from app.geo.data_loader import DatasetUnavailable

logger = logging.getLogger(__name__)


@contextmanager
def api_errors(operation: str) -> Iterator[None]:
    """Translate exceptions of an endpoint. `operation` names it in the message, e.g. "Routing"."""
    try:
        yield
    except (HTTPException, SQLAlchemyError):  # the latter: database_error_handler
        raise
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DatasetUnavailable as exc:
        logger.error("%s: %s", operation, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Routing data is not available on this server.",
        ) from exc
    except Exception as exc:
        logger.exception("%s failed", operation)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{operation} internal error. Request ID: {current_request_id()}",
        ) from exc


async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """503 without details. Only the error type is logged: the message contains the query's values,
    such as email addresses."""
    cause = getattr(exc, "orig", None)
    logger.error("Database error: %s (%s)", type(exc).__name__, type(cause).__name__)
    return JSONResponse(status_code=503, content={
        "detail": f"The database is not available. Request ID: {current_request_id()}"})


def _json_safe(value: Any) -> Any:
    """NaN and infinity as text: JSON cannot represent them."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's 422 body. Its default handler repeats the rejected input as is, so a request
    containing NaN (which Python's JSON parser accepts) was answered with a 500 instead."""
    return JSONResponse(status_code=422, content={"detail": _json_safe(jsonable_encoder(exc.errors()))})
