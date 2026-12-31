"""A circuit board that plugs onto an Arduino Uno, with the files a board maker needs.

LEDs, resistors, buttons and buzzers are soldered on it. Each module gets a row of pins to
cable it to. Motor power never goes through this board. Two copper layers, routed here and
checked here before anything is written. Millimetres, x right, y up, the Uno's USB at the left.
"""

import heapq
import math
import zipfile
from pathlib import Path

from mars.workspace import library

PITCH, GRID = 2.54, 0.254
CLEAR, SIGNAL, POWER = 0.2, 0.35, 0.8
VIA, VIA_DRILL = 0.8, 0.4
HEIGHT, WIDTH, MAX_WIDTH = 53.34, 68.58, 101.6
LAYERS = ("F", "B")

UNO = {**{name: (27.94 + i * PITCH, 2.54) for i, name in enumerate(("NC", "IOREF", "RESET", "3V3", "5V", "GND", "GND2", "VIN"))},
       **{f"A{i}": (50.8 + i * PITCH, 2.54) for i in range(6)},
       **{f"D{i}": (63.5 - i * PITCH, 50.8) for i in range(8)},
       **{f"D{i}": (41.656 - (i - 8) * PITCH, 50.8) for i in range(8, 14)},
       **{name: (26.416 - i * PITCH, 50.8) for i, name in enumerate(("GND3", "AREF", "SDA", "SCL"))}}
ON_BOARD = {"led", "resistor", "button", "buzzer"}
HIGH_CURRENT = {"vs", "vm", "out1", "out2", "out3", "out4", "ao1", "ao2", "bo1", "bo2"}
ORDER = {"servo_sg90": "gnd vcc signal"}  # The order of the servo's own plug.


def _nets(design: dict) -> tuple[dict, list[str]]:
    """net name -> the nodes on this board, and the connections that must be wired directly."""
    from mars.workspace import engineer

    parts = {p["id"]: p for p in design["parts"]}
    parent: dict[str, str] = {}

    def root(node: str) -> str:
        while parent.setdefault(node, node) != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    direct = []
    for wire in design["wires"]:
        ends = []
        for end in wire:
            owner, _, pin = end.partition(".")
            if owner == "board":
                pin = engineer._board_pin(pin, "uno")
            else:
                pin = library.pin(parts[owner], pin.lower())
            ends.append((owner, pin))
        off = [o != "board" and (parts[o]["type"] == "motor" or p in HIGH_CURRENT) for o, p in ends]
        if any(off):
            say = lambda o, p: (f"Uno {p}" if o == "board" else f"{o} motor, wire {p}" if parts[o]["type"] == "motor" else
                                f"battery {p}" if parts[o]["type"] == "battery" else f"{o} {p.upper()}")
            direct.append(" → ".join(say(o, p) for o, p in ends))
            continue
        parent[root(".".join(ends[0]))] = root(".".join(ends[1]))
    groups: dict[str, list[str]] = {}
    for node in list(parent):
        groups.setdefault(root(node), []).append(node)
    nets = {}
    for number, nodes in enumerate(sorted(groups.values(), key=min)):
        pins = sorted(n[6:] for n in nodes if n.startswith("board."))
        name = next((p for p in ("GND", "5V", "3V3", "VIN") if p in pins), pins[0] if pins else f"N{number}")
        if len(nodes) > 1:
            nets[name if name not in nets else f"{name}_{number}"] = sorted(nodes)
    return nets, direct


def _footprints(design: dict, nets: dict) -> list[dict]:
    """What goes on the board, each with pads placed from its own lower left corner."""
    used = {node for nodes in nets.values() for node in nodes}
    made = []
    for part in design["parts"]:
        ident, kind, lib = part["id"], part["type"], part.get("part", "")
        have = [n.split(".", 1)[1] for n in used if n.split(".", 1)[0] == ident]
        if not have or kind == "motor":
            continue
        if kind == "resistor":
            pads, size, title = [("1", 1.0, 0.0), ("2", 1.0, 10.16)], (5.5, 10.16), f"{ident} {part['value']}".strip()
        elif kind in {"led", "buzzer"}:
            gap = PITCH if kind == "led" else 7.62
            pads, size, title = [("+", 1.0, gap), ("-", 1.0, 0.0)], (6.0, gap), ident
        elif kind == "button":  # A 6 mm switch: each side's two legs are joined inside it.
            pads, size, title = [("1", 0.0, 0.0), ("1", 6.5, 0.0), ("2", 0.0, 4.5), ("2", 6.5, 4.5)], (6.5, 4.5), ident
        else:
            every = ORDER.get(lib, library.PARTS.get(lib, {}).get("pins", "")).split()
            names = [p for p in every if p in have] if kind in {"motor_driver", "battery"} or not every else every
            names += sorted(set(have) - set(names))
            if kind == "battery":
                names = [p for p in ("+", "-") if p in have]
            top = len(names) - 1
            pads = [(name, 1.0, (top - i) * PITCH) for i, name in enumerate(names)]
            size, title = (7.0, top * PITCH), ident
        made.append({"id": ident, "kind": kind, "title": title, "name": part["name"], "pads": pads, "size": size, "header": kind not in ON_BOARD})
    return made


def _place(prints: list[dict]) -> float:
    """Columns from left to right, clear of the Uno's own rows. Returns the board's width."""
    low, high, x, y, wide = 6.0, 46.5, 18.0, 46.5, 0.0
    order = sorted(prints, key=lambda f: (f["header"], f["id"] if not f["header"] else ""))
    for foot in order:
        w, h = foot["size"]
        need = h + 3.6  # Room above for its name.
        if need > high - low:
            raise ValueError(f"{foot['name']} has too many pins for this board")
        if y - need < low:
            x, y, wide = x + wide + 1.5, high, 0.0
        foot["x"], foot["y"] = x, y - 2.0 - h - 0.6
        y -= need
        wide = max(wide, w)
    right = x + wide + 2.0
    if right > MAX_WIDTH:
        raise ValueError("Too many parts for one board on the Uno")
    return max(WIDTH, round(right, 2))


def _pads(prints: list[dict], nets: dict) -> list[dict]:
    owner = {node: name for name, nodes in nets.items() for node in nodes}
    pads = []
    for name, (x, y) in UNO.items():
        real = name.rstrip("23") if name.startswith("GND") else name
        net = owner.get("board." + real, "")
        pads.append({"ref": "U1", "pin": real, "x": x, "y": y, "d": 1.6, "drill": 1.0, "net": net})
    for foot in prints:
        for pin, dx, dy in foot["pads"]:
            pads.append({"ref": foot["id"], "pin": pin, "x": round(foot["x"] + dx, 3), "y": round(foot["y"] + dy, 3), "d": 1.7, "drill": 1.0,
                         "net": owner.get(f"{foot['id']}.{pin}", "")})
    return pads


def _distance(px: float, py: float, a: tuple, b: tuple) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / (dx * dx + dy * dy or 1.0)))
    return math.hypot(px - a[0] - t * dx, py - a[1] - t * dy)


class _Router:
    def __init__(self, width: float, pads: list[dict]):
        self.nx, self.ny, self.pads = int(width / GRID) + 1, int(HEIGHT / GRID) + 1, pads
        self.tracks: list[tuple] = []  # (net, layer, a, b, width)
        self.vias: list[tuple] = []    # (net, x, y)

    def mark(self, grid: bytearray, a: tuple, b: tuple, reach: float) -> None:
        for i in range(max(0, int((min(a[0], b[0]) - reach) / GRID)), min(self.nx, int((max(a[0], b[0]) + reach) / GRID) + 2)):
            for j in range(max(0, int((min(a[1], b[1]) - reach) / GRID)), min(self.ny, int((max(a[1], b[1]) + reach) / GRID) + 2)):
                if _distance(i * GRID, j * GRID, a, b) < reach:
                    grid[j * self.nx + i] = 1

    def blocked(self, net: str, half: float) -> list[bytearray]:
        grids = [bytearray(self.nx * self.ny) for _ in LAYERS]
        edge = int((half + 0.52) / GRID) + 1  # Makers want copper well inside the edge.
        for grid in grids:
            for j in range(self.ny):
                for i in range(self.nx):
                    if i < edge or j < edge or i >= self.nx - edge or j >= self.ny - edge:
                        grid[j * self.nx + i] = 1
        for pad in self.pads:
            if pad["net"] != net or not net:
                for grid in grids:
                    self.mark(grid, (pad["x"], pad["y"]), (pad["x"], pad["y"]), pad["d"] / 2 + CLEAR + half + 0.02)
        for other, layer, a, b, width in self.tracks:
            if other != net:
                self.mark(grids[layer], a, b, width / 2 + CLEAR + half + 0.02)
        for other, x, y in self.vias:
            if other != net:
                for grid in grids:
                    self.mark(grid, (x, y), (x, y), VIA / 2 + CLEAR + half + 0.02)
        return grids

    def cells(self, pad: dict) -> list[int]:
        ci, cj, r = round(pad["x"] / GRID), round(pad["y"] / GRID), pad["d"] / 2 - 0.3
        return [j * self.nx + i for i in range(ci - 3, ci + 4) for j in range(cj - 3, cj + 4)
                if 0 <= i < self.nx and 0 <= j < self.ny and math.hypot(i * GRID - pad["x"], j * GRID - pad["y"]) <= r]

    def connect(self, net: str, width: float) -> bool:
        mine = [p for p in self.pads if p["net"] == net]
        tree = {(layer, c): mine[0] for layer in (0, 1) for c in self.cells(mine[0])}
        waiting = mine[1:]
        while waiting:
            grids = self.blocked(net, width / 2)
            no_via = self.blocked(net, VIA / 2)
            goals = {c: p for p in waiting for c in self.cells(p)}
            best = {state: 0.0 for state in tree}
            came: dict = {}
            queue = [(0.0, layer, c) for layer, c in tree]
            heapq.heapify(queue)
            found = None
            while queue:
                cost, layer, at = heapq.heappop(queue)
                if cost > best[(layer, at)]:
                    continue
                if at in goals:
                    found = (layer, at)
                    break
                i, j = at % self.nx, at // self.nx
                moves = [(layer, at + dx + dy * self.nx, step) for dx, dy, step in
                         ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.42), (1, -1, 1.42), (-1, 1, 1.42), (-1, -1, 1.42))
                         if 0 <= i + dx < self.nx and 0 <= j + dy < self.ny]
                if not no_via[0][at] and not no_via[1][at]:
                    moves.append((1 - layer, at, 12))
                previous = came.get((layer, at))
                for next_layer, cell, step in moves:
                    if grids[next_layer][cell]:
                        continue
                    turn = 0.2 if previous and previous[0] == layer == next_layer and at - previous[1] != cell - at else 0.0
                    total = cost + step + turn
                    if total < best.get((next_layer, cell), 1e18):
                        best[(next_layer, cell)] = total
                        came[(next_layer, cell)] = (layer, at)
                        heapq.heappush(queue, (total, next_layer, cell))
            if not found:
                return False
            path = [found]
            while path[-1] in came and path[-1] not in tree:
                path.append(came[path[-1]])
            reached, start = goals[found[1]], tree[path[-1]] if path[-1] in tree else mine[0]
            self.lay(net, width, path[::-1], start, reached)
            for state in path:
                tree.setdefault(state, reached)
            for layer in (0, 1):
                for c in self.cells(reached):
                    tree[(layer, c)] = reached
            waiting.remove(reached)
        return True

    def lay(self, net: str, width: float, path: list, start: dict, end: dict) -> None:
        point = lambda c: (round((c % self.nx) * GRID, 3), round((c // self.nx) * GRID, 3))
        at = lambda pad: (round(pad["x"], 3), round(pad["y"], 3))

        def join(cell: int, layer: int) -> None:
            # The short stub from a cell inside a pad to the pad's centre, so other programs see the joint.
            for pad in (start, end):
                if cell in self.cells(pad):
                    self.tracks.append((net, layer, point(cell), at(pad), width))

        join(path[0][1], path[0][0])
        first = 0
        for k in range(1, len(path)):
            layer, cell = path[k]
            last_layer, last = path[k - 1]
            if layer != last_layer:
                self.vias.append((net, *point(cell)))
                first = k
                continue
            ahead = path[k + 1] if k + 1 < len(path) else None
            if not ahead or ahead[0] != layer or ahead[1] - cell != cell - last:
                if path[first][1] != cell:
                    self.tracks.append((net, layer, point(path[first][1]), point(cell), width))
                first = k
        join(path[-1][1], path[-1][0])


def route(width: float, pads: list[dict], nets: dict) -> _Router:
    count = lambda n: sum(p["net"] == n for p in pads)
    span = lambda n: (max(p["x"] for p in pads if p["net"] == n) - min(p["x"] for p in pads if p["net"] == n))
    order = sorted((n for n in nets if count(n) > 1), key=lambda n: (n == "GND", span(n), count(n)))
    for _ in range(8):
        router = _Router(width, pads)
        failed = next((n for n in order if not router.connect(n, POWER if n in {"GND", "5V", "3V3", "VIN"} else SIGNAL)), None)
        if failed is None:
            return router
        order.remove(failed)
        order.insert(0, failed)
    raise ValueError("I could not route this board. Nothing was written")


def verify(board: dict) -> list[str]:
    """Every net joined, and no two nets closer than the maker's limit."""
    pads, tracks, vias = board["pads"], board["tracks"], board["vias"]
    problems = []
    shapes = [(p["net"] or f"pad{i}", layer, (p["x"], p["y"]), (p["x"], p["y"]), p["d"] / 2) for i, p in enumerate(pads) for layer in (0, 1)]
    shapes += [(n, layer, a, b, w / 2) for n, layer, a, b, w in tracks]
    shapes += [(n, layer, (x, y), (x, y), VIA / 2) for n, x, y in vias for layer in (0, 1)]

    def gap(one, two) -> float:
        (_, _, a, b, r), (_, _, c, d, s) = one, two
        side = lambda p, q, t: (q[0] - p[0]) * (t[1] - p[1]) - (q[1] - p[1]) * (t[0] - p[0])
        if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
            return -r - s
        return min(_distance(*a, c, d), _distance(*b, c, d), _distance(*c, a, b), _distance(*d, a, b)) - r - s

    joined = list(range(len(shapes)))

    def root(i: int) -> int:
        while joined[i] != i:
            joined[i] = joined[joined[i]]
            i = joined[i]
        return i

    through = {}
    for i, shape in enumerate(shapes):
        if shape[2] == shape[3]:  # Pads and vias go through both layers.
            joined[root(i)] = root(through.setdefault((shape[0], shape[2]), i))
        for j in range(i):
            other = shapes[j]
            if shape[1] != other[1]:
                continue
            d = gap(shape, other)
            if shape[0] != other[0] and d < CLEAR - 0.001:
                problems.append(f"{shape[0]} and {other[0]} are too close")
            elif shape[0] == other[0] and d <= 0:
                joined[root(i)] = root(j)
    for net in board["nets"]:
        groups = {root(i) for i, s in enumerate(shapes) if s[0] == net and s[2] == s[3] and s[4] > VIA / 2}
        if len(groups) > 1:
            problems.append(f"{net} is not fully joined")
    return sorted(set(problems))


# Capital letters and digits as strokes on a 4 wide, 6 high grid.
FONT = {k: [[(int(p[0]), int(p[1])) for p in line.split()] for line in v.split(";")] for k, v in {
    "A": "00 04 26 44 40;02 42", "B": "00 06 36 45 34 03;34 43 41 30 00", "C": "45 36 16 05 01 10 30 41", "D": "00 06 26 44 42 20 00",
    "E": "46 06 00 40;03 33", "F": "46 06 00;03 33", "G": "45 36 16 05 01 10 30 41 43 23", "H": "00 06;40 46;03 43", "I": "10 30;20 26;16 36",
    "J": "46 41 30 10 01", "K": "00 06;46 02;13 40", "L": "06 00 40", "M": "00 06 23 46 40", "N": "00 06 40 46", "O": "10 01 05 16 36 45 41 30 10",
    "P": "00 06 36 45 44 33 03", "Q": "10 01 05 16 36 45 41 30 10;22 40", "R": "00 06 36 45 44 33 03;23 40", "S": "45 36 16 05 04 13 33 42 41 30 10 01",
    "T": "06 46;26 20", "U": "06 01 10 30 41 46", "V": "06 20 46", "W": "06 10 23 30 46", "X": "00 46;06 40", "Y": "06 23 46;23 20", "Z": "06 46 00 40",
    "0": "10 01 05 16 36 45 41 30 10;01 45", "1": "15 26 20;10 30", "2": "05 16 36 45 44 00 40", "3": "05 16 36 45 34 23;34 43 41 30 10 01",
    "4": "30 36 02 42", "5": "46 06 03 33 42 41 30 10 01", "6": "36 16 05 01 10 30 41 42 33 03", "7": "06 46 20",
    "8": "13 04 05 16 36 45 44 33 13 02 01 10 30 41 42 33", "9": "10 30 41 45 36 16 05 04 13 43", "+": "21 25;03 43", "-": "03 43", ".": "20 21", "_": "00 40",
}.items()}


def strokes(text: str, x: float, y: float, height: float = 1.1) -> list[tuple]:
    out, s = [], height / 6
    for char in text.upper():
        for line in FONT.get(char, []):
            out += [((round(x + a[0] * s, 3), round(y + a[1] * s, 3)), (round(x + b[0] * s, 3), round(y + b[1] * s, 3))) for a, b in zip(line, line[1:])]
        x += 5.4 * s
    return out


def build(design: dict) -> dict:
    """The routed board. Raises ValueError with a plain reason when it cannot be made."""
    if design["board"] != "uno":
        raise ValueError("The circuit board is only for the Arduino Uno so far")
    nets, direct = _nets(design)
    if not nets:
        raise ValueError("This design has nothing to put on a board")
    prints = _footprints(design, nets)
    width = _place(prints)
    pads = _pads(prints, nets)
    router = route(width, pads, nets)
    silk = strokes(design["title"][:28], 19, 47.6, 1.0)
    for foot in prints:
        silk += strokes(foot["title"][:8], foot["x"], foot["y"] + foot["size"][1] + 1.5, 1.1)
        if foot["header"]:
            for pin, dx, dy in foot["pads"]:
                silk += strokes(pin[:6], foot["x"] + 2.3, foot["y"] + dy - 0.55, 1.1)
        elif foot["kind"] in {"led", "buzzer"}:
            silk += strokes("+", foot["x"] + 2.3, foot["y"] + foot["pads"][0][2] - 0.55, 1.1)
    board = {"title": design["title"], "width": width, "height": HEIGHT, "pads": pads, "tracks": router.tracks, "vias": router.vias,
             "silk": silk, "nets": [n for n in nets if sum(p["net"] == n for p in pads) > 1], "prints": prints, "direct": direct}
    if problems := verify(board):
        raise ValueError("My own check failed, so nothing was written: " + "; ".join(problems[:3]))
    return board


def _gerber(function: str, flashes: list, lines: list) -> str:
    """flashes: (diameter, x, y). lines: (width, a, b)."""
    sizes = sorted({d for d, *_ in flashes} | {w for w, *_ in lines})
    code = {d: 10 + i for i, d in enumerate(sizes)}
    number = lambda v: str(round(v * 1e6))
    out = [f"%TF.FileFunction,{function}*%", "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%", "G01*"] + [f"%ADD{code[d]}C,{d:.3f}*%" for d in sizes]
    for d in sizes:
        out.append(f"D{code[d]}*")
        out += [f"X{number(x)}Y{number(y)}D03*" for size, x, y in flashes if size == d]
        for width, a, b in lines:
            if width == d:
                out += [f"X{number(a[0])}Y{number(a[1])}D02*", f"X{number(b[0])}Y{number(b[1])}D01*"]
    return "\n".join(out + ["M02*"]) + "\n"


def gerbers(board: dict) -> dict[str, str]:
    pads, w, h = board["pads"], board["width"], board["height"]
    files = {}
    for layer, (name, end, side) in enumerate((("F_Cu", "gtl", "L1,Top"), ("B_Cu", "gbl", "L2,Bot"))):
        files[f"board-{name}.{end}"] = _gerber(f"Copper,{side}", [(p["d"], p["x"], p["y"]) for p in pads] + [(VIA, x, y) for _, x, y in board["vias"]],
                                               [(width, a, b) for _, at, a, b, width in board["tracks"] if at == layer])
    for name, end, side in (("F_Mask", "gts", "Top"), ("B_Mask", "gbs", "Bot")):
        files[f"board-{name}.{end}"] = _gerber(f"Soldermask,{side}", [(p["d"] + 0.1, p["x"], p["y"]) for p in pads], [])
    files["board-F_Silkscreen.gto"] = _gerber("Legend,Top", [], [(0.15, a, b) for a, b in board["silk"]])
    corners = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    files["board-Edge_Cuts.gm1"] = _gerber("Profile,NP", [], [(0.1, a, b) for a, b in zip(corners, corners[1:])])
    holes = [(p["drill"], p["x"], p["y"]) for p in pads] + [(VIA_DRILL, x, y) for _, x, y in board["vias"]]
    tools = sorted({d for d, *_ in holes})
    drill = ["M48", "METRIC,TZ"] + [f"T{i + 1}C{d:.3f}" for i, d in enumerate(tools)] + ["%", "G90", "G05"]
    for i, d in enumerate(tools):
        drill.append(f"T{i + 1}")
        drill += [f"X{x:.3f}Y{y:.3f}" for size, x, y in holes if size == d]
    files["board-PTH.drl"] = "\n".join(drill + ["M30"]) + "\n"
    return files


def kicad(board: dict) -> str:
    """The same board for KiCad, to look at or change."""
    h = board["height"]
    y = lambda v: round(h - v, 3)  # KiCad counts downwards.
    number = {name: i + 1 for i, name in enumerate(board["nets"])}
    net = lambda name: f'(net {number[name]} "{name}")' if name in number else ""
    out = ['(kicad_pcb (version 20221018) (generator mars)', ' (general (thickness 1.6))', ' (paper "A4")',
           ' (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user) (38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user))',
           ' (setup (pad_to_mask_clearance 0.05))', ' (net 0 "")'] + [f' (net {i} "{n}")' for n, i in number.items()]
    refs: dict[str, list] = {}
    for pad in board["pads"]:
        refs.setdefault(pad["ref"], []).append(pad)
    for ref, pads in refs.items():
        out.append(f' (footprint "mars:{ref}" (layer "F.Cu") (at 0 0)\n  (fp_text reference "{ref}" (at {pads[0]["x"]} {y(pads[0]["y"])}) (layer "F.SilkS") hide (effects (font (size 1 1) (thickness 0.15))))')
        out += [f'  (pad "{p["pin"]}" thru_hole circle (at {p["x"]} {y(p["y"])}) (size {p["d"]} {p["d"]}) (drill {p["drill"]}) (layers "*.Cu" "*.Mask") {net(p["net"])})'
                for p in pads]
        out.append(" )")
    out += [f' (segment (start {a[0]} {y(a[1])}) (end {b[0]} {y(b[1])}) (width {w}) (layer "{LAYERS[layer]}.Cu") (net {number[n]}))'
            for n, layer, a, b, w in board["tracks"]]
    out += [f' (via (at {x} {y(v)}) (size {VIA}) (drill {VIA_DRILL}) (layers "F.Cu" "B.Cu") (net {number[n]}))' for n, x, v in board["vias"]]
    out += [f' (gr_line (start {a[0]} {y(a[1])}) (end {b[0]} {y(b[1])}) (stroke (width 0.15) (type solid)) (layer "F.SilkS"))' for a, b in board["silk"]]
    w = board["width"]
    corners = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    out += [f' (gr_line (start {a[0]} {y(a[1])}) (end {b[0]} {y(b[1])}) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts"))' for a, b in zip(corners, corners[1:])]
    return "\n".join(out + [")"]) + "\n"


def svg(board: dict) -> str:
    """A picture: red copper on top, blue underneath."""
    w, h = board["width"], board["height"]
    line = lambda a, b, colour, width, opacity=1.0: (f'<line x1="{a[0]}" y1="{h - a[1]:.3f}" x2="{b[0]}" y2="{h - b[1]:.3f}" stroke="{colour}" '
                                                     f'stroke-width="{width}" stroke-linecap="round" opacity="{opacity}"/>')
    dot = lambda x, y, r, colour: f'<circle cx="{x}" cy="{h - y:.3f}" r="{r}" fill="{colour}"/>'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 {w + 2} {h + 2}" width="{(w + 2) * 10:.0f}" height="{(h + 2) * 10:.0f}">',
           f'<rect width="{w}" height="{h}" rx="1.5" fill="#0d4a33"/>']
    out += [line(a, b, "#4f9dff", width) for _, layer, a, b, width in board["tracks"] if layer == 1]
    out += [line(a, b, "#ff6b5e", width, 0.9) for _, layer, a, b, width in board["tracks"] if layer == 0]
    for pad in board["pads"]:
        out += [dot(pad["x"], pad["y"], pad["d"] / 2, "#e8c25a"), dot(pad["x"], pad["y"], pad["drill"] / 2, "#06140f")]
    out += [dot(x, y, VIA / 2, "#cfd8dc") + dot(x, y, VIA_DRILL / 2, "#06140f") for _, x, y in board["vias"]]
    out += [line(a, b, "#ffffff", 0.16) for a, b in board["silk"]]
    for name, (x, y) in UNO.items():
        if any(p["ref"] == "U1" and p["x"] == x and p["y"] == y and p["net"] for p in board["pads"]):
            out.append(f'<text x="{x}" y="{h - y + (-1.3 if y > 20 else 2.2):.3f}" fill="#fff" font-size="1.1" text-anchor="middle">{name.rstrip("23") if name.startswith("GND") else name}</text>')
    return "".join(out) + "</svg>"


def order_notes(board: dict) -> str:
    on_top = [f for f in board["prints"] if not f["header"]]
    headers = [f for f in board["prints"] if f["header"]]
    lines = [f"# Circuit board: {board['title']}", "",
             f"Size {board['width']:g} x {board['height']:g} mm, 2 layers, 1.6 mm thick. Upload `gerbers.zip` to a board maker and keep their default settings.",
             "Look at the maker's preview before you pay. This board has never been made yet.", "", "## Buy for soldering", "",
             "- Male pin header, about 32 pins: soldered underneath, it plugs into the Uno.",
             f"- Pin header for the top, {sum(len(f['pads']) for f in headers)} pins." if headers else "",
             *[f"- {f['id']}: {f['name']}" for f in on_top], "", "## Pin rows", ""]
    lines += [f"- {f['id']} ({f['name']}), top to bottom: {', '.join(p for p, _, _ in f['pads'])}. Match the names printed on the module, not only the position."
              for f in headers]
    if board["direct"]:
        lines += ["", "## Wire these directly, not through the board (high current)", ""] + [f"- {d}" for d in board["direct"]]
        lines.append("- Also run the battery + and - straight to the motor driver's power and GND terminals.")
    lines += ["", "Before first power: check with a multimeter that 5V and GND are not joined."]
    return "\n".join(lines) + "\n"


def make(design: dict, folder: Path) -> dict:
    """Write every file and return what the screen shows."""
    board = build(design)
    folder.mkdir(parents=True, exist_ok=True)
    files = gerbers(board)
    with zipfile.ZipFile(folder / "gerbers.zip", "w", zipfile.ZIP_DEFLATED) as packed:
        for name, text in files.items():
            (folder / name).write_text(text, encoding="ascii")
            packed.writestr(name, text)
    (folder / "board.kicad_pcb").write_text(kicad(board), encoding="utf-8")
    (folder / "board.svg").write_text(svg(board), encoding="utf-8")
    return {"svg": svg(board), "width": board["width"], "height": board["height"], "vias": len(board["vias"]),
            "direct": board["direct"], "notes": order_notes(board)}
