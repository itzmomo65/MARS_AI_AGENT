"""Run a finished project. Only the Run button calls this, never a voice or a model."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from zlib import crc32


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        return

    def send_head(self):
        parts = self.translate_path(self.path).casefold().replace("\\", "/").split("/")
        if ".mars" in parts or parts[-1].startswith(".env") or not self.headers.get("Host", "").startswith("127.0.0.1:"):
            self.send_error(404)
            return None
        return super().send_head()


class Runner:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.log: Path | None = None
        self._sites: dict[str, ThreadingHTTPServer] = {}

    def site(self, ident: str, folder: Path) -> str:
        """Serve a web project on its own address, apart from MARS, so it can save data."""
        if ident not in self._sites:
            handler = partial(_Quiet, directory=str(folder))
            port = 8800 + crc32(ident.encode()) % 180  # The same address each time keeps saved data.
            try:
                server = ThreadingHTTPServer(("127.0.0.1", port), handler)
            except OSError:
                server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            Thread(target=server.serve_forever, daemon=True).start()
            self._sites[ident] = server
        return f"http://127.0.0.1:{self._sites[ident].server_address[1]}/index.html"

    def start(self, folder: Path, entry: str, wait: float = 15.0) -> str:
        self.stop()
        self.log = folder / ".mars" / "run.log"
        # The program gets no API keys from MARS's environment.
        env = {k: v for k, v in os.environ.items() if not any(word in k.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD"))}
        env["PYTHONIOENCODING"] = "utf-8"
        with self.log.open("wb") as output:
            self.process = subprocess.Popen([sys.executable, entry], cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                            stdout=output, stderr=subprocess.STDOUT)
        try:
            code = self.process.wait(wait)
        except subprocess.TimeoutExpired:
            return f"{entry} is still running. Press Stop to end it.\n{self.output()}"
        return f"{entry} finished with exit code {code}.\n{self.output()}"

    def output(self) -> str:
        try:
            return self.log.read_bytes()[-6000:].decode("utf-8", errors="replace") if self.log else ""
        except OSError:
            return ""

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait(5)
