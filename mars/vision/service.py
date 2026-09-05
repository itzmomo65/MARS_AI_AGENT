"""Permission-gated, bounded, ephemeral vision orchestration."""

from dataclasses import dataclass

from mars.vision.models import ImageFrame, VisionPermission, VisionRequest, VisionResult
from mars.vision.providers import VisionProvider


class VisionValidationError(ValueError):
    pass


@dataclass(frozen=True)
class VisionLimits:
    max_image_bytes: int = 5_000_000
    max_width: int = 4096
    max_height: int = 4096
    supported_formats: frozenset[str] = frozenset({"png", "jpeg", "jpg", "webp"})


class ScreenCapture:
    """Explicit capture adapter; implementations must not monitor continuously."""

    def capture(self) -> ImageFrame:
        raise NotImplementedError("No screen capture adapter configured")


class VisionService:
    def __init__(
        self,
        provider: VisionProvider,
        capture: ScreenCapture | None = None,
        *,
        permission: VisionPermission = VisionPermission.DISABLED,
        limits: VisionLimits | None = None,
    ) -> None:
        self.provider = provider
        self.capture = capture
        self.permission = permission
        self.limits = limits or VisionLimits()

    def inspect_screen(self, prompt: str = "Describe the visible content.") -> VisionResult:
        if self.permission != VisionPermission.ALLOWED:
            return VisionResult(False, provider=self.provider.name, error="Screen capture permission is disabled")
        if self.capture is None:
            return VisionResult(False, provider=self.provider.name, error="No screen capture adapter configured")
        frame = self.capture.capture()
        self.validate_image(frame)
        return self.provider.analyze(VisionRequest(frame, prompt))

    def analyze_frame(self, frame: ImageFrame, prompt: str = "Describe the visible content.") -> VisionResult:
        if self.permission != VisionPermission.ALLOWED:
            return VisionResult(False, provider=self.provider.name, error="Vision permission is disabled")
        self.validate_image(frame)
        return self.provider.analyze(VisionRequest(frame, prompt))

    def validate_image(self, frame: ImageFrame) -> None:
        if not isinstance(frame.data, bytes) or not frame.data:
            raise VisionValidationError("Image data is empty")
        image_format = frame.format.lower().lstrip(".")
        if image_format not in self.limits.supported_formats:
            raise VisionValidationError("Image format is not supported")
        if len(frame.data) > self.limits.max_image_bytes:
            raise VisionValidationError("Image exceeds the maximum size")
        if frame.width <= 0 or frame.height <= 0:
            raise VisionValidationError("Image dimensions must be positive")
        if frame.width > self.limits.max_width or frame.height > self.limits.max_height:
            raise VisionValidationError("Image dimensions exceed the configured limits")
