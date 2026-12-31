"""Exact voice commands for projects, tabs, scrolling and the page in front.

These need no model, so they act at once and are never misunderstood.
"""

import difflib
import re

NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
MARS_ASKED = re.compile(r"(?i)(?:\bmars\b[,!:].{0,160}?(?:\?|help|a hand))|(?:(?:help|a hand)[^.?!]{0,30}\bmars\b)")
CHANGE = re.compile(r"^(?:add|change|fix|update|upgrade|improve|remove|finish|complete|redesign|style|make it|make the|make this|give it)\b")


def find_project(projects: list[dict], wanted: str) -> dict | None:
    """By name, forgiving misheard letters."""
    plain = lambda text: " ".join(re.findall(r"[a-z0-9]+", text.casefold().replace("to-do", "todo").replace("to do", "todo")))
    want = plain(wanted)
    if not want:
        return None
    for project in projects:
        if want in {plain(project["name"]), plain(project["id"])}:
            return project
    for project in projects:
        if all(word in plain(project["name"] + " " + project["id"]).split() for word in want.split()):
            return project
    close = difflib.get_close_matches(want, [plain(p["name"]) for p in projects], n=1, cutoff=0.7)
    return next((p for p in projects if close and plain(p["name"]) == close[0]), None)


def projects_command(space, said: str) -> str | None:
    projects = space.store.list()
    if re.fullmatch(r"(?:open|show|show me|go to)(?: a| the| my| all)? projects?(?: list| folder)?", said):
        space._screen_do("desk", "library")
        names = ", ".join(p["name"] for p in projects[:6])
        return f"Which one, Boss? I have {names}." if names else "There are no projects yet, Boss."
    if re.fullmatch(r"(?:unlock|leave|close)(?: the| this)? project", said):
        space.locked = ""
        return "Unlocked, Boss."
    if found := re.fullmatch(r"rename(?: the| this| my)?(?: current)? (?:project|folder)(?: name)?(?: (?!to )(.+?))? (?:to|as) (.+)", said):
        meta = find_project(projects, found[1]) if found[1] else next((p for p in projects if p["id"] == space.current), None)
        if not meta:
            return "Which project should I rename, Boss?"
        return space.rename_project(meta["id"], found[2])
    if found := re.fullmatch(r"(?:continue|finish|complete|resume)(?: with| on)?(?: this| the| my| our)(?: current)? project(?: and)?(.*)", said):
        if not space.current or not any(p["id"] == space.current for p in projects):
            return "Which project, Boss? Say open project and its name."
        more = found[1].strip()
        request = "Continue this project: read the plan and the files, finish what is missing and fix what is broken."
        if more:
            request += f" Then upgrade it{': ' + more if more else ' in the most useful way'}."
        space.focus_project(space.current)
        return space.start_build(request, None, None)
    found = (re.fullmatch(r"(?:open|resume|continue|load|work on|lock on(?:to)?|lock)(?: the| my| a)? project(?: called| named)? (.+)", said)
             or re.fullmatch(r"(?:open|resume|continue|load|work on|lock on(?:to)?|lock)(?: the| my)? (.+?) project", said))
    if found:
        meta = find_project(projects, found[1])
        if not meta:
            space._screen_do("desk", "library")
            names = ", ".join(p["name"] for p in projects[:6]) or "none yet"
            return f"I don't have a project called {found[1]}, Boss. I have {names}."
        space.focus_project(meta["id"])
        return f"{meta['name']} is open and locked, Boss. I'll put finishing it first."
    return None


def browser_command(space, said: str) -> str | None:
    front = space.windows[0] if space.windows else ""
    if re.fullmatch(r"(?:open|show|show me)(?: a| the| my)?(?: web)? (?:browser|chrome|edge)", said):
        if front == "workspace":
            space._screen_do("open", "browser")
            return "Opening the workspace browser, Boss."
        space._screen_do("desk", "browser")
        return "Opening the browser, Boss."
    if found := re.fullmatch(r"(?:open )?(?:a |another )?new (?:browser )?(?:tab|browser|window)(?: (?:and )?(?:search(?: for)?|for|open|go to) (.+))?", said):
        space.new_tab(found[1] or "https://www.google.com")
        return "New tab, Boss."
    if found := re.fullmatch(r"(?:open|search(?: for)?) (.+?) (?:in|on) (?:a |another )?new (?:tab|browser|window)", said):
        space.new_tab(found[1])
        return f"Opening {found[1]} in a new tab."
    if "browser" not in space.windows:
        return None  # The rest is about a page, and none is open.
    if re.fullmatch(r"close(?: this| the| that)? tab", said):
        space._screen_do("tab", "close")
        return "Closed the tab."
    if found := re.fullmatch(r"(?:go to |switch to |open )?(?:the )?(next|previous|last) tab", said):
        space._screen_do("tab", "next" if found[1] == "next" else "prev")
        return "Switched."
    if found := re.fullmatch(r"(?:go to |switch to |open )?(?:tab (?:number )?(\w+)|(?:the )?(\w+) tab)", said):
        number = found[1] or found[2]
        number = NUMBERS.get(number, int(number) if number.isdigit() else 0)
        if number:
            space._screen_do("tab", str(number))
            return f"Tab {number}."
    scrolling = re.fullmatch(r"(?:keep |start )?(?:scroll|scrolling)(?: the| this)?(?: page)?((?: (?:down|up|slowly|slow|fast|faster|quickly|slower|smoothly|continuously|more|on))*)", said)
    if scrolling:
        words = scrolling[1].split()
        if {"faster", "slower"} & set(words):
            space.scroll("faster" if "faster" in words else "slower")
        else:
            speed = "slow" if {"slow", "slowly"} & set(words) else "fast" if {"fast", "quickly"} & set(words) else ""
            space.scroll("up" if "up" in words else "down", speed)
        return "Scrolling. Say stop when you want."
    if space.scrolling and re.fullmatch(r"(?:stop|wait|pause|hold on|enough|stop there|stop it)(?: scrolling)?|stop scroll", said):
        space.scroll("stop")
        return "Stopped."
    if found := re.fullmatch(r"(?:go|scroll)(?: back)? to(?: the)? (top|bottom)(?: of the page)?", said):
        space.scroll(found[1])
        return f"At the {found[1]}."
    if front != "browser":
        return None
    if said in {"go back", "back", "go forward", "forward", "refresh", "reload", "refresh the page", "reload the page"}:
        space.web_order("back" if "back" in said else "forward" if "forward" in said else "reload")
        return "Done, Boss."
    if found := re.fullmatch(r"(?:click|press|tap|select)(?: on)?(?: the)? (.+?)(?: button| link)?", said):
        return space.pilot.click_named(found[1])
    return None
