"""A simple printable case for a design: a base with a USB opening, and a lid with holes.

Everything is made of small axis-aligned cells, so the mesh is always closed and no CAD program
is needed. Sizes are typical ones: the owner measures the real board and can correct them.
"""

import re
import struct

WALL, FLOOR, LID, LIP, FIT, REST = 2.0, 2.0, 2.0, 3.0, 0.3, 3.0
# length, width, gap at the USB end, USB middle from the near side, opening width, opening bottom and height above the board
BOARDS = {"uno": (68.6, 53.4, 4.5, 38.0, 13.0, -0.5, 12.0), "esp32": (55.0, 28.0, 0.8, None, 12.0, -1.5, 7.5)}
RANGE = {"height": (20.0, 90.0), "length": (-20.0, 120.0), "width": (0.0, 90.0), "board_length": (30.0, 120.0), "board_width": (18.0, 90.0)}


def order(said: str) -> dict | None:
    """A spoken or typed change to the case, or None when it is something else."""
    text = " ".join(said.lower().split()).strip(" .!")
    if re.fullmatch(r"(?:please )?(?:make|build|design|create|show)(?: me)? (?:a |the )?(?:3d )?case(?: for (?:it|this))?", text):
        return {}
    if found := re.fullmatch(r"(?:please )?(?:make )?(?:the case|case|it) (\d+(?:\.\d+)?) ?(?:mm)? (taller|shorter|wider|narrower|longer)", text):
        amount, how = float(found[1]), found[2]
        key = "height" if how in {"taller", "shorter"} else "width" if how in {"wider", "narrower"} else "length"
        return {"add": (key, -amount if how in {"shorter", "narrower"} else amount)}
    if found := re.fullmatch(r"(?:case )?board (?:is )?(\d+(?:\.\d+)?) ?(?:mm )?(?:by|x) ?(\d+(?:\.\d+)?)(?: ?mm)?", text):
        return {"board_length": float(found[1]), "board_width": float(found[2])}
    return None


def settings(board: str, saved: dict, change: dict | None = None) -> dict:
    values = {"height": 35.0, "length": 0.0, "width": 0.0, "board_length": BOARDS[board][0], "board_width": BOARDS[board][1]}
    values.update({k: float(v) for k, v in saved.items() if k in values and isinstance(v, (int, float))})
    for key, value in (change or {}).items():
        if key == "add":
            values[value[0]] += value[1]
        else:
            values[key] = value
    return {k: round(min(max(v, RANGE[k][0]), RANGE[k][1]), 1) for k, v in values.items()}


def _holes(part: dict) -> list[float] | str:
    """Radii of the lid holes a part needs: empty when none, or why it can't be fitted."""
    kind, name = part["type"], part["name"].lower()
    if kind == "led":
        return [2.6]
    if kind == "button":
        return [3.5]
    if kind == "buzzer":
        return [1.3, 1.3, 1.3]
    if kind == "resistor":
        return []
    if kind in {"sensor", "module"}:
        if re.search(r"potentiometer|\bpot\b|knob", name):
            return [3.7]
        if re.search(r"\bpir\b|motion", name):
            return [11.8]
        if re.search(r"sr04|ultrasonic", name):
            return []  # Two holes in the end wall instead.
        if re.search(r"dht|temperature|humidity|gas|mq-?\d", name):
            return [1.6, 1.6, 1.6, 1.6]
        return "placed loose inside; no hole is made for it"
    return "needs its own mount; not part of this case"


def plan(design: dict, values: dict) -> dict:
    """Where everything goes, in millimetres. (0, 0) is the outer corner at the USB end."""
    board = design["board"]
    _, _, gap, usb_at, usb_wide, usb_low, usb_high = BOARDS[board]
    length, width = values["board_length"], values["board_width"]
    sonar = any(re.search(r"sr04|ultrasonic", p["name"], re.I) for p in design["parts"])
    holes, left_out = [], []
    for part in design["parts"]:
        needs = _holes(part)
        if isinstance(needs, str):
            left_out.append(f"{part['name']}: {needs}")
        else:
            holes += [(part["id"], part["name"], r) for r in needs]
    inner_y = max(width + 2, 50 if sonar else 34, max((2 * r + 6 for *_, r in holes), default=0)) + values["width"]
    # The holes sit in rows over the space beside the board.
    start = WALL + gap + length + 5
    x, y, column, placed = start, WALL + 3, 0.0, []
    for ident, name, radius in holes:
        size = 2 * radius + 4
        if y + size > WALL + inner_y - 3:
            x, y, column = x + column, WALL + 3, 0.0
        placed.append({"id": ident, "name": name, "x": round(x + size / 2, 2), "y": round(y + size / 2, 2), "r": radius})
        y, column = y + size, max(column, size)
    bay = max(35.0, x + column - (WALL + gap + length) + 3)
    inner_x = max(gap + length + 20, gap + length + bay + values["length"], max((h["x"] + h["r"] + 3 - WALL for h in placed), default=0))
    height = values["height"]
    top = FLOOR + REST + 1.6
    middle = WALL + 1 + (width - usb_at if usb_at is not None else width / 2)
    usb = {"y0": round(middle - usb_wide / 2, 2), "y1": round(middle + usb_wide / 2, 2),
           "z0": round(top + usb_low, 2), "z1": round(min(top + usb_high, FLOOR + height - 2), 2)}
    front = []
    if sonar:
        for offset in (-13, 13):
            front.append({"y": round(WALL + inner_y / 2 + offset, 2), "z": round(FLOOR + min(18, height - 10), 2), "r": 8.4})
    return {"board": board, "inner": [round(inner_x, 2), round(inner_y, 2), height],
            "outer": [round(inner_x + 2 * WALL, 2), round(inner_y + 2 * WALL, 2), round(FLOOR + height + LID, 2)],
            "pcb": {"x": WALL + gap, "y": WALL + 1, "length": length, "width": width, "z": FLOOR + REST},
            "usb": usb, "lid": placed, "front": front, "left_out": left_out, "settings": values}


def _steps(low: float, high: float, step: float = 0.6) -> list[float]:
    count = max(1, round((high - low) / step))
    return [low + (high - low) * i / count for i in range(count + 1)]


def _mesh(solid, xs, ys, zs) -> list[tuple]:
    """Triangles around every filled cell of the grid."""
    xs, ys, zs = (sorted({round(v, 3) for v in axis}) for axis in (xs, ys, zs))
    filled = {(i, j, k) for i in range(len(xs) - 1) for j in range(len(ys) - 1) for k in range(len(zs) - 1)
              if solid((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2, (zs[k] + zs[k + 1]) / 2)}
    faces = []
    for i, j, k in sorted(filled):
        x0, x1, y0, y1, z0, z1 = xs[i], xs[i + 1], ys[j], ys[j + 1], zs[k], zs[k + 1]
        for side, quad in (((-1, 0, 0), ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0))),
                           ((1, 0, 0), ((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1))),
                           ((0, -1, 0), ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))),
                           ((0, 1, 0), ((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0))),
                           ((0, 0, -1), ((x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0))),
                           ((0, 0, 1), ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)))):
            if (i + side[0], j + side[1], k + side[2]) not in filled:
                a, b, c, d = quad
                faces += [(side, a, b, c), (side, a, c, d)]
    return faces


def _stl(faces: list[tuple]) -> bytes:
    out = bytearray(b"MARS case".ljust(80, b"\0") + struct.pack("<I", len(faces)))
    for normal, a, b, c in faces:
        out += struct.pack("<12fH", *normal, *a, *b, *c, 0)
    return bytes(out)


def base(p: dict) -> list[tuple]:
    ox, oy, _ = p["outer"]
    top, usb, pcb = FLOOR + p["inner"][2], p["usb"], p["pcb"]
    rests = [(x, y) for x in (pcb["x"], pcb["x"] + pcb["length"] - 4) for y in (pcb["y"], pcb["y"] + pcb["width"] - 4)]

    def solid(x, y, z):
        if z < FLOOR:
            return True
        if x < WALL and usb["y0"] < y < usb["y1"] and usb["z0"] < z < usb["z1"]:
            return False
        if x > ox - WALL and any((y - h["y"]) ** 2 + (z - h["z"]) ** 2 < h["r"] ** 2 for h in p["front"]):
            return False
        if x < WALL or x > ox - WALL or y < WALL or y > oy - WALL:
            return True
        return z < FLOOR + REST and any(a < x < a + 4 and b < y < b + 4 for a, b in rests)

    xs = [0, WALL, ox - WALL, ox] + [v for a, _ in rests for v in (a, a + 4)]
    ys = [0, WALL, oy - WALL, oy, usb["y0"], usb["y1"]] + [v for _, b in rests for v in (b, b + 4)]
    zs = [0, FLOOR, FLOOR + REST, usb["z0"], usb["z1"], top]
    for h in p["front"]:
        ys += _steps(h["y"] - h["r"], h["y"] + h["r"])
        zs += _steps(h["z"] - h["r"], h["z"] + h["r"])
    return _mesh(solid, xs, ys, zs)


def lid(p: dict) -> list[tuple]:
    """Laid out as it prints: flat side down, lip up. Mirrored so it matches once turned over."""
    ox, oy, _ = p["outer"]
    inset = WALL + FIT
    holes = [(h["x"], oy - h["y"], h["r"]) for h in p["lid"]]

    def solid(x, y, z):
        if z < LID:
            return not any((x - a) ** 2 + (y - b) ** 2 < r * r for a, b, r in holes)
        inside = inset < x < ox - inset and inset < y < oy - inset
        return inside and not (inset + 1.6 < x < ox - inset - 1.6 and inset + 1.6 < y < oy - inset - 1.6) \
            and not any((x - a) ** 2 + (y - b) ** 2 < r * r for a, b, r in holes)

    xs = [0, inset, inset + 1.6, ox - inset - 1.6, ox - inset, ox]
    ys = [0, inset, inset + 1.6, oy - inset - 1.6, oy - inset, oy]
    for a, b, r in holes:
        xs += _steps(a - r, a + r)
        ys += _steps(b - r, b + r)
    return _mesh(solid, xs, ys, [0, LID, LID + LIP])


def notes(p: dict) -> str:
    ox, oy, oz = p["outer"]
    values = p["settings"]
    return (f"# 3D case\n\nOutside size: {ox:g} x {oy:g} x {oz:g} mm. Print case_base.stl and case_lid.stl, both flat side down.\n\n"
            f"**Measure your board first.** The case assumes {values['board_length']:g} x {values['board_width']:g} mm. "
            "If yours differs, type: board 55 by 28\n\nTo change the size, type: case 10 mm taller (or wider, longer).\n\n"
            "Print one test copy: USB position and hole sizes are typical values, not measured on your parts.\n"
            + ("\n## Not fitted\n" + "".join(f"- {line}\n" for line in p["left_out"]) if p["left_out"] else ""))


def make(design: dict, values: dict) -> tuple[dict, dict[str, bytes]]:
    made = plan(design, values)
    return made, {"case_base.stl": _stl(base(made)), "case_lid.stl": _stl(lid(made))}
