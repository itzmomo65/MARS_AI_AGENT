"""UI automation, input, and screenshot boundaries with no GUI dependency."""

from dataclasses import dataclass
from time import monotonic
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
    def activate_application(self, application: str) -> dict[str, Any]: ...


class ScreenCaptureProvider(Protocol):
    def capture(self, max_bytes: int) -> dict[str, Any]: ...


class ComputerInteraction:
    def __init__(self, ui: UIAutomationAdapter, screen: ScreenCaptureProvider | None = None, max_actions: int = 5, max_input_length: int = 1000, allowed_applications: frozenset[str] = frozenset(), max_action_seconds: float = 10.0) -> None:
        self.ui = ui
        self.screen = screen
        self.max_actions = max_actions
        self.max_input_length = max_input_length
        self.allowed_applications = frozenset(item.lower() for item in allowed_applications)
        self.max_action_seconds = max_action_seconds
        self._actions = 0
        if max_actions <= 0 or max_input_length <= 0 or max_action_seconds <= 0:
            raise ValueError("Computer interaction limits must be positive")

    def active_window(self) -> dict[str, Any]:
        return self.ui.active_window()

    def invoke(self, identifier: str, action: str) -> dict[str, Any]:
        self._require_approved_active_application()
        self._count_action()
        element = self.ui.find_element(identifier)
        if element is None:
            raise ComputerInteractionError("UI element was not found")
        if not element.enabled:
            raise ComputerInteractionError("UI element is disabled")
        if action not in {"invoke"}:
            raise ValueError("Unsupported UI action")
        return self._bounded_call(lambda: self.ui.invoke(element, action))

    def enter_text(self, identifier: str, text: str) -> dict[str, Any]:
        self._require_approved_active_application()
        self._count_action()
        if not isinstance(text, str) or len(text) > self.max_input_length:
            raise ValueError("Text input exceeds the allowed limit")
        element = self.ui.find_element(identifier)
        if element is None or not element.enabled:
            raise ComputerInteractionError("Target UI element is unavailable")
        return self._bounded_call(lambda: self.ui.enter_text(element, text))

    def inspect_element(self, identifier: str) -> dict[str, Any]:
        """Return bounded semantic metadata for an element in an approved app."""
        self._require_approved_active_application()
        if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 256:
            raise ValueError("UI element identifier is invalid")
        element = self.ui.find_element(identifier)
        if element is None:
            raise ComputerInteractionError("UI element was not found")
        return {"identifier": element.identifier, "name": element.name, "control_type": element.control_type, "enabled": element.enabled, "bounds": element.bounds}

    def screenshot(self, max_bytes: int) -> dict[str, Any]:
        if self.screen is None:
            raise ComputerInteractionError("Screenshot provider is unavailable")
        return self.screen.capture(max_bytes)

    def switch_application(self, application: str) -> dict[str, Any]:
        """Bring one configured application forward through the injected adapter."""
        self._count_action()
        normalized = self._approved_name(application)
        try:
            return self._bounded_call(lambda: self.ui.activate_application(normalized))
        except AttributeError as error:
            raise ComputerInteractionError("Application switching adapter is unavailable") from error

    def _require_approved_active_application(self) -> None:
        if not self.allowed_applications:
            return
        window = self.ui.active_window()
        candidate = window.get("application") or window.get("application_id") or window.get("process_name")
        if not isinstance(candidate, str) or candidate.lower() not in self.allowed_applications:
            raise ComputerInteractionError("Active application is not approved for interaction")

    def _approved_name(self, application: str) -> str:
        if not isinstance(application, str) or not application.strip():
            raise ValueError("Application identifier is required")
        normalized = application.strip().lower()
        if normalized not in self.allowed_applications:
            raise ComputerInteractionError("Application is not allowlisted")
        return normalized

    def _count_action(self) -> None:
        if self._actions >= self.max_actions:
            raise ComputerInteractionError("UI action limit reached")
        self._actions += 1

    def _bounded_call(self, action: Any) -> dict[str, Any]:
        started = monotonic()
        result = action()
        if monotonic() - started > self.max_action_seconds:
            raise ComputerInteractionError("UI action time limit exceeded")
        return result
