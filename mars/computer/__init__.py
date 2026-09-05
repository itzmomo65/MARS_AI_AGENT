"""Adapter-based computer interaction interfaces."""

from mars.computer.adapters import ComputerInteraction, ComputerInteractionError, ScreenCaptureProvider, UIElement
from mars.computer.tools import register_computer_tools, SwitchApplicationTool

__all__ = ["ComputerInteraction", "ComputerInteractionError", "ScreenCaptureProvider", "UIElement", "SwitchApplicationTool", "register_computer_tools"]
