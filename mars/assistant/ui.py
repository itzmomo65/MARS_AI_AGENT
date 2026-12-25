"""Helper process: keyboard and mouse actions in one specific window."""

import json
import sys

CLICKABLE = {"Button", "Hyperlink", "MenuItem", "TabItem", "ListItem", "CheckBox", "RadioButton", "TreeItem", "ComboBox", "Edit"}


def choose(names: list[str], wanted: str) -> int:
    """Pick one element by name; refuse to guess between different ones."""
    wanted = wanted.casefold()
    exact = [i for i, name in enumerate(names) if name.casefold() == wanted]
    if exact:
        return exact[0]
    partial = [i for i, name in enumerate(names) if wanted in name.casefold()]
    if not partial:
        raise RuntimeError(f"I can't find '{wanted}' in that window")
    distinct = sorted({names[i] for i in partial})
    if len(distinct) > 1:
        raise RuntimeError("Several items match. Say the full name of one: " + "; ".join(distinct[:4]))
    return partial[0]


def escape(text: str) -> str:
    """send_keys treats these characters as commands unless braced."""
    return "".join("{%s}" % c if c in "{}()+^%~" else c for c in text)


def run(handle: int, action: str, value: str) -> str:
    from pywinauto import Desktop, keyboard, mouse
    import ctypes

    if ctypes.windll.user32.GetForegroundWindow() != handle:
        raise RuntimeError("The window changed, so I did nothing")
    window = Desktop(backend="uia").window(handle=handle)
    if action == "read":
        seen: list[str] = []
        for item in window.descendants():
            name = " ".join(item.window_text().split())[:80]
            if len(name) > 2 and name not in seen and item.is_visible():
                seen.append(name)
                if len(seen) == 20:
                    break
        return "; ".join(seen) if len(seen) >= 3 else ""
    if action == "search":
        boxes = [item for item in window.descendants()
                 if item.element_info.control_type in {"Edit", "ComboBox"} and "search" in item.window_text().casefold() and item.is_visible()]
        if not boxes:
            raise RuntimeError("I can't find a search box here. Click in it, then say type and your words")
        boxes[0].click_input()
        keyboard.send_keys("^a" + escape(value), with_spaces=True, pause=0.01)
        keyboard.send_keys("{ENTER}")
        return f"Searched for {value}."
    if action == "type":
        keyboard.send_keys(escape(value), with_spaces=True, pause=0.01)
        return "Typed."
    if action == "keys":
        keyboard.send_keys(value)
        return "Done."
    if action in {"mouse", "move"}:
        from ctypes import wintypes

        point = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        here = (point.x, point.y)
        if action == "move":
            dx, dy = (int(part) for part in value.split(","))
            mouse.move(coords=(here[0] + dx, here[1] + dy))
            return "Moved."
        {"click": mouse.click, "right": mouse.right_click, "double": mouse.double_click}[value](coords=here)
        return "Clicked."
    if action == "point":
        items = [item for item in window.descendants() if item.window_text() and item.is_visible()]
        found = items[choose([item.window_text() for item in items], value)]
        middle = found.rectangle().mid_point()
        mouse.move(coords=(middle.x, middle.y))
        return f"Pointer is on {found.window_text()}."
    if action == "scroll":
        middle = window.rectangle().mid_point()
        mouse.scroll(coords=(middle.x, middle.y), wheel_dist=-5 if value == "down" else 5)
        return f"Scrolled {value}."
    items = [
        item for item in window.descendants()
        if item.element_info.control_type in CLICKABLE and item.window_text() and item.is_visible()
    ]
    index = choose([item.window_text() for item in items], value)
    items[index].click_input()
    return f"Clicked {items[index].window_text()}."


if __name__ == "__main__":
    try:
        reply = {"ok": True, "message": run(int(sys.argv[1]), sys.argv[2], sys.argv[3])}
    except Exception as error:
        reply = {"ok": False, "message": str(error)[:300] or error.__class__.__name__}
    print(json.dumps(reply))
