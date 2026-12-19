"""Provider contract for inverter cloud APIs and simulators."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar

from app.domain.telemetry import AuthSession, DeviceInfo, TelemetrySnapshot


class ProviderError(Exception):
    """Base class for errors raised while talking to an inverter provider."""


class ProviderAuthenticationError(ProviderError):
    """Raised when a provider session is invalid or has expired."""


class UnsupportedDeviceError(ProviderError):
    """Raised when a provider cannot serve the requested device."""


class BaseInverterProvider(ABC):
    """Abstract boundary every inverter provider must implement.

    Implementations translate vendor-specific authentication, discovery, and
    telemetry payloads into the canonical domain models.
    """

    name: ClassVar[str]

    @abstractmethod
    async def authenticate(self, credentials: dict[str, Any]) -> AuthSession:
        """Create an authenticated session from provider-specific credentials."""

    @abstractmethod
    async def list_devices(self, session: AuthSession) -> list[DeviceInfo]:
        """Return devices visible to the authenticated session."""

    @abstractmethod
    async def fetch_latest(self, session: AuthSession, device: DeviceInfo) -> TelemetrySnapshot:
        """Fetch and normalize the latest telemetry for ``device``."""
