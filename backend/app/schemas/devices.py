"""Pydantic schemas for device registration and updates."""

from __future__ import annotations

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DeviceCreate(BaseModel):
    """Request body for registering a new inverter device."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    provider: str = Field(min_length=1, max_length=64)
    external_device_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=128)
    serial_number: str | None = Field(default=None, max_length=128)
    is_active: bool = True


class DeviceUpdate(BaseModel):
    """Request body for partially updating a device."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=128)
    serial_number: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None
    preferred_locale: str | None = Field(default=None, max_length=16)

    @model_validator(mode="after")
    def _reject_null_for_non_nullable_fields(self) -> Self:
        for field_name in ("name", "is_active"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class DeviceRead(BaseModel):
    """Serialized device returned by the REST API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    external_device_id: str
    provider: str
    name: str
    model: str | None
    serial_number: str | None
    is_active: bool
    preferred_locale: str | None
    created_at: datetime
    updated_at: datetime
