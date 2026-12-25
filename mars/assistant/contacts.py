"""Look up people in a Google Contacts export. The file never leaves this PC."""

import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]


def default_places() -> list[Path]:
    return [ROOT / "contacts.csv", Path.home() / "Downloads" / "contacts.csv"]


def phone_number(raw: str) -> str:
    """Digits with country code; a bare ten-digit number is taken as Indian."""
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+"):
        return digits
    if digits.startswith("00"):
        return digits[2:]
    digits = digits.lstrip("0")
    return "91" + digits if len(digits) == 10 else digits


def load(places: list[Path] | None = None) -> dict[str, dict[str, str]]:
    path = next((p for p in (places or default_places()) if p.is_file()), None)
    if path is None:
        return {}
    people: dict[str, dict[str, str]] = {}
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        for row in csv.DictReader(handle):
            name = row.get("Name") or " ".join(filter(None, (row.get(k) for k in ("First Name", "Middle Name", "Last Name"))))
            name = " ".join((name or row.get("Nickname") or "").casefold().split())
            if not name:
                continue
            # Google joins several values in one cell with " ::: ".
            phone = (row.get("Phone 1 - Value") or "").split(":::")[0]
            email = (row.get("E-mail 1 - Value") or "").split(":::")[0].strip()
            people[name] = {"phone": phone_number(phone) if phone else "", "email": email}
    return people


def find(name: str, people: dict[str, dict[str, str]], field: str) -> tuple[str, str]:
    """Return (matched name, address). Never guess between two people."""
    usable = {person: data[field] for person, data in people.items() if data.get(field)}
    if name in usable:
        return name, usable[name]
    matches = [person for person in usable if re.search(rf"\b{re.escape(name)}\b", person)]
    if len(matches) > 1:
        raise RuntimeError("More than one contact matches. Say the full name: " + ", ".join(sorted(matches)[:4]))
    if not matches:
        raise RuntimeError(f"I found no {field} for {name} in your contacts")
    return matches[0], usable[matches[0]]
