"""Local-only desktop application boundary for the optional MARS frontend."""

from mars.desktop.application import MarsApplication, create_application
from mars.desktop.server import serve

__all__ = ["MarsApplication", "create_application", "serve"]
