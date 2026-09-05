"""Replaceable vision provider boundary and deterministic mock."""

from typing import Protocol

from mars.vision.models import VisionRequest, VisionResult


class VisionProvider(Protocol):
    name: str

    def analyze(self, request: VisionRequest) -> VisionResult: ...


class MockVisionProvider:
    name = "mock_vision"

    def __init__(self, summary: str = "Mock visual analysis.") -> None:
        self.summary = summary
        self.requests: list[VisionRequest] = []

    def analyze(self, request: VisionRequest) -> VisionResult:
        self.requests.append(request)
        return VisionResult(
            success=True,
            summary=self.summary,
            detected_elements=({"type": "image", "width": request.image.width, "height": request.image.height},),
            provider=self.name,
        )
