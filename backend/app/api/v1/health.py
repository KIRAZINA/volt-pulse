"""Health endpoints for the version 1 API."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["health"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


class HealthResponse(BaseModel):
    """Readiness response returned by ``GET /api/v1/health``."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok", "degraded"]
    service: str
    version: str
    database: Literal["ok", "unavailable"]


async def _readiness(request: Request, db: AsyncSession) -> tuple[int, HealthResponse]:
    """Run the database probe and return the HTTP status plus payload."""
    settings: Settings = request.app.state.settings
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning(
            "Database health check failed",
            extra={"event": "health.database_unavailable", "error": str(exc)},
        )
        return (
            status.HTTP_503_SERVICE_UNAVAILABLE,
            HealthResponse(
                status="degraded",
                service=settings.app_name,
                version=settings.app_version,
                database="unavailable",
            ),
        )

    return (
        status.HTTP_200_OK,
        HealthResponse(
            status="ok",
            service=settings.app_name,
            version=settings.app_version,
            database="ok",
        ),
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Readiness health check",
    description="Reports API liveness and verifies PostgreSQL connectivity with SELECT 1.",
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": HealthResponse,
            "description": "The API is running but PostgreSQL is unreachable.",
        }
    },
)
async def check_health(request: Request, db: DbSession) -> HealthResponse | JSONResponse:
    """Verify that the API can execute a trivial query against PostgreSQL."""
    status_code, payload = await _readiness(request, db)
    if status_code == status.HTTP_200_OK:
        return payload
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


@router.head(
    "/health",
    summary="Readiness health check (headers only)",
    include_in_schema=False,
)
async def check_health_head(request: Request, db: DbSession) -> Response:
    """Same status as ``GET /api/v1/health`` with an empty body."""
    status_code, _ = await _readiness(request, db)
    return Response(status_code=status_code)
