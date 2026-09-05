"""Explicit application-level background runtime; never an installed Windows service."""

from mars.service.runtime import BackgroundService, ServiceHealth, ServiceState

__all__ = ["BackgroundService", "ServiceHealth", "ServiceState"]
