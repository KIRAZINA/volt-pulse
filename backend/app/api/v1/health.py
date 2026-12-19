"""Health endpoints for the version 1 API."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, status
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
    settings: Settings = request.app.state.settings
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.warning(
            "Database health check failed",
            extra={"event": "health.database_unavailable", "error": str(exc)},
        )
        payload = HealthResponse(
            status="degraded",
            service=settings.app_name,
            version=settings.app_version,
            database="unavailable",
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload.model_dump(mode="json"),
        )

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        database="ok",
    )
