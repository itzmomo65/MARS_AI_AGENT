"""Local-only desktop application boundary for the optional MARS frontend."""

from mars.desktop.application import MarsApplication, create_application
from mars.desktop.server import create_server, serve

__all__ = ["MarsApplication", "create_application", "create_server", "serve"]
