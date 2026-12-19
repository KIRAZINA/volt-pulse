"""Provider registry and factory."""

from __future__ import annotations

from collections.abc import Callable

from app.core.config import Settings
from app.providers.base import BaseInverterProvider

ProviderFactory = Callable[[], BaseInverterProvider]


class ProviderRegistryError(Exception):
    """Base class for provider registry errors."""


class ProviderAlreadyRegisteredError(ProviderRegistryError, ValueError):
    """Raised when registering a name that already exists."""


class UnknownProviderError(ProviderRegistryError, LookupError):
    """Raised when no provider is registered under the requested name."""


def _normalize_name(name: str) -> str:
    normalized = name.strip().lower()
    if not normalized:
        raise ValueError("Provider name must not be empty.")
    return normalized


class ProviderRegistry:
    """Case-insensitive name-to-factory registry for inverter providers."""

    def __init__(self) -> None:
        self._factories: dict[str, ProviderFactory] = {}

    def register(self, name: str, factory: ProviderFactory, *, replace: bool = False) -> None:
        """Register ``factory`` under ``name``, ignoring case and outer whitespace."""
        key = _normalize_name(name)
        if not callable(factory):
            raise TypeError("Provider factory must be callable.")
        if key in self._factories and not replace:
            raise ProviderAlreadyRegisteredError(
                f"Provider {key!r} is already registered. Pass replace=True to overwrite it."
            )
        self._factories[key] = factory

    def unregister(self, name: str) -> None:
        """Remove a registered provider, raising if it is unknown."""
        key = _normalize_name(name)
        if key not in self._factories:
            raise UnknownProviderError(self._unknown_message(name))
        del self._factories[key]

    def get(self, name: str) -> BaseInverterProvider:
        """Create and return the provider registered under ``name``."""
        key = name.strip().lower()
        try:
            factory = self._factories[key]
        except KeyError:
            raise UnknownProviderError(self._unknown_message(name)) from None
        return factory()

    def names(self) -> tuple[str, ...]:
        """Return registered provider names in sorted order."""
        return tuple(sorted(self._factories))

    def _unknown_message(self, name: str) -> str:
        available = ", ".join(self.names()) or "<none>"
        return f"Unknown provider {name!r}. Available providers: {available}."

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.strip().lower() in self._factories

    def __len__(self) -> int:
        return len(self._factories)


def build_default_registry(settings: Settings | None = None) -> ProviderRegistry:
    """Create a registry containing the providers shipped with volt-pulse.

    ``SmartEssProvider`` is registered as a shared instance so its cached auth
    session is reused across polls until near expiry.
    """
    from app.providers.mock import MockInverterProvider
    from app.providers.smartess import SmartEssProvider

    registry = ProviderRegistry()
    registry.register(MockInverterProvider.name, MockInverterProvider)
    smartess_provider = SmartEssProvider(settings=settings)
    registry.register(SmartEssProvider.name, lambda: smartess_provider)
    return registry
