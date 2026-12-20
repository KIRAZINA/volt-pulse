"""Version 1 of the volt-pulse HTTP API."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.charts import router as charts_router
from app.api.v1.devices import router as devices_router
from app.api.v1.health import router as health_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.profiles import router as profiles_router
from app.api.v1.telemetry import router as telemetry_router

router = APIRouter()
router.include_router(health_router)
router.include_router(devices_router)
router.include_router(profiles_router)
router.include_router(telemetry_router)
router.include_router(charts_router)
router.include_router(notifications_router)

__all__ = ["router"]
