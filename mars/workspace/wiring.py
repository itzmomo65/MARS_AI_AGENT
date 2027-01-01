"""The wiring sheet: every wire of the design drawn from pin to pin, numbered in the order to connect it.

The parts stand in columns (small parts, the board, drivers, motors and battery) and each wire
gets its own track, so two wires never lie on top of each other.
"""

from datetime import date

from mars.workspace import sheet

RED, BLACK, MOTOR = "#ff6b7a", "#aab7c4", "#5aa2ff"
SIGNALS = (("yellow", "#ffd93d"), ("green", "#5fe08a"), ("orange", "#ff9b45"), ("purple", "#b57cff"), ("white", "#ffffff"), ("cyan", "#3fd0d0"), ("pink", "#ff8ad0"))
GROUND, POWER = {"gnd", "-"}, {"5v", "3v3", "3.3v", "vin", "vcc", "vs", "vm"}
BOX, ROW, TRACK = 190, 24, 13


def _facts(design: dict) -> tuple[dict, list[dict]]:
    """Every part with its name and type, and every wire with its ends, kind and colour."""
    parts = {p["id"]: {"name": p["name"] + (f" {p['value']}" if p.get("value") and p["type"] != "battery" else ""), "type": p["type"]} for p in design["parts"]}
    parts["board"] = {"name": "Arduino Uno" if design["board"] == "uno" else "ESP32 DevKit", "type": "board"}
    motors = [p["id"] for p in design["parts"] if p["type"] == "motor"]
    if len(motors) == 2:
        parts[motors[0]]["name"], parts[motors[1]]["name"] = "Left motor", "Right motor"
        eyes = [p["id"] for p in design["parts"] if p.get("part") == "ir_sensor"]
        if len(eyes) == 2:  # The same sides as on the body.
            parts[eyes[0]]["name"], parts[eyes[1]]["name"] = "Left IR sensor", "Right IR sensor"
    wires, spare = [], 0
    for first, second in design["wires"]:
        ends = [tuple(node.split(".", 1)) for node in (first, second)]
        pins = {pin.lower() for _, pin in ends}
        battery = any(parts[o]["type"] == "battery" and pin == "+" for o, pin in ends)
        if pins & GROUND:
            kind, colour, word = "ground", BLACK, "black"
        elif battery or pins & POWER:
            kind, colour, word = "battery" if battery else "power", RED, "red"
        elif any(parts[o]["type"] == "motor" for o, _ in ends):
            kind, colour, word = "motor", MOTOR, "blue"
        else:
            word, colour = SIGNALS[spare % len(SIGNALS)]
            kind, spare = "signal", spare + 1
        wires.append({"ends": ends, "kind": kind, "colour": colour, "word": word})
    # The order to connect them: ground first and the battery's plus last, so nothing is live while you work.
    wires.sort(key=lambda w: ("ground", "power", "signal", "motor", "battery").index(w["kind"]))
    for number, wire in enumerate(wires, 1):
        wire["number"] = number
    return parts, wires


def _columns(parts: dict, wires: list[dict]) -> dict[str, int]:
    """0 small parts, 1 the board, 2 drivers, 3 what hangs on the drivers."""
    drivers = {k for k, p in parts.items() if p["type"] in {"motor_driver", "relay_module"}}
    used = list(dict.fromkeys(o for w in wires for o, _ in w["ends"]))
    column = {}
    for ident in used:
        others = {o for w in wires for o, _ in w["ends"] if ident in [e[0] for e in w["ends"]] and o != ident}
        if ident == "board":
            column[ident] = 1
        elif ident in drivers:
            column[ident] = 2
        elif parts[ident]["type"] in {"motor", "battery"} or (others and others <= drivers):
            column[ident] = 3 if drivers else 2
        else:
            column[ident] = 0
    if not drivers:  # Spread the parts over both sides of the board.
        for i, ident in enumerate([k for k, v in column.items() if v in {0, 2}]):
            column[ident] = 0 if i % 2 == 0 else 2
    return column


def _pin_order(pin: str) -> tuple:
    digits = "".join(c for c in pin if c.isdigit())
    return (pin.lower().rstrip("0123456789"), int(digits or 0))


def render(design: dict) -> tuple[str, list[str]]:
    """The sheet as SVG, and the connection list in words."""
    parts, wires = _facts(design)
    column = _columns(parts, wires)
    count = max(column.values()) + 1

    # Which side of its box each end of a wire leaves from, and how it travels.
    for wire in wires:
        a, b = (column[o] for o, _ in wire["ends"])
        if a == b:
            side = 1 if a < count - 1 else -1
            wire["sides"], wire["gaps"] = (side, side), [a if side == 1 else a - 1]
        else:
            step = 1 if b > a else -1
            wire["sides"] = (step, -step)
            first, last = (a if step == 1 else a - 1), (b - 1 if step == 1 else b)
            wire["gaps"] = [first] if first == last else [first, last]

    # Boxes, with one row for each pin on each side.
    boxes = {}
    for ident, col in column.items():
        sides = {-1: set(), 1: set()}
        for wire in wires:
            for (owner, pin), side in zip(wire["ends"], wire["sides"]):
                if owner == ident:
                    sides[side].add(pin)
        ports = {side: sorted(pins, key=_pin_order) for side, pins in sides.items()}
        boxes[ident] = {"col": col, "ports": ports, "h": 40 + ROW * max(len(ports[-1]), len(ports[1]), 1)}
    heights = [sum(b["h"] + 34 for b in boxes.values() if b["col"] == c) for c in range(count)]
    body = max(max(heights), 420)
    for col in range(count):
        y = 130 + (body - heights[col]) / 2 + col * 6  # The small step keeps level wires apart.
        for box in boxes.values():
            if box["col"] == col:
                box["y"] = y
                y += box["h"] + 34

    def port(wire: dict, end: int) -> tuple[float, float]:
        owner, pin = wire["ends"][end]
        box, side = boxes[owner], wire["sides"][end]
        return side, box["y"] + 40 + ROW * box["ports"][side].index(pin) + 4

    # Columns as far apart as their tracks need.
    tracks = {g: [w for w in wires if g in w["gaps"]] for g in range(-1, count)}
    widths = {g: max(len(tracks[g]) * TRACK + 56, 90) for g in range(count - 1)}
    spare = max(1544 - count * BOX - sum(widths.values()), 0) / max(count - 1, 1)
    xs, x = [], 28.0 + max(1544 - count * BOX - sum(widths.values()) - spare * (count - 1), 0) / 2
    for col in range(count):
        xs.append(x)
        x += BOX + widths.get(col, 0) + spare
    for box in boxes.values():
        box["x"] = xs[box["col"]]

    def channel(gap: int) -> tuple[float, float]:
        left = xs[gap] + BOX if gap >= 0 else xs[0] - 110
        right = xs[gap + 1] if gap + 1 < count else xs[-1] + BOX + 110
        return left, right

    slot = {}
    for gap, group in tracks.items():
        if group:
            left, right = channel(gap)
            step = min((right - left - 36) / len(group), 26)
            start = (left + right) / 2 - step * (len(group) - 1) / 2
            for i, wire in enumerate(sorted(group, key=lambda w: port(w, 0)[1])):
                slot[gap, wire["number"]] = start + i * step

    under = 130 + body + 34
    lanes = [w for w in wires if len(w["gaps"]) == 2]
    table = under + 16 * len(lanes) + 26
    rows = (len(wires) + 1) // 2
    height = max(int(table + 26 * rows + 130), 1131)
    paper = sheet.Sheet(height)
    title = str(design.get("title") or "Design")
    paper.text(50, 62, title.upper()[:60], 26, bold=True)
    paper.text(50, 84, "WIRING: follow the numbers, from 1 to the end.", 13, sheet.SOFT)

    for wire in wires:
        (side_a, ya), (side_b, yb) = port(wire, 0), port(wire, 1)
        a, b = (boxes[o] for o, _ in wire["ends"])
        xa, xb = a["x"] + (BOX if side_a == 1 else 0), b["x"] + (BOX if side_b == 1 else 0)
        number = wire["number"]
        if len(wire["gaps"]) == 1:
            t = slot[wire["gaps"][0], number]
            points = [(xa, ya), (t, ya), (t, yb), (xb, yb)]
            badge = (t, (ya + yb) / 2)
        else:
            t1, t2 = (slot[g, number] for g in wire["gaps"])
            lane = under + 16 * lanes.index(wire)
            points = [(xa, ya), (t1, ya), (t1, lane), (t2, lane), (t2, yb), (xb, yb)]
            badge = ((t1 + t2) / 2, lane)
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        paper.out.append(f'<g class="wire" data-w="{number}"><polyline points="{line}" fill="none" stroke="{wire["colour"]}" stroke-width="2.2" stroke-linejoin="round"/>')
        paper.circle(*badge, 8.5, sheet.PAPER, wire["colour"], 1.4)
        paper.text(badge[0], badge[1] + 3.6, number, 10, wire["colour"], "middle", True)
        paper.out.append("</g>")

    for ident, box in boxes.items():
        x, y = box["x"], box["y"]
        paper.rect(x, y, BOX, box["h"], "#10305a", sheet.INK, 1.6)
        name = parts[ident]["name"]
        paper.text(x + BOX / 2, y + 19, name if len(name) <= 27 else name[:26] + "…", 13, sheet.INK, "middle", True)
        paper.line(x, y + 27, x + BOX, y + 27, sheet.SOFT, 0.7)
        for side, pins in box["ports"].items():
            for i, pin in enumerate(pins):
                py = y + 40 + ROW * i + 4
                edge = x + (BOX if side == 1 else 0)
                paper.rect(edge - 4, py - 4, 8, 8, sheet.ACCENT, sheet.ACCENT)
                paper.text(edge - side * 10, py + 4, pin.upper(), 12, sheet.ACCENT, "end" if side == 1 else "start")

    words = []
    paper.text(50, table - 4, "CONNECT IN THIS ORDER (battery not yet in)", 13, sheet.SOFT)
    for i, wire in enumerate(wires):
        (a, pa), (b, pb) = wire["ends"]
        text = f"{parts[a]['name']} {pa.upper()}  to  {parts[b]['name']} {pb.upper()}"
        words.append(f"{wire['number']}. {wire['word']} wire: {text}")
        x, y = 50 + 760 * (i // rows), table + 26 * (i % rows) + 6
        paper.out.append(f'<g class="wire" data-w="{wire["number"]}">')
        paper.rect(x, y, 740, 26, "#0c2340", sheet.GRID)
        paper.text(x + 10, y + 17, wire["number"], 13, sheet.INK, bold=True)
        paper.line(x + 40, y + 13, x + 74, y + 13, wire["colour"], 4)
        paper.text(x + 86, y + 17, wire["word"], 12, sheet.SOFT)
        paper.text(x + 140, y + 17, text[:82], 13)
        paper.out.append("</g>")

    notes = [f"{len(wires)} wires. Colours are a suggestion; any colour of wire works the same.",
             "Check every wire against the list before the battery goes in."]
    if any(o != "board" and pin.lower() in {"ena", "enb"} for w in wires for o, pin in w["ends"]):
        notes.insert(0, "First pull the small jumpers off ENA and ENB on the motor driver.")
    meet: dict[tuple, int] = {}
    for wire in wires:
        for end in wire["ends"]:
            meet[end] = meet.get(end, 0) + 1
    room = {("board", "GND"): 3} if design["board"] == "uno" else {}  # The Uno has three ground holes.
    shared = [f"{parts[o]['name']} {pin.upper()} ({n} wires)" for (o, pin), n in meet.items() if n > room.get((o, pin.upper()), 1)]
    if shared:
        notes.insert(0, "Join on a breadboard row or connector block first: " + ", ".join(shared) + ".")
    for i, note in enumerate(notes):
        paper.text(50, height - 44 - 19 * (len(notes) - 1 - i), note, 13, sheet.SOFT)
    paper.text(1550, height - 44, f"Drawn by FRIDAY, {date.today().isoformat()}", 12, sheet.SOFT, "end")
    return paper.svg(), words


def make(design: dict, folder) -> dict:
    svg, words = render(design)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "wiring.svg").write_text(svg, encoding="utf-8")
    (folder / "wiring.html").write_text(sheet.page(svg, str(design.get("title") or "Design") + " wiring"), encoding="utf-8")
    return {"svg": svg, "wires": words}
