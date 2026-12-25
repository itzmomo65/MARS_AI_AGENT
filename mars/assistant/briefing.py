"""Weather, news and calendar for the daily briefing. Read-only web requests."""

from datetime import date, datetime, timedelta, timezone
import json
from urllib.parse import quote_plus, urlparse
from urllib.request import Request, urlopen
from xml.etree import ElementTree

DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def _get(url: str, limit: int = 3_000_000) -> bytes:
    with urlopen(Request(url, headers={"User-Agent": "MARS/1.0"}), timeout=10) as response:
        return response.read(limit)


def approximate_city() -> str:
    """Estimate the city from the internet address; it can be a nearby town."""
    try:
        return str(json.loads(_get("https://ipapi.co/json/")).get("city") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def weather(city: str) -> str:
    if not city:
        city = approximate_city()
    if not city:
        return "Add your city to mars-settings.json to hear the weather."
    found = json.loads(_get(f"https://geocoding-api.open-meteo.com/v1/search?count=1&name={quote_plus(city)}")).get("results")
    if not found:
        return f"I couldn't find a city called {city}."
    place = found[0]
    data = json.loads(_get(
        f"https://api.open-meteo.com/v1/forecast?latitude={place['latitude']}&longitude={place['longitude']}"
        "&current=temperature_2m&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max&timezone=auto&forecast_days=1"))
    day = data["daily"]
    return (f"{place['name']}: {data['current']['temperature_2m']:.0f} degrees now, high {day['temperature_2m_max'][0]:.0f}, "
            f"low {day['temperature_2m_min'][0]:.0f}, rain chance {day['precipitation_probability_max'][0]} percent.")


def headlines(limit: int = 3) -> list[str]:
    root = ElementTree.fromstring(_get("https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"))
    return [item.findtext("title", "").strip() for item in root.iter("item")][:limit]


def _when(value: str) -> tuple[date, datetime | None]:
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date(), None
    moment = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        moment = moment.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return moment.date(), moment


def _repeats_on(rule: dict[str, str], first: date, day: date) -> bool:
    if day < first or ("UNTIL" in rule and day > _when(rule["UNTIL"])[0]):
        return False
    every = int(rule.get("INTERVAL", 1))
    kind = rule.get("FREQ")
    if kind == "DAILY":
        fits = (day - first).days % every == 0
        count = (day - first).days // every
    elif kind == "WEEKLY":
        days = rule.get("BYDAY", DAYS[first.weekday()]).split(",")
        weeks = (day - timedelta(days=day.weekday()) - (first - timedelta(days=first.weekday()))).days // 7
        fits = DAYS[day.weekday()] in days and weeks % every == 0
        count = weeks // every * len(days)
    elif kind == "MONTHLY" and "BYDAY" not in rule:
        months = (day.year - first.year) * 12 + day.month - first.month
        fits = day.day == first.day and months % every == 0
        count = months // every
    elif kind == "YEARLY":
        fits = (day.month, day.day) == (first.month, first.day) and (day.year - first.year) % every == 0
        count = (day.year - first.year) // every
    else:
        return False
    return fits and ("COUNT" not in rule or count < int(rule["COUNT"]))


def events_on(text: str, day: date) -> list[str]:
    """Events on one day from iCalendar text. Moved single repeats are not handled."""
    lines: list[str] = []
    for line in text.splitlines():
        if line[:1] in {" ", "\t"} and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    found, event = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            event = {"EXDATE": ""}
        elif line == "END:VEVENT" and event is not None:
            try:
                first, moment = _when(event["DTSTART"])
                rule = dict(part.split("=", 1) for part in event.get("RRULE", "").split(";") if "=" in part)
                hit = _repeats_on(rule, first, day) if rule else first == day
                if hit and f"{day:%Y%m%d}" not in event["EXDATE"] and event.get("STATUS") != "CANCELLED":
                    clock = f"{moment:%I:%M %p}".lstrip("0") if moment else "All day"
                    found.append((moment.time() if moment else datetime.min.time(), f"{clock}: {event.get('SUMMARY', 'Busy')}"))
            except (KeyError, ValueError):
                pass
            event = None
        elif event is not None and ":" in line:
            key, value = line.split(":", 1)
            key = key.split(";", 1)[0]
            event[key] = event.get(key, "") + value if key == "EXDATE" else value.replace("\\,", ",")
    return [label for _, label in sorted(found)]


def today(calendar_url: str) -> str:
    if not calendar_url:
        return "Add your calendar's secret iCal address to mars-settings.json to hear events."
    if urlparse(calendar_url).scheme != "https":
        raise RuntimeError("The calendar address must start with https")
    events = events_on(_get(calendar_url, 10_000_000).decode("utf-8", errors="replace"), date.today())
    return "Today: " + "; ".join(events) if events else "Nothing on your calendar today."
