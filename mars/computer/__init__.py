"""Adapter-based computer interaction interfaces."""

from mars.computer.adapters import ComputerInteraction, ComputerInteractionError, ScreenCaptureProvider, UIElement
from mars.computer.tools import register_computer_tools

__all__ = ["ComputerInteraction", "ComputerInteractionError", "ScreenCaptureProvider", "UIElement", "register_computer_tools"]
