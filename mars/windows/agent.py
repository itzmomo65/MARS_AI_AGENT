"""Provider-independent Windows agent boundary."""

from dataclasses import dataclass
import os
import platform
from typing import Any, Protocol


class WindowsCapabilityError(RuntimeError):
    pass


class WindowsAdapter(Protocol):
    def system_info(self) -> dict[str, Any]: ...
    def processes(self, limit: int) -> list[dict[str, Any]]: ...
    def process_info(self, process_id: int) -> dict[str, Any]: ...
    def windows(self, limit: int) -> list[dict[str, Any]]: ...
    def active_window(self) -> dict[str, Any]: ...
    def clipboard_text(self) -> str: ...


@dataclass(frozen=True)
class WindowsLimits:
    max_processes: int = 100
    max_windows: int = 100
    clipboard_enabled: bool = False


class UnavailableWindowsAdapter:
    def system_info(self) -> dict[str, Any]:
        return {
            "os": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        }

    def processes(self, limit: int) -> list[dict[str, Any]]:
        raise WindowsCapabilityError("Process inspection adapter is unavailable")

    def process_info(self, process_id: int) -> dict[str, Any]:
        raise WindowsCapabilityError("Process inspection adapter is unavailable")

    def windows(self, limit: int) -> list[dict[str, Any]]:
        raise WindowsCapabilityError("Window inspection adapter is unavailable")

    def active_window(self) -> dict[str, Any]:
        raise WindowsCapabilityError("Active-window adapter is unavailable")

    def clipboard_text(self) -> str:
        raise WindowsCapabilityError("Clipboard adapter is unavailable")


class WindowsAgent:
    def __init__(self, adapter: WindowsAdapter | None = None, limits: WindowsLimits | None = None) -> None:
        self.adapter = adapter or UnavailableWindowsAdapter()
        self.limits = limits or WindowsLimits()
        if self.limits.max_processes <= 0 or self.limits.max_windows <= 0:
            raise ValueError("Windows result limits must be positive")

    def get_system_info(self) -> dict[str, Any]:
        return self.adapter.system_info()

    def get_os_info(self) -> dict[str, Any]:
        info = self.adapter.system_info()
        return {key: info[key] for key in ("os", "release", "version") if key in info}

    def list_running_processes(self) -> list[dict[str, Any]]:
        return self.adapter.processes(self.limits.max_processes)[: self.limits.max_processes]

    def get_process_info(self, process_id: int) -> dict[str, Any]:
        if not isinstance(process_id, int) or process_id < 0:
            raise ValueError("process_id must be a non-negative integer")
        return self.adapter.process_info(process_id)

    def list_windows(self) -> list[dict[str, Any]]:
        return self.adapter.windows(self.limits.max_windows)[: self.limits.max_windows]

    def get_active_window(self) -> dict[str, Any]:
        return self.adapter.active_window()

    def get_clipboard_text(self) -> str:
        if not self.limits.clipboard_enabled:
            raise WindowsCapabilityError("Clipboard access is disabled")
        return self.adapter.clipboard_text()
