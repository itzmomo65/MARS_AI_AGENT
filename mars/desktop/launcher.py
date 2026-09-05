"""Optional visible native shell for the loopback-only MARS desktop UI."""

from threading import Thread
import argparse
from urllib.request import urlopen
import webbrowser

from mars.desktop.server import create_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch the local MARS desktop shell")
    parser.add_argument("--smoke-test", action="store_true", help="Verify the bundled loopback API and UI assets without opening a window")
    args = parser.parse_args(argv)
    server = create_server(port=0)
    thread = Thread(target=server.serve_forever, name="mars-loopback-api", daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        if args.smoke_test:
            with urlopen(f"{url}api/status", timeout=5) as response:
                if response.status != 200:
                    raise RuntimeError("MARS API smoke test failed")
            with urlopen(url, timeout=5) as response:
                if response.status != 200 or b"root" not in response.read():
                    raise RuntimeError("MARS desktop asset smoke test failed")
            print("MARS desktop smoke test passed")
            return 0
        try:
            # pywebview's Windows host dynamically imports ``clr``. Import it
            # here as well so frozen builds include pythonnet's extension and
            # its packaging hooks collect the required runtime assets.
            import clr  # type: ignore[import-not-found]
            import webview  # optional: Windows WebView host, never loaded for CLI/API use
        except ImportError:
            webbrowser.open(url)
            input("MARS is open in your browser. Press Enter to stop it. ")
        else:
            webview.create_window("MARS", url, width=1200, height=800, min_size=(900, 600))
            webview.start()
    finally:
        server.shutdown(); server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
