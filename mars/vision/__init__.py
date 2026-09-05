"""Provider-independent, explicit vision analysis."""

from mars.vision.models import ImageFrame, VisionPermission, VisionRequest, VisionResult
from mars.vision.providers import MockVisionProvider, VisionProvider
from mars.vision.service import ScreenCapture, VisionLimits, VisionService, VisionValidationError
from mars.vision.real import OpenAICompatibleVisionProvider, VisionConfigurationError, WindowsScreenCapture
from mars.vision.tools import register_vision_tools

__all__ = [
    "ImageFrame", "MockVisionProvider", "VisionPermission", "VisionProvider",
    "VisionConfigurationError", "VisionLimits", "VisionRequest", "VisionResult", "VisionService", "VisionValidationError", "ScreenCapture", "WindowsScreenCapture", "OpenAICompatibleVisionProvider",
    "register_vision_tools",
]
