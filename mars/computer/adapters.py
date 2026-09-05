"""UI automation, input, and screenshot boundaries with no GUI dependency."""

from dataclasses import dataclass
from typing import Any, Protocol


class ComputerInteractionError(RuntimeError):
    pass


@dataclass(frozen=True)
class UIElement:
    identifier: str
    name: str
    control_type: str
    enabled: bool = True
    bounds: tuple[int, int, int, int] | None = None


class UIAutomationAdapter(Protocol):
    def active_window(self) -> dict[str, Any]: ...
    def find_element(self, identifier: str) -> UIElement | None: ...
    def invoke(self, element: UIElement, action: str) -> dict[str, Any]: ...
    def enter_text(self, element: UIElement, text: str) -> dict[str, Any]: ...


class ScreenCaptureProvider(Protocol):
    def capture(self, max_bytes: int) -> dict[str, Any]: ...


class ComputerInteraction:
    def __init__(self, ui: UIAutomationAdapter, screen: ScreenCaptureProvider | None = None, max_actions: int = 5, max_input_length: int = 1000) -> None:
        self.ui = ui
        self.screen = screen
        self.max_actions = max_actions
        self.max_input_length = max_input_length
        self._actions = 0

    def active_window(self) -> dict[str, Any]:
        return self.ui.active_window()

    def invoke(self, identifier: str, action: str) -> dict[str, Any]:
        self._count_action()
        element = self.ui.find_element(identifier)
        if element is None:
            raise ComputerInteractionError("UI element was not found")
        if not element.enabled:
            raise ComputerInteractionError("UI element is disabled")
        if action not in {"invoke"}:
            raise ValueError("Unsupported UI action")
        return self.ui.invoke(element, action)

    def enter_text(self, identifier: str, text: str) -> dict[str, Any]:
        self._count_action()
        if not isinstance(text, str) or len(text) > self.max_input_length:
            raise ValueError("Text input exceeds the allowed limit")
        element = self.ui.find_element(identifier)
        if element is None or not element.enabled:
            raise ComputerInteractionError("Target UI element is unavailable")
        return self.ui.enter_text(element, text)

    def screenshot(self, max_bytes: int) -> dict[str, Any]:
        if self.screen is None:
            raise ComputerInteractionError("Screenshot provider is unavailable")
        return self.screen.capture(max_bytes)

    def _count_action(self) -> None:
        if self._actions >= self.max_actions:
            raise ComputerInteractionError("UI action limit reached")
        self._actions += 1
