import unittest

from mars.tools.base import ToolStatus
from mars.tools.builtin import create_default_registry
from mars.vision import ImageFrame, MockVisionProvider, VisionPermission, VisionService, VisionValidationError
from mars.vision.service import VisionLimits
from mars.vision.tools import register_vision_tools


class FailingVisionProvider:
    name = "failing_vision"
    def analyze(self, request):
        raise RuntimeError("provider failure")


class VisionTests(unittest.TestCase):
    def frame(self, **changes):
        values = {"data": b"image", "format": "png", "width": 100, "height": 80}
        values.update(changes)
        return ImageFrame(**values)

    def test_mock_provider_and_successful_analysis(self):
        provider = MockVisionProvider("A test image")
        service = VisionService(provider, permission=VisionPermission.ALLOWED)
        result = service.analyze_frame(self.frame(), "What is shown?")
        self.assertTrue(result.success)
        self.assertEqual(result.summary, "A test image")
        self.assertEqual(len(provider.requests), 1)

    def test_permission_and_image_validation(self):
        service = VisionService(MockVisionProvider())
        self.assertFalse(service.analyze_frame(self.frame()).success)
        allowed = VisionService(MockVisionProvider(), permission=VisionPermission.ALLOWED, limits=VisionLimits(max_image_bytes=2, max_width=10, max_height=10))
        with self.assertRaises(VisionValidationError): allowed.validate_image(self.frame())
        with self.assertRaises(VisionValidationError): allowed.validate_image(self.frame(data=b"x", width=20))
        with self.assertRaises(VisionValidationError): VisionService(MockVisionProvider(), permission=VisionPermission.ALLOWED).validate_image(self.frame(format="gif"))

    def test_tool_registry_and_no_memory_creation(self):
        registry = create_default_registry()
        service = VisionService(MockVisionProvider(), permission=VisionPermission.DISABLED)
        register_vision_tools(registry, service)
        result = registry.get("inspect_screen").execute({}, None)
        self.assertEqual(result.status, ToolStatus.FAILURE)
        self.assertFalse(hasattr(service, "memory_store"))

    def test_provider_failure_is_not_hidden(self):
        service = VisionService(FailingVisionProvider(), permission=VisionPermission.ALLOWED)
        with self.assertRaises(RuntimeError): service.analyze_frame(self.frame())


if __name__ == "__main__": unittest.main()
