"""Adapter-based computer interaction interfaces."""

from mars.computer.adapters import ComputerInteraction, ComputerInteractionError, ScreenCaptureProvider, UIElement
from mars.computer.tools import register_computer_tools, InspectUiElementTool, ListApprovedApplicationsTool, SwitchApplicationTool

__all__ = ["ComputerInteraction", "ComputerInteractionError", "ScreenCaptureProvider", "UIElement", "InspectUiElementTool", "ListApprovedApplicationsTool", "SwitchApplicationTool", "register_computer_tools"]
