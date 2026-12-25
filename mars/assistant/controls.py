"""Spoken phrases for keyboard and mouse actions, matched exactly."""

import re

# phrase: (send_keys sequence, needs a "yes" every time)
KEYS = {
    "copy": ("^c", False), "select all": ("^a", False), "undo": ("^z", False), "redo": ("^y", False),
    "new tab": ("^t", False), "next tab": ("^{TAB}", False), "previous tab": ("^+{TAB}", False),
    "go back": ("%{LEFT}", False), "go forward": ("%{RIGHT}", False), "refresh": ("{F5}", False),
    "switch window": ("%{TAB}", False), "show desktop": ("{VK_LWIN down}d{VK_LWIN up}", False),
    "zoom in": ("^{+}", False), "zoom out": ("^-", False),
    "press tab": ("{TAB}", False), "press escape": ("{ESC}", False), "press space": ("{SPACE}", False),
    "backspace": ("{BACKSPACE}", False), "page up": ("{PGUP}", False), "page down": ("{PGDN}", False),
    "arrow up": ("{UP}", False), "arrow down": ("{DOWN}", False),
    "arrow left": ("{LEFT}", False), "arrow right": ("{RIGHT}", False),
    # These can send, remove, overwrite or close something.
    "press enter": ("{ENTER}", True), "press delete": ("{DELETE}", True), "paste": ("^v", True),
    "cut": ("^x", True), "save": ("^s", True), "close tab": ("^w", True), "close window": ("%{F4}", True),
}
MOVES = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}


def parse(text: str) -> tuple[str, str, str, bool] | None:
    """Return (helper action, value, description, always confirm)."""
    text = re.sub(r"^press (?:the )?(.+?)(?: key)?$", r"press \1", text)
    if text.removeprefix("press ") in KEYS and text not in KEYS:
        text = text.removeprefix("press ")
    if text in KEYS:
        keys, risky = KEYS[text]
        return "keys", keys, text, risky
    button = {"click": "click", "left click": "click", "right click": "right", "double click": "double"}.get(text)
    if button:
        return "mouse", button, f"{text} at the pointer", False
    spot = re.fullmatch(r"(?:move )?(?:the )?(?:mouse|cursor|pointer) (?:to )?(?:the )?(center|centre|middle|top left|top right|bottom left|bottom right)(?: of (?:the )?screen)?", text)
    if spot:
        return "spot", {"centre": "center", "middle": "center"}.get(spot[1], spot[1]), text, False
    move = re.fullmatch(r"(?:move (?:the |my )?(?:mouse|cursor|pointer)?|(?:mouse|cursor|pointer)) ?(?:to )?(?:the )?(up|down|left|right)(?:wards?| side)?(?: (?:by )?(\d{1,4}))?(?: pixels?)?( a little| a bit| a lot)?", text)
    if move:
        step = int(move[2]) if move[2] else {" a little": 40, " a bit": 40, " a lot": 500, None: 200}[move[3]]
        x, y = MOVES[move[1]]
        return "move", f"{x * step},{y * step}", text, False
    target = re.fullmatch(r"move (?:the )?(?:mouse|cursor|pointer) to (?:the )?(.+)", text)
    if target:
        return "point", target[1], text, False
    return None
