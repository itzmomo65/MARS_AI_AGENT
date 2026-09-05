"""Dependency-free, loopback-only JSON API for the optional desktop UI."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any

from mars.desktop.application import MarsApplication, create_application


class _Handler(BaseHTTPRequestHandler):
    application: MarsApplication
    max_body_bytes = 32_768

    def log_message(self, _format: str, *_args: object) -> None:
        # Request logging can contain user content; keep the local API quiet.
        return

    def _send(self, status: int, payload: object) -> None:
        encoded = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > self.max_body_bytes:
            raise ValueError("Request body is too large")
        value = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(value, dict):
            raise ValueError("JSON body must be an object")
        return value

    def do_GET(self) -> None:
        try:
            if self.path == "/api/status": self._send(200, self.application.status())
            elif self.path == "/api/llm/status": self._send(200, self.application.providers.status())
            elif self.path == "/api/voice/status": self._send(200, self.application.voice_status())
            elif self.path == "/api/tasks": self._send(200, self.application.list_tasks())
            else: self._send(404, {"error": "Not found"})
        except Exception as error:
            self._send(400, {"error": str(error)})

    def do_POST(self) -> None:
        try:
            body = self._body()
            if self.path == "/api/chat": result = self.application.chat(body.get("message", ""))
            elif self.path == "/api/tasks": result = self.application.create_task(body.get("request", ""))
            elif self.path.endswith("/cancel") and self.path.startswith("/api/tasks/"):
                result = self.application.cancel_task(self.path.split("/")[3])
            elif self.path.endswith("/approve") and self.path.startswith("/api/confirmations/"):
                result = self.application.confirm_task(self.path.split("/")[3], True)
            elif self.path.endswith("/deny") and self.path.startswith("/api/confirmations/"):
                result = self.application.confirm_task(self.path.split("/")[3], False)
            elif self.path.endswith("/confirm") and self.path.startswith("/api/tasks/"):
                result = self.application.confirm_task(self.path.split("/")[3], body.get("approved"))
            elif self.path == "/api/llm/connect-openai": result = self.application.connect_openai()
            elif self.path == "/api/llm/disconnect-openai": result = self.application.disconnect_openai()
            elif self.path == "/api/voice/test": result = {"message": self.application.voice_test()}
            else:
                self._send(404, {"error": "Not found"}); return
            self._send(200, result)
        except (ValueError, KeyError, RuntimeError) as error:
            self._send(400, {"error": str(error)})


def serve(application: MarsApplication | None = None, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Desktop API must bind to a loopback address")
    handler = type("MarsDesktopHandler", (_Handler,), {"application": application or create_application()})
    ThreadingHTTPServer((host, port), handler).serve_forever()
