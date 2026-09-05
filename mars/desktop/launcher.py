"""Optional visible native shell for the loopback-only MARS desktop UI."""

from threading import Thread
import webbrowser

from mars.desktop.server import create_server


def main() -> int:
    server = create_server()
    thread = Thread(target=server.serve_forever, name="mars-loopback-api", daemon=True)
    thread.start()
    url = "http://127.0.0.1:8765/"
    try:
        try:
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
