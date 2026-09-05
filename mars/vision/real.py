"""Optional real Windows capture and OpenAI-compatible vision provider."""

import base64
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from mars.vision.models import ImageFrame, VisionRequest, VisionResult
from mars.vision.service import ScreenCapture


class VisionConfigurationError(RuntimeError):
    pass


class WindowsScreenCapture(ScreenCapture):
    """One-shot primary-screen capture using optional Pillow."""

    def __init__(self) -> None:
        try:
            from PIL import ImageGrab
        except ImportError as error:
            raise VisionConfigurationError("Pillow is required for Windows screen capture") from error
        self._image_grab = ImageGrab

    def capture(self) -> ImageFrame:
        image = self._image_grab.grab(all_screens=False)
        from io import BytesIO
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return ImageFrame(buffer.getvalue(), "png", image.width, image.height)


class OpenAICompatibleVisionProvider:
    name = "openai_compatible_vision"

    def __init__(self, *, model: str, base_url: str, api_key: str | None, timeout: float = 30.0) -> None:
        parsed = urlparse(base_url)
        if not model.strip() or parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise VisionConfigurationError("Vision model and HTTP base URL are required")
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    def analyze(self, request: VisionRequest) -> VisionResult:
        encoded = base64.b64encode(request.image.data).decode("ascii")
        payload = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": request.prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/{request.image.format};base64,{encoded}"}},
                ],
            }],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            response = urlopen(Request(f"{self.base_url}/chat/completions", data=json.dumps(payload).encode(), headers=headers, method="POST"), timeout=self.timeout)
            with response:
                result = json.loads(response.read().decode())
            content = result["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError
            return VisionResult(True, summary=content, provider=self.name)
        except (HTTPError, URLError, OSError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            raise VisionConfigurationError("Vision provider request failed or returned malformed data") from None
