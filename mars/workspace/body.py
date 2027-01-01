"""The body a design lives in: a flat printable chassis or mounting plate, with everything placed on it.

Plates only, so any printer or print shop can make them without supports. The 3D engine is
manifold3d, which always gives a closed mesh. Positions and weights use typical part sizes.
"""

import importlib.util
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from mars.workspace import library

SHAPES = ("rectangle", "rounded", "round", "octagon")
THICK, DECK_GAP, SCREW = 3.0, 30.0, 1.7  # plate, space between decks, M3 hole radius
UNO_HOLES = ((14.0, 2.5), (15.3, 50.8), (66.1, 35.6), (66.1, 7.6))  # from the board's corner
WHEEL = (65.0, 27.0)  # diameter, width
AXLE = 10.0           # the motor shaft's depth under the plate
FLOOR = WHEEL[0] / 2 + AXLE  # how far the floor is below the plate
STANDOFF = 25.0       # line sensors hang on these, so they end up just above the floor
# grams, typical
MASS = {"uno": 25, "esp32": 10, "l298n": 30, "tb6612": 5, "tt_motor": 30, "n20_motor": 12, "ir_sensor": 4, "servo_sg90": 9, "hcsr04": 9,
        "battery_2x18650": 105, "battery_4xaa": 110, "wheel": 35, "caster": 15, "hardware": 30}
AMPS = {"uno": 50, "esp32": 80, "l298n": 30, "tb6612": 5, "tt_motor": 200, "n20_motor": 150, "ir_sensor": 20, "servo_sg90": 150, "hcsr04": 15}  # mA while working
CAPACITY = {"battery_2x18650": 2200, "battery_4xaa": 2000}  # mAh, a cautious figure
PLA = 1.24  # grams per cubic centimetre


def installed() -> bool:
    return importlib.util.find_spec("manifold3d") is not None


def install_command() -> str:
    return f'& "{sys.executable}" -m pip install manifold3d'


def is_robot(design: dict) -> bool:
    return sum(p["type"] == "motor" for p in design["parts"]) == 2


def order(said: str) -> dict | None:
    """A spoken or typed change to the body, or None when it is something else."""
    text = " ".join(said.lower().split()).strip(" .!?")
    text = re.sub(r"^(?:please |can you )", "", text)
    it = r"(?:it|the body|the chassis|body|chassis)"
    if re.fullmatch(r"(?:show|design|make|build|open)(?: me)?(?: the| a)? (?:body|chassis)(?: for (?:it|this))?", text):
        return {}
    if found := re.fullmatch(rf"make {it} (?:a )?(round|circular|circle|square|rectangle|rectangular|rounded|octagon|octagonal)(?: shape)?", text):
        word = found[1]
        return {"shape": "round" if word.startswith(("round", "circ")) and word != "rounded" else
                "rectangle" if word.startswith(("square", "rect")) else "rounded" if word == "rounded" else "octagon"}
    if found := re.fullmatch(rf"(?:make {it}|{it}) (\d+(?:\.\d+)?) ?(?:mm )?(longer|shorter|wider|narrower)", text):
        amount = float(found[1]) * (-1 if found[2] in {"shorter", "narrower"} else 1)
        return {"add": ("length" if found[2] in {"longer", "shorter"} else "width", amount)}
    if found := re.fullmatch(rf"(?:make (?:{it} )?)?(one|two|1|2)[ -](?:layers?|decks?|floors?)", text):
        return {"layers": 1 if found[1] in {"one", "1"} else 2}
    if found := re.fullmatch(r"(?:put |make )?(?:the )?sensors (\d+(?:\.\d+)?) ?(?:mm )?apart", text):
        return {"spacing": float(found[1])}
    if found := re.fullmatch(r"my (?:3d )?printer(?:'s)? bed is (\d{2,4}) ?(?:mm )?(?:by|x) ?(\d{2,4})(?: ?mm)?", text):
        return {"bed": (float(found[1]), float(found[2]))}
    return None


def settings(saved: dict, change: dict | None = None) -> dict:
    values = {"shape": "rounded", "layers": 1, "length": 0.0, "width": 0.0, "spacing": 30.0}
    values.update({k: saved[k] for k in values if k in saved and type(saved[k]) in (str, int, float)})
    for key, value in (change or {}).items():
        if key == "add":
            values[value[0]] = float(values[value[0]]) + value[1]
        elif key in values:
            values[key] = value
    values["shape"] = values["shape"] if values["shape"] in SHAPES else "rounded"
    values["layers"] = 2 if values["layers"] == 2 else 1
    values["length"] = round(min(max(float(values["length"]), 0.0), 200.0), 1)  # Never smaller than the parts need.
    values["width"] = round(min(max(float(values["width"]), 0.0), 150.0), 1)
    values["spacing"] = round(min(max(float(values["spacing"]), 16.0), 80.0), 1)
    return values


def _item(ident: str, name: str, lib: str, x: float, y: float, w: float, d: float, h: float, deck: int = 0, under: bool = False) -> dict:
    z = -h if under else deck * (DECK_GAP + THICK) + THICK
    return {"id": ident, "name": name, "lib": lib, "x": round(x, 2), "y": round(y, 2), "w": w, "d": d, "h": h, "z": z, "deck": deck, "under": under}


def _size(part: dict) -> tuple[float, float, float]:
    return library.PARTS.get(part.get("part", ""), {}).get("size") or (20.0, 15.0, 10.0)


def layout(design: dict, values: dict) -> dict:
    """Where every part sits, the holes and slots, and the size of the plate. x is forward, y is left."""
    robot, items, holes, slots = is_robot(design), [], [], []
    board = design["board"]
    bw, bd = (68.6, 53.4) if board == "uno" else (55.0, 28.0)
    name = "Arduino Uno" if board == "uno" else "ESP32 DevKit"
    layers = values["layers"]
    margin = 12.0 if layers == 2 else 6.0
    flat = [p for p in design["parts"] if p["type"] not in {"motor", "led", "resistor", "button", "buzzer"} and (not robot or p.get("part") != "ir_sensor")]
    motors = [p for p in design["parts"] if p["type"] == "motor"] if robot else []
    eyes = [p for p in design["parts"] if p.get("part") == "ir_sensor"] if robot else []

    # Top of the plates: batteries at the back over the drive wheels, the board at the front.
    flat.sort(key=lambda p: (p["type"] != "battery", p["type"] != "motor_driver"))
    decks: list[list] = [[], []] if layers == 2 else [[]]
    for p in flat:
        w, d, h = _size(p)
        if p["type"] == "battery":
            w, d = d, w  # Across the robot.
        decks[0].append((p["id"], p["name"], p.get("part", ""), w, d, h))
    decks[-1].append(("board", name, board, bw, bd, 12.0))
    rows = [sum(i[3] for i in deck) + 6 * max(len(deck) - 1, 0) for deck in decks]

    under = 0.0
    if robot:
        under = 70 + 5 + 30 + 5 + (32 if eyes else 0)
    length = max([*rows, under, 60.0]) + 2 * margin + values["length"]
    widest = max([i[4] for deck in decks for i in deck] + [56.0, values["spacing"] + 14 if eyes else 0])
    width = widest + 2 * margin + values["width"]

    for level, deck in enumerate(decks):
        x = -rows[level] / 2
        for ident, label, lib, w, d, h in deck:
            cx = x + w / 2
            items.append(_item(ident, label, lib, cx, 0, w, d, h, level))
            if lib == "uno":
                holes += [(cx - w / 2 + u, -d / 2 + v, level) for u, v in UNO_HOLES]
            elif lib == "l298n":
                holes += [(cx + i * 18.5, j * 18.5, level) for i in (-1, 1) for j in (-1, 1)]
            elif lib.startswith("battery") or lib == "esp32":
                slots += [(cx + side * (w / 2 + 2), 0, 2.5, 8, level) for side in (-1, 1)]  # For a zip tie.
            else:
                holes.append((cx, 0, level))
            x += w + 6

    wheels, notches, side_edge = [], [], width / 2
    if robot:
        rear, front = -length / 2 + margin, length / 2 - margin
        for side, p in zip((1, -1), motors):
            w, d, h = _size(p)
            y = side * (side_edge - d / 2 - 4)  # Near the edge, so the shaft reaches the wheel.
            items.append(_item(p["id"], p["name"], p.get("part", ""), rear + w / 2, y, w, d, h, under=True))
            slots += [(rear + w / 2 + dx, y + dy, 4, 2.5, 0) for dx in (-w / 4, w / 4) for dy in (-d / 2 - 1.5, d / 2 + 1.5)]
            wheels.append((round(rear + 20, 2), round(side * (side_edge + 2 + WHEEL[1] / 2), 2)))
        for side, p in zip((1, -1), eyes):
            y = side * values["spacing"] / 2
            items.append({**_item(p["id"], p["name"], "ir_sensor", front - 16, y, 32, 14, 8, under=True), "z": -(STANDOFF + 8)})
            holes.append((front - 16, y, 0))
        caster_x = front - (32 + 5 if eyes else 0) - 15
        items.append(_item("caster", "Caster wheel", "caster", caster_x, 0, 30, 16, FLOOR, under=True))
        holes += [(caster_x, side * 10, 0) for side in (-1, 1)]

    shape, posts = values["shape"], []
    if shape == "round":
        reach = max(math.hypot(abs(i["x"]) + i["w"] / 2, abs(i["y"]) + i["d"] / 2) for i in items)
        radius = reach + (12 if layers == 2 else 4) + (values["length"] + values["width"]) / 4
        length = width = 2 * radius
        outline = [(radius * math.cos(i / 72 * math.tau), radius * math.sin(i / 72 * math.tau)) for i in range(72)]
        posts = [((radius - 6) * math.cos(a), (radius - 6) * math.sin(a)) for a in (math.pi / 4, 3 * math.pi / 4, 5 * math.pi / 4, 7 * math.pi / 4)]
    else:
        corner = {"rectangle": 0.0, "rounded": 14.0, "octagon": 18.0}[shape]
        grow = {"rectangle": 0.0, "rounded": 8.0, "octagon": 18.0}[shape]  # So cut corners never reach a part.
        length, width = length + grow, width + grow
        a, b = length / 2, width / 2
        if shape == "rectangle":
            outline = [(a, -b), (a, b), (-a, b), (-a, -b)]
        elif shape == "octagon":
            outline = [(a, -b + corner), (a, b - corner), (a - corner, b), (-a + corner, b), (-a, b - corner), (-a, -b + corner), (-a + corner, -b), (a - corner, -b)]
        else:
            outline = [(sx * (a - corner) + corner * math.cos(q * math.pi / 2 + i * math.pi / 16), sy * (b - corner) + corner * math.sin(q * math.pi / 2 + i * math.pi / 16))
                       for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))) for i in range(9)]
        inset = 7 if shape == "rectangle" else 12 if shape == "rounded" else 14
        posts = [(sx * (a - inset), sy * (b - inset)) for sx in (-1, 1) for sy in (-1, 1)]
    if robot:  # Cut the bottom plate away wherever a wheel turns.
        far = max(width, length)
        notches = [(x, round(math.copysign((side_edge + 0.5 + far) / 2, y), 2), WHEEL[0] + 8, round(far - side_edge - 0.5, 2)) for x, y in wheels]
        posts = [(x, math.copysign(min(abs(y), side_edge - 5), y)) for x, y in posts]
    if layers == 2:
        holes += [(x, y, level) for x, y in posts for level in (0, 1)]
    return {"robot": robot, "layers": layers, "shape": shape, "length": round(length, 1), "width": round(width, 1),
            "outline": [(round(x, 2), round(y, 2)) for x, y in outline], "items": items, "wheels": wheels, "notches": notches,
            "holes": [(round(x, 2), round(y, 2), k) for x, y, k in holes], "slots": [(round(x, 2), round(y, 2), w, d, k) for x, y, w, d, k in slots]}


def plates(plan: dict) -> list:
    """One solid per deck."""
    import manifold3d as m

    made = []
    for level in range(plan["layers"]):
        solid = m.CrossSection([plan["outline"]]).extrude(THICK)
        cuts = [m.Manifold.cylinder(THICK + 2, SCREW, SCREW, 24).translate([x, y, -1]) for x, y, k in plan["holes"] if k == level]
        cuts += [m.Manifold.cube([w, d, THICK + 2], True).translate([x, y, THICK / 2]) for x, y, w, d, k in plan["slots"] if k == level]
        if level == 0:
            cuts += [m.Manifold.cube([w, d, THICK + 2], True).translate([x, y, THICK / 2]) for x, y, w, d in plan["notches"]]
        for cut in cuts:
            solid -= cut
        made.append(solid)
    return made


def stl(solid) -> bytes:
    mesh = solid.to_mesh()
    points, faces = mesh.vert_properties[:, :3].tolist(), mesh.tri_verts.tolist()
    out = [b"\0" * 80, struct.pack("<I", len(faces))]
    for face in faces:
        a, b, c = (points[i] for i in face)
        u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
        n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        size = math.hypot(*n) or 1.0
        out.append(struct.pack("<12fH", *(x / size for x in n), *a, *b, *c, 0))
    return b"".join(out)


def budget(design: dict, plan: dict, plate_grams: float) -> dict:
    """Weight and battery life. Typical figures, so an estimate and not a promise."""
    ids = [p.get("part", "") for p in design["parts"]] + [design["board"]]
    grams = sum(MASS.get(k, 2) for k in ids) + plate_grams
    if plan["robot"]:
        grams += 2 * MASS["wheel"] + MASS["caster"] + MASS["hardware"]
    draw = sum(AMPS.get(k, 0) for k in ids)
    capacity = next((CAPACITY[k] for k in ids if k in CAPACITY), 0)
    return {"grams": round(grams), "milliamps": draw, "minutes": round(capacity * 0.8 / draw * 60) if capacity and draw else 0}


def assembly(design: dict, plan: dict) -> list[dict]:
    """Steps in an order that never hides a screw."""
    named = {i["id"]: i["name"] for i in plan["items"]}
    under = [i for i in plan["items"] if i["under"]]
    top = [i for i in plan["items"] if not i["under"]]
    steps = [("Print the plate" + ("s" if plan["layers"] == 2 else "") + " and check that the holes are clear.", [])]
    for item in under:
        how = {"tt_motor": "Fix {} under the plate with zip ties through the slots, shaft pointing out.",
               "n20_motor": "Fix {} under the plate with zip ties through the slots, shaft pointing out.",
               "ir_sensor": "Hang {} under the front on a 25 mm M3 standoff, lens facing the floor.",
               "caster": "Screw the caster under the front with two M3 screws. Add spacers until the plate sits level."}.get(item["lib"], "Fix {} under the plate.")
        steps.append((how.format(item["name"]), [item["id"]]))
    for item in top:
        if item["deck"] == 1:
            continue
        verb = "Hold {} with a zip tie through the slots. Leave the cells OUT." if item["lib"].startswith("battery") else "Screw {} on top."
        steps.append((verb.format(named[item["id"]]), [item["id"]]))
    if plan["layers"] == 2:
        steps.append(("Fit four 30 mm M3 standoffs, then screw on the top plate.", []))
        steps += [("Screw {} on the top plate.".format(i["name"]), [i["id"]]) for i in top if i["deck"] == 1]
    if any(p.get("part") == "l298n" for p in design["parts"]):
        steps.append(("Pull the two small jumpers off ENA and ENB on the L298N.", ["drv"]))
    steps.append(("Wire everything exactly as in shop/wiring.md, with no power connected.", []))
    if plan["robot"]:
        steps.append(("Push the wheels onto the motor shafts.", []))
    steps.append(("Check every wire again. Only then put in the battery, with the wheels off the ground.", []))
    return [{"text": text, "ids": ids} for text, ids in steps]


def slicer() -> str:
    """PrusaSlicer's command line program, when it is installed."""
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        found = Path(base) / "Prusa3D" / "PrusaSlicer" / "prusa-slicer-console.exe" if base else None
        if found and found.is_file():
            return str(found)
    return shutil.which("prusa-slicer-console") or shutil.which("prusa-slicer") or ""


def sliced(program: str, models: list[Path]) -> dict:
    """Print time and plastic for each plate, asked from the slicer."""
    minutes, grams = 0.0, 0.0
    with tempfile.TemporaryDirectory() as scratch:
        for model in models:
            out = Path(scratch) / "out.gcode"
            done = subprocess.run([program, "--export-gcode", "--layer-height", "0.2", "--fill-density", "30%", "--perimeters", "3",
                                   "--perimeter-speed", "60", "--infill-speed", "100", "--solid-infill-speed", "80", "--top-solid-infill-speed", "40",
                                   "--filament-density", str(PLA), "--filament-diameter", "1.75", "--center", "110,110", "-o", str(out), str(model)],
                                  capture_output=True, text=True, timeout=300,
                                  **({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}))
            if done.returncode or not out.is_file():
                raise ValueError("PrusaSlicer could not slice the plate: " + (done.stderr or done.stdout).strip()[-200:])
            text = out.read_text(encoding="utf-8", errors="ignore")
            used = re.search(r"; (?:total )?filament used \[g\] = ([\d.]+)", text)
            took = re.search(r"; estimated printing time(?: \(normal mode\))? = (.+)", text)
            grams += float(used[1]) if used else 0.0
            for amount, unit in re.findall(r"(\d+)([dhms])", took[1] if took else ""):
                minutes += int(amount) * {"d": 1440, "h": 60, "m": 1, "s": 1 / 60}[unit]
    return {"minutes": round(minutes), "grams": round(grams, 1)}


def make(design: dict, values: dict, folder: Path, bed: tuple[float, float]) -> tuple[dict, dict[str, str]]:
    """Write the print files into folder and return (what the screen shows, text files for the project)."""
    plan = layout(design, values)
    solids = plates(plan)
    folder.mkdir(parents=True, exist_ok=True)
    names = ["plate.stl"] if len(solids) == 1 else ["plate_bottom.stl", "plate_top.stl"]
    for old in folder.glob("plate*.stl"):
        old.unlink()
    for name, solid in zip(names, solids):
        (folder / name).write_bytes(stl(solid))
    solid_grams = sum(s.volume() for s in solids) / 1000 * PLA
    weight = budget(design, plan, solid_grams)
    fits = plan["length"] <= max(bed) and plan["width"] <= min(bed)
    steps = assembly(design, plan)
    size = f"{plan['length']:g} x {plan['width']:g} x {THICK:g} mm"
    warnings = [] if fits else [f"The plate ({size}) is bigger than a {bed[0]:g} x {bed[1]:g} mm bed. Ask a shop with a larger printer, or try two layers."]
    order_text = (f"# 3D print order: {design['title']}\n\n| File | Copies | Size |\n|---|---|---|\n" + "".join(f"| {n} | 1 | {size} |\n" for n in names)
                  + f"\n- Material: PLA\n- Layer height: 0.2 mm, 3 walls, 30% infill\n- Flat plates: no supports\n- Units: millimetres, print at 100%\n"
                  + f"- Plastic: at most about {round(solid_grams)} g in total\n" + "".join(f"\n**Note:** {w}\n" for w in warnings))
    home = ("# Printing at home\n\n1. Open the .stl files in your slicer (PrusaSlicer is free).\n2. Choose your printer and PLA.\n"
            "3. Set 0.2 mm layers, 3 walls, 30% infill, no supports.\n4. Print one plate and test the holes before printing more.\n"
            f"\nBed used for the check: {bed[0]:g} x {bed[1]:g} mm. Say \"my printer bed is 250 by 210\" to change it.\n")
    minutes = f"about {weight['minutes']} minutes of running" if weight["minutes"] else "powered by USB"
    texts = {"shop/print/print_order.md": order_text, "shop/print/print_at_home.md": home,
             "shop/assembly.md": f"# Assembly: {design['title']}\n\n" + "".join(f"{i}. {s['text']}\n" for i, s in enumerate(steps, 1))
             + "\nPart positions use typical sizes. Hold each part against the plate before fixing it.\n",
             "shop/weight_and_battery.md": f"# Estimates\n\n- Weight: about {weight['grams']} g\n- Current: about {weight['milliamps']} mA while working\n"
             f"- Battery: {minutes}\n\nThese use typical figures. Stalled motors and old cells change them a lot.\n"}
    import manifold3d as m

    drawn = m.CrossSection([plan["outline"]])
    for x, y, w, d in plan["notches"]:
        drawn -= m.CrossSection.square([w, d], True).translate([x, y])
    screen = {**plan, "outlines": [max(drawn.to_polygons(), key=len).tolist()] + [plan["outline"]] * (plan["layers"] - 1),
              "floor": FLOOR, "thick": THICK, "gap": DECK_GAP, "wheel": WHEEL, "steps": steps, "budget": weight, "plastic": round(solid_grams),
              "fits": fits, "warnings": warnings, "files": names}
    return screen, texts
