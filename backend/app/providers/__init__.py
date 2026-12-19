"""Inverter provider abstractions, registry, and built-in providers."""

from __future__ import annotations

from app.providers.base import (
    BaseInverterProvider,
    ProviderAuthenticationError,
    ProviderError,
    UnsupportedDeviceError,
)
from app.providers.mock import MockInverterProvider
from app.providers.registry import (
    ProviderAlreadyRegisteredError,
    ProviderRegistry,
    ProviderRegistryError,
    UnknownProviderError,
    build_default_registry,
)
from app.providers.smartess import SmartEssProvider

__all__ = [
    "BaseInverterProvider",
    "MockInverterProvider",
    "ProviderAlreadyRegisteredError",
    "ProviderAuthenticationError",
    "ProviderError",
    "ProviderRegistry",
    "ProviderRegistryError",
    "SmartEssProvider",
    "UnknownProviderError",
    "UnsupportedDeviceError",
    "build_default_registry",
]
