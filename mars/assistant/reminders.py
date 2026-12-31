"""Reminders and timers that survive a restart. They fire while MARS is running."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from threading import Event, Lock, Thread

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "sixty": 60}
AMOUNT = r"(\d+|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")"
DURATION = rf"(?:in|for|after) {AMOUNT}[ -](second|minute|hour)s?"
CLOCK = r"at (\d{1,2})(?:[:.](\d{2}))? ?(am|pm)?"


MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
MONTH = "(" + "|".join(MONTHS) + ")"
DATE = rf"(?:on )?(?:the )?(?:(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?{MONTH}|{MONTH} (\d{{1,2}})(?:st|nd|rd|th)?)"


def _on_a_day(rest: str, now: datetime) -> tuple[datetime, str] | None:
    """Handle 'tomorrow' or a calendar date, with an optional clock time."""
    found = re.search(r"\btomorrow\b", rest)
    if found:
        day = now + timedelta(days=1)
    else:
        found = re.search(rf"\b{DATE}\b", rest)
        if not found:
            return None
        number = int(found[1] or found[4])
        month = MONTHS.index(found[2] or found[3]) + 1
        day = now.replace(month=month, day=number)  # ValueError for 31 April.
        if day.date() < now.date():
            day = day.replace(year=now.year + 1)
    rest = rest[:found.start()] + rest[found.end():]
    hour, minute = 9, 0  # Used when no time was said.
    clock = re.search(rf"\b{CLOCK}\b", rest)
    if clock:
        hour, minute, half = int(clock[1]), int(clock[2] or 0), clock[3]
        if half:
            if not 1 <= hour <= 12:
                return None
            hour = hour % 12 + (12 if half == "pm" else 0)
        rest = rest[:clock.start()] + rest[clock.end():]
    due = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return (due, rest) if due > now else None


def _message(rest: str) -> str:
    what = " ".join(rest.split()).strip(" ,")
    what = re.sub(r"^(to|that|about) ", "", what)
    return f"Reminder: {what}." if what else "This is your reminder."


def parse(text: str, now: datetime) -> tuple[datetime, str] | None:
    """Return (due time, what to say) for a reminder or timer request."""
    text = text.replace("a.m.", "am").replace("p.m.", "pm").replace("a.m", "am").replace("p.m", "pm")
    timer = re.fullmatch(rf"(?:set |start )?(?:a |an )?timer {DURATION}", text) or re.fullmatch(
        rf"(?:set |start )?(?:a |an )?{AMOUNT}[ -](second|minute|hour) timer", text)
    if timer:
        amount, unit = timer.groups()
        return now + _delta(amount, unit), f"Your {amount} {unit} timer is finished."
    if not text.startswith("remind me "):
        return None
    rest = text[len("remind me "):]
    if re.search(rf"\btomorrow\b|\b{DATE}\b", rest):
        dated = _on_a_day(rest, now)
        return (dated[0], _message(dated[1])) if dated else None
    found = re.search(rf"\b{DURATION}\b", rest)
    if found:
        due = now + _delta(*found.groups())
    else:
        found = re.search(rf"\b{CLOCK}\b", rest)
        if not found:
            return None
        hour, minute, half = int(found[1]), int(found[2] or 0), found[3]
        if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
            return None
        hours = [hour % 12 + (12 if half == "pm" else 0)] if half else ([hour, hour + 12] if hour < 12 else [hour])
        today = [now.replace(hour=h, minute=minute, second=0, microsecond=0) for h in hours]
        due = min(t if t > now else t + timedelta(days=1) for t in today)
    return due, _message(rest[:found.start()] + rest[found.end():])


def _delta(amount: str, unit: str) -> timedelta:
    number = int(amount) if amount.isdigit() else NUMBERS[amount]
    if not 0 < number <= 10_000:
        raise ValueError("That duration is too long")
    return timedelta(**{unit + "s": number})


class Reminders:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()
        self._stop = Event()
        try:
            self.items = [(datetime.fromisoformat(due), str(text)) for due, text in json.loads(path.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            self.items = []

    def add(self, due: datetime, text: str) -> None:
        with self._lock:
            self.items.append((due, text))
            self._save()

    def pending(self) -> list[tuple[datetime, str]]:
        with self._lock:
            return sorted(self.items)

    def clear(self) -> int:
        with self._lock:
            count, self.items = len(self.items), []
            self._save()
            return count

    def remove(self, words: str) -> int:
        """Drop the reminders whose words include these."""
        wanted = words.casefold().strip()
        with self._lock:
            kept = [item for item in self.items if not wanted or wanted not in item[1].casefold()]
            count, self.items = len(self.items) - len(kept), kept
            self._save()
            return count

    def take_due(self, now: datetime) -> list[str]:
        with self._lock:
            due = [text for when, text in sorted(self.items) if when <= now]
            if due:
                self.items = [item for item in self.items if item[0] > now]
                self._save()
            return due

    def start(self, announce) -> None:
        def work() -> None:
            while not self._stop.wait(1.0):
                for text in self.take_due(datetime.now()):
                    try:
                        announce(text)
                    except Exception:
                        pass  # One failed announcement must not stop later ones.

        Thread(target=work, name="mars-reminders", daemon=True).start()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps([[due.isoformat(), text] for due, text in self.items], ensure_ascii=False), encoding="utf-8")
