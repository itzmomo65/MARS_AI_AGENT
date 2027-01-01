"""The blueprint sheet: a technical drawing of the design, made from the same layout as the body.

The lines behind other parts are removed, the views are true projections and the labels are
placed by the code from the model, so what is named is what is drawn.
"""

import math
from datetime import date
from html import escape
from pathlib import Path

from mars.workspace import body, sheet_parts

W, H = 1600, 1131  # A4 and A3 landscape shape
PAPER, GRID, INK, SOFT, ACCENT = "#0c2340", "#173b66", "#eaf7ff", "#9cc8e8", "#7fe3ff"
STEP = 0.5   # mm between visibility tests along a line
NEAR = 0.12  # mm: a surface this close to a line does not hide it


def scene(design: dict, values: dict) -> tuple[dict, list[tuple[str, str, object]]]:
    """The body layout and (id, name, mesh) for everything on the sheet."""
    plan = body.layout(design, values)
    meshes = []
    for level, solid in enumerate(body.plates(plan)):
        raw = solid.to_mesh()
        plate = sheet_parts.Mesh().add(raw.vert_properties[:, :3].tolist(), raw.tri_verts.tolist())
        lift = level * (body.DECK_GAP + body.THICK)
        plate.points = [(x, y, z + lift) for x, y, z in plate.points]
        meshes.append((f"plate{level}", "Printed body plate", plate))
    for item in plan["items"]:
        meshes.append((item["id"], item["name"], sheet_parts.part(item, body.FLOOR, plan["wheels"])))
        if item["lib"] == "ir_sensor":
            post = sheet_parts.Mesh().cyl(item["x"], item["y"], item["z"] + 8, 0, 2.8, n=6)
            meshes.append((item["id"] + "_post", "Standoff 25 mm", post))
    for i, (x, y) in enumerate(plan["wheels"]):
        meshes.append((f"wheel{i}", "Wheel 65 mm", sheet_parts.wheel(x, y, -body.AXLE, 1 if y > 0 else -1, body.WHEEL[1], body.WHEEL[0] / 2)))
    if plan["layers"] == 2:
        posts = sheet_parts.Mesh()
        for x, y, level in plan["holes"]:
            if level == 1 and (x, y, 0) in plan["holes"]:
                posts.cyl(x, y, body.THICK, body.THICK + body.DECK_GAP, 3, n=6)
        if posts.points:
            meshes.append(("posts", "Standoffs 30 mm", posts))
    return plan, meshes


def camera(toward: tuple[float, float, float], up: tuple[float, float, float]):
    """Right, up and towards-the-eye directions."""
    unit = lambda v: tuple(c / math.hypot(*v) for c in v)
    cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    eye = unit(toward)
    right = unit(cross(up, eye))
    return right, cross(eye, right), eye


ISO = camera((0.9, 1.0, 0.82), (0, 0, 1))    # From the front left, above
TOP = camera((0, 0, 1), (1, 0, 0))           # Front of the robot points up
SIDE = camera((0, 1, 0), (0, 0, 1))          # Left side; the front is on the left


def drawing(meshes: list, view, shift=None) -> tuple[list, dict, tuple]:
    """The visible line pieces as (x1, y1, x2, y2), visible points per id, and the bounds."""
    right, up, eye = view
    dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
    triangles, lines = [], []
    for ident, _, mesh in meshes:
        move = shift(ident) if shift else (0, 0, 0)
        flat = []
        for p in mesh.points:
            q = (p[0] + move[0], p[1] + move[1], p[2] + move[2])
            flat.append((dot(q, right), dot(q, up), dot(q, eye)))
        welded: dict[tuple, int] = {}
        same = [welded.setdefault(tuple(round(c, 3) for c in p), i) for i, p in enumerate(mesh.points)]
        edges: dict[tuple[int, int], list] = {}
        for face in mesh.faces:
            a, b, c = (mesh.points[face[i]] for i in (0, 1, 2))
            u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            size = math.hypot(*n)
            if size < 1e-9:
                continue
            normal = tuple(k / size for k in n)
            for i in range(len(face)):
                p, q = same[face[i]], same[face[(i + 1) % len(face)]]
                if p != q:
                    edges.setdefault((min(p, q), max(p, q)), []).append(normal)
            if dot(normal, eye) > 1e-6:  # Only surfaces facing the eye can hide anything.
                for i in range(1, len(face) - 1):
                    triangles.append((flat[face[0]], flat[face[i]], flat[face[i + 1]]))
        for (p, q), normals in edges.items():
            facing = [dot(n, eye) > 1e-6 for n in normals]
            sharp = len(normals) < 2 or dot(normals[0], normals[1]) < 0.90
            outline = any(facing) and not all(facing)
            if outline or (sharp and any(facing)):
                lines.append((ident, flat[p], flat[q]))
    if not lines:
        return [], {}, (0, 0, 1, 1)

    cell, buckets = 4.0, {}
    for a, b, c in triangles:
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(det) < 1e-9:
            continue
        box = (min(a[0], b[0], c[0]), max(a[0], b[0], c[0]), min(a[1], b[1], c[1]), max(a[1], b[1], c[1]))
        entry = (*box, max(a[2], b[2], c[2]), c[0], c[1], c[2], a[2] - c[2], b[2] - c[2],
                 (b[1] - c[1]) / det, (c[0] - b[0]) / det, (c[1] - a[1]) / det, (a[0] - c[0]) / det)
        for i in range(int(box[0] // cell), int(box[1] // cell) + 1):
            for j in range(int(box[2] // cell), int(box[3] // cell) + 1):
                buckets.setdefault((i, j), []).append(entry)

    def hidden(x: float, y: float, z: float) -> bool:
        limit = z + NEAR
        for x0, x1, y0, y1, zmax, cx, cy, cz, za, zb, k1, k2, k3, k4 in buckets.get((int(x // cell), int(y // cell)), ()):
            if zmax <= limit or x < x0 or x > x1 or y < y0 or y > y1:
                continue
            l1 = k1 * (x - cx) + k2 * (y - cy)
            if l1 < -1e-6:
                continue
            l2 = k3 * (x - cx) + k4 * (y - cy)
            if l2 < -1e-6 or l1 + l2 > 1 + 1e-6:
                continue
            if cz + l1 * za + l2 * zb > limit:
                return True
        return False

    pieces, seen, drawn = [], {}, set()
    for ident, a, b in lines:
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length < 0.15:
            continue
        key = tuple(sorted([(round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1))]))
        count = max(int(length / STEP), 2)
        start = None
        for i in range(count):
            t = (i + 0.5) / count
            x, y, z = (a[k] + (b[k] - a[k]) * t for k in range(3))
            if not hidden(x, y, z):
                start = i if start is None else start
                seen.setdefault(ident, []).append((x, y))
                continue
            if start is not None:
                pieces.append((a, b, start / count, i / count, key))
                start = None
        if start is not None:
            pieces.append((a, b, start / count, 1.0, key))
    out = []
    for a, b, s, e, key in pieces:
        if (key, round(s, 2), round(e, 2)) not in drawn:  # Lines that fall on each other are drawn once.
            drawn.add((key, round(s, 2), round(e, 2)))
            out.append((a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s, a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e))
    xs = [v for p in out for v in (p[0], p[2])]
    ys = [v for p in out for v in (p[1], p[3])]
    return out, seen, (min(xs), min(ys), max(xs), max(ys))


class Sheet:
    def __init__(self, H: int = H) -> None:
        self.out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Segoe UI, DejaVu Sans, Arial, sans-serif">',
                    f'<rect width="{W}" height="{H}" fill="{PAPER}"/>']
        for x in range(20, W - 19, 20):
            self.line(x, 20, x, H - 20, GRID, 1.0 if (x - 20) % 100 == 0 else 0.45)
        for y in range(20, H - 19, 20):
            self.line(20, y, W - 20, y, GRID, 1.0 if (y - 20) % 100 == 0 else 0.45)
        self.rect(20, 20, W - 40, H - 40, "none", INK, 1.8)
        self.rect(28, 28, W - 56, H - 56, "none", SOFT, 0.7)

    def line(self, x1, y1, x2, y2, colour=INK, width=1.0, dash="") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.out.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{colour}" stroke-width="{width}"{extra}/>')

    def rect(self, x, y, w, h, fill=PAPER, stroke=INK, width=1.0) -> None:
        self.out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')

    def circle(self, x, y, r, fill=PAPER, stroke=ACCENT, width=1.2) -> None:
        self.out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')

    def text(self, x, y, words, size=13, colour=INK, anchor="start", bold=False, turn=0) -> None:
        weight = ' font-weight="bold"' if bold else ""
        spin = f' transform="rotate({turn} {x:.1f} {y:.1f})"' if turn else ""
        self.out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{colour}" text-anchor="{anchor}"{weight}{spin}>{escape(str(words))}</text>')

    def view(self, drawn, box, width=0.9) -> tuple:
        """Fit a drawing into box (x, y, w, h). Returns the mapping from model to sheet and the scale."""
        pieces, _, (x0, y0, x1, y1) = drawn
        scale = min(box[2] / max(x1 - x0, 1), box[3] / max(y1 - y0, 1))
        ox = box[0] + (box[2] - (x1 - x0) * scale) / 2 - x0 * scale
        oy = box[1] + (box[3] - (y1 - y0) * scale) / 2 + y1 * scale
        at = lambda u, v: (ox + u * scale, oy - v * scale)
        path = "".join("M{:.1f} {:.1f}L{:.1f} {:.1f}".format(*at(p[0], p[1]), *at(p[2], p[3])) for p in pieces)
        self.out.append(f'<path d="{path}" fill="none" stroke="{INK}" stroke-width="{width}" stroke-linecap="round"/>')
        return at, scale

    def dimension(self, a, b, offset, words, upright=False) -> None:
        """a and b are sheet points; offset is where the dimension line runs (x if upright, else y)."""
        ends = [(offset, a[1]), (offset, b[1])] if upright else [(a[0], offset), (b[0], offset)]
        for point, end in zip((a, b), ends):
            self.line(*point, *end, SOFT, 0.7, "3 3")
        self.line(*ends[0], *ends[1], ACCENT, 1.0)
        for (x, y), sign in zip(ends, (1, -1)):
            (tx, ty) = ends[1] if sign == 1 else ends[0]
            size = math.hypot(tx - x, ty - y) or 1
            ux, uy = (tx - x) / size, (ty - y) / size
            self.out.append(f'<path d="M{x:.1f} {y:.1f}L{x + ux * 9 - uy * 3:.1f} {y + uy * 9 + ux * 3:.1f}L{x + ux * 9 + uy * 3:.1f} {y + uy * 9 - ux * 3:.1f}Z" fill="{ACCENT}"/>')
        mx, my = (ends[0][0] + ends[1][0]) / 2, (ends[0][1] + ends[1][1]) / 2
        if upright:
            self.text(mx - 6, my, words, 13, ACCENT, "middle", turn=-90)
        else:
            self.text(mx, my - 6, words, 13, ACCENT, "middle")

    def svg(self) -> str:
        return "\n".join(self.out) + "\n</svg>\n"


def _anchor(points: list) -> tuple[float, float]:
    """A visible point near the middle of what can be seen of a part."""
    mx, my = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
    return min(points, key=lambda p: (p[0] - mx) ** 2 + (p[1] - my) ** 2)


def _groups(meshes: list) -> list[dict]:
    """Numbered rows of the parts table; same parts share a number."""
    rows: dict[str, dict] = {}
    for ident, name, _ in meshes:
        rows.setdefault(name, {"name": name, "ids": []})["ids"].append(ident)
    for row in rows.values():
        row["qty"] = len(row["ids"])
    return [{**row, "number": i} for i, row in enumerate(rows.values(), 1)]


def _explode(plan: dict):
    """How far each thing moves in the exploded view."""
    under = {i["id"] for i in plan["items"] if i["under"]}
    decks = {i["id"]: i["deck"] for i in plan["items"]}

    def shift(ident: str) -> tuple[float, float, float]:
        base = ident.removesuffix("_post")
        if ident.startswith("wheel"):
            return (0, 75 if plan["wheels"][int(ident[5:])][1] > 0 else -75, -55)
        if ident.startswith("plate"):
            return (0, 0, int(ident[5:]) * 70)
        if ident == "posts":
            return (0, 0, 35)
        if ident.endswith("_post"):
            return (0, 0, -35)
        if base in under:
            return (0, 0, -70)
        return (0, 0, 45 + decks.get(ident, 0) * 70)

    return shift


def render(design: dict, values: dict) -> tuple[str, dict]:
    """The sheet as SVG and the facts written on it."""
    plan, meshes = scene(design, values)
    rows = _groups(meshes)
    iso, top, side = drawing(meshes, ISO), drawing(meshes, TOP), drawing(meshes, SIDE)
    apart = drawing(meshes, ISO, _explode(plan))
    every = [p for _, _, m in meshes for p in m.points]
    low, high = [min(p[i] for p in every) for i in range(3)], [max(p[i] for p in every) for i in range(3)]
    size = [round(high[i] - low[i]) for i in range(3)]
    plate_grams = sum(s.volume() for s in body.plates(plan)) / 1000 * body.PLA
    weight = body.budget(design, plan, plate_grams)
    sheet = Sheet()
    title = str(design.get("title") or "Design")

    sheet.text(50, 62, title.upper()[:60], 26, bold=True)
    sheet.text(50, 84, "3D ASSEMBLY VIEW", 13, SOFT)

    # The main view, with a label for every kind of part in two columns.
    at, _ = sheet.view(iso, (270, 110, 520, 490))
    marks = []
    for row in rows:
        points = [p for ident in row["ids"] for p in iso[1].get(ident, [])]
        if row["ids"][0] in iso[1] and len(iso[1][row["ids"][0]]) > 20:
            points = iso[1][row["ids"][0]]
        if points:
            marks.append((*at(*_anchor(points)), row))
    marks.sort(key=lambda m: m[0])
    half = (len(marks) + 1) // 2
    for column, group in enumerate((marks[:half], marks[half:])):
        group.sort(key=lambda m: m[1])
        gap = 46
        placed, last = [], 100.0
        for x, y, row in group:
            last = max(y, last + gap)
            placed.append(last)
        over = max((placed[-1] - 600) if placed else 0, 0)
        for (x, y, row), ly in zip(group, placed):
            ly -= over
            label = f"{row['name']}" + (f"  x{row['qty']}" if row["qty"] > 1 else "")
            label = label if len(label) <= 30 else label[:29] + "…"
            edge = 250 if column == 0 else 810
            elbow = edge + 18 if column == 0 else edge - 18
            sheet.line(x, y, elbow, ly, ACCENT, 0.9)
            sheet.line(elbow, ly, edge, ly, ACCENT, 0.9)
            sheet.circle(x, y, 2.6, ACCENT)
            bx = edge - 11 if column == 0 else edge + 11
            sheet.circle(bx, ly, 11)
            sheet.text(bx, ly + 4.5, row["number"], 12, ACCENT, "middle", True)
            tx = bx - 17 if column == 0 else bx + 17
            sheet.text(tx, ly + 4.5, label, 13, INK, "end" if column == 0 else "start")

    # Top view with plate and overall sizes.
    sheet.text(1070, 62, "TOP VIEW", 14, INK, "middle", True)
    sheet.text(1500, 62, "mm", 12, SOFT, "end")
    at, scale = sheet.view(top, (1140, 100, 330, 390), 0.8)
    right, up = TOP[0], TOP[1]
    flat = lambda x, y: at(x * right[0] + y * right[1], x * up[0] + y * up[1])
    sheet.dimension(flat(0, high[1]), flat(0, low[1]), 84, f"{size[1]} overall width")
    sheet.dimension(flat(high[0], high[1]), flat(low[0], high[1]), flat(0, high[1])[0] - 22, f"{size[0]} overall length", True)
    sheet.dimension(flat(plan["length"] / 2, -plan["width"] / 2), flat(-plan["length"] / 2, -plan["width"] / 2), 1508, f"{plan['length']:g} body plate", True)
    sheet.dimension(flat(-plan["length"] / 2, plan["width"] / 2), flat(-plan["length"] / 2, -plan["width"] / 2), 512, f"{plan['width']:g} body plate")

    # Side view with heights.
    sheet.text(380, 662, "SIDE VIEW (left)", 14, INK, "middle", True)
    at, scale = sheet.view(side, (110, 690, 480, 250), 0.8)
    right = SIDE[0]
    flat = lambda x, z: at(x * right[0], z)
    ground = flat(0, low[2])[1]
    sheet.line(70, ground, 640, ground, SOFT, 1.2)
    for x in range(80, 640, 18):
        sheet.line(x, ground, x - 9, ground + 9, SOFT, 0.6)
    front = flat(high[0], low[2])[0]
    sheet.dimension(flat(high[0], high[2]), flat(high[0], low[2]), front - 30, f"{size[2]} high", True)
    sheet.dimension(flat(high[0], low[2]), flat(low[0], low[2]), ground + 38, f"{size[0]} long")
    if plan["wheels"]:
        x = plan["wheels"][0][0]
        hub = flat(x, -body.AXLE)
        sheet.line(hub[0], hub[1], hub[0] + 62, 708, ACCENT, 0.9)
        sheet.text(hub[0] + 66, 712, f"wheel ⌀{body.WHEEL[0]:g} x {body.WHEEL[1]:g}", 13, ACCENT)

    # Exploded view.
    sheet.text(850, 662, "EXPLODED VIEW", 14, INK, "middle", True)
    at, _ = sheet.view(apart, (655, 680, 395, 405), 0.65)
    for row in rows:
        points = apart[1].get(row["ids"][0], [])
        if points:
            x, y = at(*_anchor(points))
            sheet.circle(x, y, 9)
            sheet.text(x, y + 4, row["number"], 11, ACCENT, "middle", True)

    # Parts table.
    left, y = 1060, 540
    height = 24 * (len(rows) + 1)
    sheet.rect(left, y, 510, height)
    sheet.text(left + 12, y + 17, "No.", 12, SOFT)
    sheet.text(left + 60, y + 17, "PART", 12, SOFT)
    sheet.text(left + 498, y + 17, "QTY", 12, SOFT, "end")
    for row in rows:
        y += 24
        sheet.line(left, y, left + 510, y, SOFT, 0.6)
        sheet.text(left + 16, y + 17, row["number"], 13)
        sheet.text(left + 60, y + 17, row["name"][:52], 13)
        sheet.text(left + 498, y + 17, row["qty"], 13, INK, "end")

    # Notes and title block.
    placed = {i["id"] for i in plan["items"]}
    loose = [p["name"] for p in design["parts"] if p["id"] not in placed and p["type"] != "motor"]
    simple = sorted({i["name"] for i in plan["items"] if i["lib"] not in sheet_parts.MODELLED})
    notes = ["Sizes in mm, from typical parts. Measure your real parts before printing.",
             "Wiring is not drawn here: see shop/wiring.md."]
    if loose:
        notes.append("Not on the plate: " + ", ".join(loose)[:66])
    if simple:
        notes.append("Simple shape only: " + ", ".join(simple)[:66])
    for i, note in enumerate(notes):
        sheet.text(1060, 912 - 19 * (len(notes) - 1 - i), note, 12, SOFT)
    top_edge = 930
    sheet.rect(1060, top_edge, 510, 171, PAPER, INK, 1.8)
    sheet.text(1076, top_edge + 30, "PROJECT: " + title.upper()[:38], 18, bold=True)
    cells = [("Overall L x W x H", f"{size[0]} x {size[1]} x {size[2]} mm"), ("Built weight", f"about {weight['grams']} g"),
             ("Battery run time", f"about {weight['minutes']} min" if weight["minutes"] else "USB powered"),
             ("Board", "Arduino Uno" if design.get("board") == "uno" else "ESP32"), ("Scale", "fit to sheet"), ("Drawn", f"FRIDAY, {date.today().isoformat()}")]
    for i, (name, value) in enumerate(cells):
        y = top_edge + 44 + i * 21
        sheet.line(1060, y, 1570, y, SOFT, 0.6)
        sheet.text(1076, y + 15, name, 12, SOFT)
        sheet.text(1240, y + 15, value, 13)
    facts = {"size": size, "grams": weight["grams"], "parts": [(r["number"], r["name"], r["qty"]) for r in rows]}
    return sheet.svg(), facts


def _size_words(meshes: list, name: str) -> str:
    """The size of one of the parts with this name."""
    points = next(m for _, n, m in meshes if n == name).points
    return " x ".join(f"{max(p[i] for p in points) - min(p[i] for p in points):.0f}" for i in range(3)) + " mm"


def wires3d(design: dict, plan: dict) -> tuple[list[dict], int]:
    """Each wire of the wiring sheet (same number and colour) with its two ends in space."""
    from mars.workspace import wiring  # wiring draws on this module's sheet.

    parts, wires = wiring._facts(design)
    items = {i["id"]: i for i in plan["items"]}
    shift = _explode(plan)
    out, missing = [], 0
    for wire in wires:
        if not all(owner in items for owner, _ in wire["ends"]):
            missing += 1  # LEDs, buttons and resistors have no place on the body.
            continue
        (a, pa), (b, pb) = wire["ends"]
        out.append({"number": wire["number"], "colour": wire["colour"],
                    "text": f"{wire['number']}. {wire['word']} wire: {parts[a]['name']} {pa.upper()}  to  {parts[b]['name']} {pb.upper()}",
                    "ends": [{"at": [round(c, 2) for c in sheet_parts.pin(items[o], p)], "shift": shift(o)} for o, p in wire["ends"]],
                    "names": [items[a]["name"], items[b]["name"]]})
    return out, missing


def model(design: dict, values: dict, prices: dict[str, str]) -> dict:
    """The same parts as the sheet, for the screen to draw in 3D. prices maps a part name to words."""
    plan, meshes = scene(design, values)
    shift = _explode(plan)
    names = {p["id"]: p["name"] for p in design["parts"]} | {"board": "Arduino Uno" if design["board"] == "uno" else "ESP32"}
    motors = dict(zip((p["id"] for p in design["parts"] if p["type"] == "motor"), ("left motor", "right motor") if plan["robot"] else ()))

    def end(node: str) -> str:
        owner, pin = node.split(".", 1)
        return f"{motors[owner]}, wire {pin}" if owner in motors else f"{names.get(owner, owner)} {pin.upper()}"

    counts = {r["name"]: r for r in _groups(meshes)}
    parts = []
    for ident, name, mesh in meshes:
        ids = set(counts[name]["ids"])
        wires = [f"{end(a)}  to  {end(b)}" for a, b in design["wires"] if a.split(".")[0] in ids or b.split(".")[0] in ids]
        parts.append({"name": name, "qty": counts[name]["qty"], "shift": shift(ident),
                      "points": [round(c, 2) for p in mesh.points for c in p], "faces": mesh.faces,
                      "about": {"size": _size_words(meshes, name), "wires": wires, "price": prices.get(name, "Price: not typed yet")}})
    every = [p for _, _, m in meshes for p in m.points]
    size = [round(max(p[i] for p in every) - min(p[i] for p in every)) for i in range(3)]
    wires, missing = wires3d(design, plan)
    return {"parts": parts, "size": size, "floor": min(p[2] for p in every), "wires": wires, "missing": missing, "width": plan["width"],
            "foot": f"{str(design.get('title') or 'Design')}  ·  {size[0]} x {size[1]} x {size[2]} mm  ·  drag to turn, scroll to zoom, right-drag to move"}


def page(svg: str, title: str) -> str:
    """A page that prints the sheet on one landscape sheet, for Save as PDF."""
    return (f'<!doctype html>\n<meta charset="utf-8">\n<title>{escape(title)} blueprint</title>\n'
            "<style>@page{size:landscape;margin:0}html,body{margin:0;background:#0c2340}"
            "svg{display:block;width:100vw;height:auto;max-height:100vh}"
            "*{-webkit-print-color-adjust:exact;print-color-adjust:exact}"
            "button{position:fixed;right:12px;top:12px;padding:8px 14px}@media print{button{display:none}}</style>\n"
            '<button onclick="print()">Print / Save as PDF</button>\n' + svg)


def make(design: dict, values: dict, folder: Path) -> dict:
    svg, facts = render(design, values)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "blueprint.svg").write_text(svg, encoding="utf-8")
    (folder / "blueprint.html").write_text(page(svg, str(design.get("title") or "Design")), encoding="utf-8")
    return {"svg": svg, **facts}
