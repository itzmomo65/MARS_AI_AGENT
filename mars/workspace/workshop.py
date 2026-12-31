"""The owner's workshop memory: parts on the desk, lessons learned and a budget. Kept in SQLite on this PC."""

import re
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from mars.workspace import library

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
COUNT = r"(\d{1,4}|" + "|".join(NUMBERS) + r")"


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.execute("create table if not exists bin (part text primary key, qty integer not null)")
    db.execute("create table if not exists lesson (text text primary key, day text not null)")
    db.execute("create table if not exists setting (key text primary key, value real not null)")
    return db


def parts(path: Path) -> dict[str, int]:
    with closing(_open(path)) as db:
        return dict(db.execute("select part, qty from bin"))


def set_part(path: Path, key: str, qty: int) -> None:
    with closing(_open(path)) as db, db:
        if qty > 0:
            db.execute("insert or replace into bin values (?, ?)", (key, min(qty, 9999)))
        else:
            db.execute("delete from bin where part = ?", (key,))


def lessons(path: Path) -> list[str]:
    with closing(_open(path)) as db:
        return [row[0] for row in db.execute("select text from lesson order by rowid desc limit 20")]


def learn(path: Path, text: str) -> None:
    with closing(_open(path)) as db, db:
        db.execute("insert or replace into lesson values (?, ?)", (" ".join(text.split())[:300], date.today().isoformat()))


def budget(path: Path) -> float:
    with closing(_open(path)) as db:
        row = db.execute("select value from setting where key = 'budget'").fetchone()
        return row[0] if row else 0.0


def setting(path: Path, key: str, default: float) -> float:
    with closing(_open(path)) as db:
        row = db.execute("select value from setting where key = ?", (key,)).fetchone()
        return row[0] if row else default


def put(path: Path, key: str, value: float) -> None:
    with closing(_open(path)) as db, db:
        db.execute("insert or replace into setting values (?, ?)", (key, float(value)))


def said(path: Path, words: str) -> str | None:
    """Handle what the owner says about parts, lessons and money. None when it is something else."""
    text = " ".join(words.split()).strip(" .!")
    low = text.lower()
    if found := re.match(r"(?i)^(?:remember (?:this |a )?lesson|lesson learned|new lesson|lesson)\s*[:,-]?\s+(.{8,})$", text):
        learn(path, found[1])
        return "I'll keep that lesson for future designs, Boss."
    if re.fullmatch(r"(?:show|what are|list)(?: me)? (?:my |the )?lessons(?: learned)?\??", low):
        known = lessons(path)
        return "Lessons, Boss: " + "; ".join(known) if known else "No lessons saved yet, Boss."
    if re.fullmatch(r"(?:what parts do i have|(?:show|list)(?: me)? my parts(?: bin)?|what'?s in my parts bin)\??", low):
        have = parts(path)
        return "You have: " + ", ".join(f"{n} {library.title(k)}" for k, n in have.items()) + "." if have else "Your parts bin is empty, Boss."
    if found := re.fullmatch(rf"i (?:have|own|got|bought) {COUNT} (.{{2,40}}?)(?: (?:in my (?:parts )?(?:bin|box|desk)|now|at home))?", low):
        key = library.spoken(found[2])
        if not key or re.search(r"\b(?:problem|question|error|issue|idea|project)", found[2]):
            return None
        qty = NUMBERS.get(found[1]) or int(found[1])
        set_part(path, key, qty)
        return f"Noted in your parts bin: {qty} {library.title(key)}. I won't count those in the price."
    if found := re.fullmatch(r"remove (?:the |my )?(.{2,40}?) from (?:my )?(?:parts(?: bin)?|bin)", low):
        if not (key := library.spoken(found[1])):
            return None
        set_part(path, key, 0)
        return f"Removed {library.title(key)} from your parts bin, Boss."
    if found := re.fullmatch(r"(?:set )?(?:my )?(?:project |parts )?budget (?:is |to )?(?:rs\.? ?|₹ ?)?(\d{1,7})(?: rupees)?", low):
        with closing(_open(path)) as db, db:
            db.execute("insert or replace into setting values ('budget', ?)", (float(found[1]),))
        return f"Budget set to {found[1]} rupees, Boss. I'll warn you when a design costs more."
    return None
