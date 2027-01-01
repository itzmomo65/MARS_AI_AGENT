"""Find a chat in WhatsApp on this PC by name and put a message in it."""

import json
from time import sleep

from mars.assistant import desktop


def draft(name: str, body: str) -> tuple[int, str]:
    """Open the chat and type the message. Nothing is sent. Returns the window and chat name."""
    desktop.launch("whatsapp:")
    for _ in range(20):
        sleep(0.5)
        handle, title = desktop.foreground_window()
        if "whatsapp" in title.casefold():
            break
    else:
        raise RuntimeError("WhatsApp did not open. Is the WhatsApp app installed and signed in?")
    sleep(1.5)
    chat = desktop.interact(handle, "chat", name)
    desktop.interact(handle, "message", json.dumps({"name": name, "body": body}))
    return handle, chat
