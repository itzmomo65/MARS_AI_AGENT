"""What a design costs, from prices the owner typed in.

Shops are not read by a program: their terms may forbid it, and a guessed price would be worse
than none. MARS opens a search for each part, remembers what was typed, and adds it up.
"""

import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import quote_plus

from mars.workspace import library
from mars.workspace.engineer import BOARDS

SHOPS = {"Robu": "robu.in", "ElectronicsComp": "electronicscomp.com", "Thingbits": "thingbits.in"}
ASKED = re.compile(r"(?i)^(?:(?:show|open)(?: me)? (?:the )?(?:prices?|cost)|what(?: will|'s| is| does) (?:it|this|the (?:total )?(?:price|cost))(?: cost)?"
                   r"|how much (?:is|will|does) (?:it|this)(?: cost)?|(?:the )?total (?:cost|price))[ ?.!]*$")


def buy_list(design: dict) -> list[dict]:
    """Every line a shop would sell: the board, the parts and what joins them."""
    counts: dict[tuple[str, str], int] = {}
    kinds: dict[tuple[str, str], str] = {}
    for part in design["parts"]:
        value = part["value"]
        if part["type"] == "resistor" and value and "ohm" not in value.lower():
            value += " ohm"
        counts[part["name"], value] = counts.get((part["name"], value), 0) + 1
        kinds[part["name"], value] = part.get("part", "")
    lines = [(BOARDS[design["board"]]["name"], "", 1), *((n, v, c) for (n, v), c in counts.items()),
             ("USB cable for the board", "", 1), ("Breadboard", "", 1), ("Jumper wires", "", len(design["wires"]))]
    used = [p.get("part", "") for p in design["parts"]]
    if "battery_2x18650" in used:
        lines += [("18650 rechargeable cell", "", 2), ("18650 charger", "", 1)]
    if sum(p["type"] == "motor" for p in design["parts"]) == 2:
        lines += [("Robot wheel 65 mm", "", 2), ("Caster wheel", "", 1), ("M3 screws and nuts, pack", "", 1), ("Zip ties, pack", "", 1)]
        if "ir_sensor" in used:
            lines.append(("M3 standoff 25 mm", "", used.count("ir_sensor")))
    if design.get("layers") == 2:
        lines.append(("M3 standoff 30 mm", "", 4))
    kinds[BOARDS[design["board"]]["name"], ""] = design["board"]
    return [{"key": " ".join(f"{name} {value}".lower().split()), "name": name, "value": value, "qty": qty,
             "lib": kinds.get((name, value), "")} for name, value, qty in lines]


def load(book: Path) -> dict:
    try:
        saved = json.loads(book.read_text(encoding="utf-8"))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(book: Path, key: str, price: str, pack: str, shop: str) -> None:
    """Save one price for every project. An empty price forgets it."""
    saved = load(book)
    if not str(price).strip():
        saved.pop(key, None)
    else:
        try:
            amount, size = float(price), int(str(pack).strip() or 1)
        except ValueError:
            raise ValueError("Type the price and pack size as numbers") from None
        if not (math.isfinite(amount) and 0 <= amount <= 1_000_000 and 1 <= size <= 10_000):
            raise ValueError("That price or pack size is not possible")
        saved[key] = {"price": round(amount, 2), "pack": size, "shop": shop if shop in SHOPS else "", "date": date.today().isoformat()}
    book.parent.mkdir(parents=True, exist_ok=True)
    temp = book.with_suffix(".tmp")
    temp.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    temp.replace(book)


def total(design: dict, saved: dict, owned: dict[str, int] | None = None) -> dict:
    """Lines with their cost. A pack is bought whole, even when only part of it is used."""
    rows, amount, missing = buy_list(design), 0.0, 0
    left = dict(owned or {})
    for row in rows:
        key = row["lib"]
        row["have"] = min(row["qty"], left.get(key, 0)) if key else 0
        left[key] = left.get(key, 0) - row["have"]
        buy = row["qty"] - row["have"]
        known = saved.get(row["key"])
        if not buy:
            row["cost"] = 0.0
        elif known:
            row.update(known, cost=round(math.ceil(buy / known["pack"]) * known["price"], 2))
            amount += row["cost"]
        else:
            missing += 1
    return {"rows": rows, "total": round(amount, 2), "missing": missing, "shops": list(SHOPS)}


def search_url(design: dict, key: str, shop: str) -> str:
    """A web search inside one known shop, for a line of this design."""
    row = next((r for r in buy_list(design) if r["key"] == key), None)
    if row is None or shop not in SHOPS:
        raise ValueError("Unknown part or shop")
    return f"https://www.google.com/search?q={quote_plus(f'site:{SHOPS[shop]} {row['name']} {row['value']}'.strip())}"


def summary(made: dict) -> str:
    if made["missing"] == len(made["rows"]):
        return "I have no prices yet, Boss. Open Prices, search each part and type what it costs."
    rest = f" {made['missing']} item(s) still need a price." if made["missing"] else ""
    return f"It comes to {made['total']:g} rupees from your typed prices, Boss.{rest} Delivery is not included."


def files(design: dict, saved: dict, owned: dict[str, int] | None = None) -> dict[str, str]:
    made = total(design, saved, owned)
    clean = lambda text: '"' + re.sub(r"^[=+\-@\t]+", "", text).replace('"', "'") + '"'  # Never a spreadsheet formula.
    rows = "".join(f"{r['qty']},{r['have']},{clean(r['name'])},{clean(r['value']) if r['value'] else ''},{r.get('price', '')},{r.get('pack', '')},"
                   f"{r.get('cost', '')},{r.get('shop', '')},{r.get('date', '')}\n" for r in made["rows"])
    return {"shop/parts_list.csv": "Quantity,Already have,Part,Value,Price (INR),Pieces per pack,Line cost,Shop,Price checked\n" + rows
            + f",,Total of priced lines,,,,{made['total']:g},,\n"}
