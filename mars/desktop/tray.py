"""A notification-area icon for running MARS without a window."""

import webbrowser


def run(url: str, stop_talking, shutdown_event) -> None:
    """Block until the owner chooses Exit (or MARS is shut down)."""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError:
        shutdown_event.wait()
        return
    image = Image.new("RGB", (64, 64), (17, 24, 39))
    ImageDraw.Draw(image).ellipse((12, 12, 52, 52), fill=(220, 90, 50))

    def leave(icon, _item=None) -> None:
        shutdown_event.set()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Open MARS", lambda *_: webbrowser.open(url), default=True),
        pystray.MenuItem("Stop talking", lambda *_: stop_talking()),
        pystray.MenuItem("Exit MARS", leave),
    )
    icon = pystray.Icon("MARS", image, "MARS is listening", menu)

    def watch(started) -> None:
        started.visible = True
        shutdown_event.wait()
        started.stop()

    icon.run(setup=watch)
