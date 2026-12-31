"""Dependency-free, loopback-only JSON API for the optional desktop UI."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json
from pathlib import Path
import sys
from typing import Any
from urllib.parse import urlparse

from mars.desktop.application import MarsApplication, create_application
from mars.paths import application_data_dir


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

    def _page(self, name: str = "page.html", kind: str = "text/html") -> None:
        encoded = (Path(__file__).resolve().parents[1] / "workspace" / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("X-Frame-Options", "SAMEORIGIN")  # The desktop shows the workspace inside it.
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        large = {"/api/workspace/send": 9_000_000, "/api/workspace/save": 2_000_000, "/api/workspace/desktop": 2_000_000}  # Pictures and edited files.
        limit = large.get(self.path, self.max_body_bytes)
        if length < 0 or length > limit:
            raise ValueError("Request body is too large")
        value = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(value, dict):
            raise ValueError("JSON body must be an object")
        return value

    def _trusted(self) -> bool:
        """Refuse other websites in the browser that try to command MARS."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        local = urlparse(f"//{host}").hostname in {"127.0.0.1", "localhost", "::1"}
        return local and (origin is None or origin == f"http://{host}")

    def do_GET(self) -> None:
        if not self._trusted():
            self._send(403, {"error": "Forbidden"}); return
        try:
            if self.path == "/api/status": self._send(200, self.application.status())
            elif self.path == "/api/llm/status": self._send(200, self.application.providers.status())
            elif self.path == "/api/voice/status": self._send(200, self.application.voice_status())
            elif self.path == "/api/tasks": self._send(200, self.application.list_tasks())
            elif self.path == "/api/history": self._send(200, self.application.history.items())
            elif self.path == "/api/health": self._send(200, self.application.health())
            elif self.path == "/api/workflows": self._send(200, self.application.list_workflows())
            elif self.path == "/api/schedules": self._send(200, self.application.list_schedules())
            elif self.path == "/api/notifications": self._send(200, self.application.notifications())
            elif self.path == "/workspace": self._page()
            elif self.path == "/desktop": self._page("desktop.html")
            elif self.path.startswith("/vs/"): self._editor_file(self.path[4:].split("?")[0])
            elif self.path == "/neurons.js": self._page("neurons.js", "application/javascript")
            elif self.path == "/blueprint.js": self._page("blueprint.js", "application/javascript")
            elif self.path == "/bench.js": self._page("bench.js", "application/javascript")
            elif self.path == "/sheet3d.js": self._page("sheet3d.js", "application/javascript")
            elif self.path == "/sim.js": self._page("sim.js", "application/javascript")
            elif self.path == "/api/workspace/state": self._send(200, self.application.workspace.state())
            elif self.path == "/" or self.path == "/index.html": self._static("index.html")
            elif self.path.startswith("/assets/"): self._static(self.path.lstrip("/"))
            else: self._send(404, {"error": "Not found"})
        except Exception as error:
            try:
                diagnostic = application_data_dir().parent / "desktop-api-error.log"
                diagnostic.parent.mkdir(parents=True, exist_ok=True)
                diagnostic.write_text(f"{self.path}: {type(error).__name__}: {str(error)[:500]}\n", encoding="utf-8")
            except OSError:
                pass
            self._send(400, {"error": str(error)})

    def _editor_file(self, relative: str) -> None:
        """The code editor from VS Code (Monaco), kept with MARS so it works with no internet."""
        root = (Path(__file__).resolve().parents[1] / "workspace" / "vs").resolve()
        candidate = (root / relative).resolve()
        if root not in candidate.parents or not candidate.is_file():
            self._send(404, {"error": "Not found"}); return
        kind = {".js": "application/javascript", ".css": "text/css", ".ttf": "font/ttf"}.get(candidate.suffix, "text/plain")
        encoded = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "max-age=86400")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _static(self, relative: str) -> None:
        bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
        root = bundle_root / "desktop" / "frontend" / "dist"
        candidate = (root / relative).resolve()
        if root not in candidate.parents or not candidate.is_file():
            self._send(404, {"error": "Desktop asset not found"}); return
        content_type = "text/html; charset=utf-8" if candidate.suffix == ".html" else ("text/css; charset=utf-8" if candidate.suffix == ".css" else "application/javascript; charset=utf-8")
        encoded = candidate.read_bytes(); self.send_response(200); self.send_header("Content-Type", content_type); self.send_header("Content-Length", str(len(encoded))); self.end_headers(); self.wfile.write(encoded)

    def do_POST(self) -> None:
        if not self._trusted():
            self._send(403, {"error": "Forbidden"}); return
        try:
            body = self._body()
            if self.path.startswith("/api/workspace/"):
                # A custom header means no other web page can send this unnoticed.
                if self.headers.get("X-MARS") != "1":
                    self._send(403, {"error": "Forbidden"}); return
                try:
                    result = self.application.workspace.api(self.path.rsplit("/", 1)[1], body)
                except OSError as error:
                    raise RuntimeError(str(error)) from error
            elif self.path == "/api/chat": result = self.application.chat(body.get("message", ""))
            elif self.path == "/api/chat/stream":
                self.send_response(200); self.send_header("Content-Type", "text/event-stream; charset=utf-8"); self.send_header("Cache-Control", "no-cache"); self.send_header("Connection", "close"); self.end_headers()
                sentence = ""

                def safe_chunks():
                    # Headers are already sent, so report errors inside the stream.
                    try:
                        yield from self.application.chat_stream(body.get("message", ""))
                    except (ValueError, KeyError, RuntimeError) as error:
                        yield f"Error: {error}"

                for chunk in safe_chunks():
                    payload = json.dumps({"text": chunk}, ensure_ascii=False).encode("utf-8")
                    self.wfile.write(b"data: " + payload + b"\n\n"); self.wfile.flush()
                    sentence += chunk
                    while any(mark in sentence for mark in ".!?\n"):
                        cut = min((sentence.find(mark) for mark in ".!?\n" if sentence.find(mark) >= 0), default=-1) + 1
                        self.application.speak_stream_sentence(sentence[:cut]); sentence = sentence[cut:]
                if sentence.strip(): self.application.speak_stream_sentence(sentence)
                self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
                return
            elif self.path == "/api/voice/stop":
                self.application.stop_talking(); result = {"stopped": True}
            elif self.path == "/api/history/clear":
                self.application.history.clear(); result = {"cleared": True}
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
            elif self.path == "/api/voice/test": result = self.application.voice_test()
            elif self.path == "/api/shutdown":
                # Loopback-only explicit exit for background mode. The
                # listener is stopped before the server is shut down.
                if self.application.hands_free_service is not None:
                    self.application.hands_free_service.stop()
                shutdown_event = getattr(self.application, "background_shutdown_event", None)
                if shutdown_event is not None:
                    shutdown_event.set()
                result = {"stopping": True}
                self._send(200, result)
                Thread(target=self.server.shutdown, daemon=True).start()
                return
            else:
                self._send(404, {"error": "Not found"}); return
            self._send(200, result)
        except (ValueError, KeyError, RuntimeError) as error:
            self._send(400, {"error": str(error)})


def create_server(application: MarsApplication | None = None, *, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Desktop API must bind to a loopback address")
    handler = type("MarsDesktopHandler", (_Handler,), {"application": application or create_application()})
    return ThreadingHTTPServer((host, port), handler)


def serve(application: MarsApplication | None = None, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    create_server(application, host=host, port=port).serve_forever()
