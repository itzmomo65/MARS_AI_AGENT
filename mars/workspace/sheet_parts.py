"""Detailed 3D shapes of the parts, for the blueprint sheet.

Every shape is a mesh made here from typical sizes, so nothing is downloaded. x is forward,
y is left and z is up, in millimetres, the same as the body layout.
"""

import math


class Mesh:
    def __init__(self) -> None:
        self.points: list[tuple[float, float, float]] = []
        self.faces: list[list[int]] = []  # Flat polygons, anticlockwise seen from outside.

    def add(self, points, faces) -> "Mesh":
        start = len(self.points)
        self.points += [tuple(map(float, p)) for p in points]
        self.faces += [[start + i for i in f] for f in faces]
        return self

    def prism(self, ring, a: float, b: float, axis: str = "z") -> "Mesh":
        """A flat outline (anticlockwise) pushed from a to b along an axis."""
        place = {"z": lambda u, v, w: (u, v, w), "x": lambda u, v, w: (w, u, v), "y": lambda u, v, w: (v, w, u)}[axis]
        n = len(ring)
        points = [place(u, v, a) for u, v in ring] + [place(u, v, b) for u, v in ring]
        faces = [list(range(n - 1, -1, -1)), list(range(n, 2 * n))]
        faces += [[i, (i + 1) % n, (i + 1) % n + n, i + n] for i in range(n)]
        return self.add(points, faces)

    def box(self, x, y, z, w, d, h) -> "Mesh":
        """Centre x and y, bottom z."""
        return self.prism([(x - w / 2, y - d / 2), (x + w / 2, y - d / 2), (x + w / 2, y + d / 2), (x - w / 2, y + d / 2)], z, z + h)

    def cyl(self, u, v, a, b, r, axis: str = "z", n: int = 24) -> "Mesh":
        """u, v are the two other coordinates: (x, y) for z, (y, z) for x, (z, x) for y."""
        return self.prism([(u + r * math.cos(i / n * math.tau), v + r * math.sin(i / n * math.tau)) for i in range(n)], a, b, axis)

    def tube(self, u, v, a, b, outer, inner, axis: str = "z", n: int = 36) -> "Mesh":
        place = {"z": lambda p, q, w: (p, q, w), "x": lambda p, q, w: (w, p, q), "y": lambda p, q, w: (q, w, p)}[axis]
        ring = [(math.cos(i / n * math.tau), math.sin(i / n * math.tau)) for i in range(n)]
        points = [place(u + r * c, v + r * s, w) for r, w in ((outer, a), (outer, b), (inner, a), (inner, b)) for c, s in ring]
        faces = []
        for i in range(n):
            j = (i + 1) % n
            oa, ob, ia, ib = 0, n, 2 * n, 3 * n
            faces += [[oa + i, oa + j, ob + j, ob + i], [ia + j, ia + i, ib + i, ib + j],
                      [ob + i, ob + j, ib + j, ib + i], [oa + j, oa + i, ia + i, ia + j]]
        return self.add(points, faces)

    def ball(self, x, y, z, r, n: int = 20, rows: int = 10) -> "Mesh":
        points = [(x + r * math.sin(math.pi * k / rows) * math.cos(i / n * math.tau),
                   y + r * math.sin(math.pi * k / rows) * math.sin(i / n * math.tau),
                   z - r * math.cos(math.pi * k / rows)) for k in range(1, rows) for i in range(n)]
        bottom, top = len(points), len(points) + 1
        points += [(x, y, z - r), (x, y, z + r)]
        faces = [[k * n + i, k * n + (i + 1) % n, (k + 1) * n + (i + 1) % n, (k + 1) * n + i] for k in range(rows - 2) for i in range(n)]
        faces += [[bottom, (i + 1) % n, i] for i in range(n)]
        faces += [[top, (rows - 2) * n + i, (rows - 2) * n + (i + 1) % n] for i in range(n)]
        return self.add(points, faces)


def header(m: Mesh, x, y, z, count: int, axis: str = "x", height: float = 8.5) -> None:
    """A row of pin sockets or pins, 2.54 mm apart."""
    long = count * 2.54
    m.box(x, y, z, long if axis == "x" else 2.6, 2.6 if axis == "x" else long, height)
    for i in range(count):
        step = -long / 2 + 1.27 + i * 2.54
        m.box(x + (step if axis == "x" else 0), y + (step if axis == "y" else 0), z + height, 1.0, 1.0, 0.6)


def screw(m: Mesh, x, y, z) -> None:
    m.cyl(x, y, z, z + 1.6, 2.8, n=16)
    m.box(x, y, z + 1.6, 3.6, 0.8, 0.3)


def uno(x, y, z) -> Mesh:
    m, left, near = Mesh(), x - 34.3, y - 26.7
    at = lambda u, v: (left + u, near + v)
    m.box(x, y, z, 68.6, 53.4, 1.6)
    top = z + 1.6
    m.box(*at(2.0, 38.0), top, 16, 12, 10.9)          # USB-B socket, sticking out
    m.box(*at(-6.2, 38.0), top + 3, 0.5, 8, 6)
    m.box(*at(5.0, 7.5), top, 14, 9, 11)              # Power jack
    m.cyl(near + 7.5, top + 6, left - 2.3, left - 2.0, 3.2, "x")
    m.box(*at(44, 17), top + 2.2, 35, 8, 3.4)         # Microcontroller
    m.box(*at(44, 17), top, 36, 6.4, 2.2)
    for i in range(14):
        for v in (12.4, 21.6):
            m.box(*at(27.5 + i * 2.54, v), top, 0.7, 1.4, 2.6)
    m.cyl(*at(27, 17), top + 5.6, top + 5.75, 1.2, n=12)
    header(m, *at(55.5, 50.8), top, 8)
    header(m, *at(32.5, 50.8), top, 10)
    header(m, *at(37.5, 2.5), top, 8)
    header(m, *at(57.5, 2.5), top, 6)
    header(m, *at(65.2, 27), top, 3, "y", 3)
    m.box(*at(8, 49), top, 6, 6, 3).cyl(*at(8, 49), top + 3, top + 4.6, 1.7, n=14)  # Reset button
    for u in (18.0, 25.0):
        m.cyl(*at(u, 9), top, top + 7, 3.1, n=18)     # Capacitors
        m.box(*at(u, 9), top + 7, 4.2, 0.4, 0.2)
    m.box(*at(24, 27), top, 11, 4.5, 3.5)             # Crystal
    m.box(*at(20, 40), top, 7, 7, 1.0)                # USB chip
    for u, v in ((14.0, 2.5), (15.3, 50.8), (66.1, 35.6), (66.1, 7.6)):
        screw(m, *at(u, v), top)
    return m


def l298n(x, y, z) -> Mesh:
    m = Mesh()
    m.box(x, y, z, 43, 43, 1.6)
    top = z + 1.6
    m.box(x - 8, y, top, 5, 22, 3)                    # Heatsink base and fins
    m.box(x - 8, y, top + 3, 4, 23, 3)
    for k in range(6):
        m.box(x - 14 + k * 2.6, y, top + 6, 1.2, 23, 19)
    m.box(x - 14 + 6.5, y, top + 3, 14.2, 23, 3)
    m.box(x - 2.5, y, top, 5, 19.6, 16)               # The L298 chip behind it
    for side in (-1, 1):                              # Motor screw terminals
        cy = y + side * 17.5
        m.box(x - 3, cy, top, 10, 8, 10)
        for u in (-5.5, -0.5):
            m.tube(x + u, cy, top + 10, top + 10.4, 1.9, 1.0, n=12)
            m.box(x + u, cy + side * 4.1, top + 2, 3.2, 0.3, 4)
    m.box(x + 17, y - 6, top, 8, 15, 10)              # Power terminals
    for v in (-11, -6, -1):
        m.tube(x + 17, y + v, top + 10, top + 10.4, 1.9, 1.0, n=12)
    header(m, x + 16.5, y + 11, top, 6, "y", 6)
    for u, v in ((7, 8), (7, -8)):
        m.cyl(x + u, y + v, top, top + 9, 3.6, n=18)
        m.box(x + u, y + v, top + 9, 4.8, 0.4, 0.2)
    m.box(x + 8, y, top, 4, 5, 2)
    for i in (-1, 1):
        for j in (-1, 1):
            screw(m, x + i * 18.5, y + j * 18.5, top)
    return m


def tt_motor(x, y, z, side: int, reach: float) -> Mesh:
    """side is +1 for the left wheel. reach is how far out from the robot's middle the shaft goes."""
    m, back = Mesh(), x - 35
    m.box(back + 19, y, z, 38, 19, 19)                # Gearbox
    for u in (4.0, 33.0):
        m.tube(z + 9.5, back + u, y + side * 9.5, y + side * 10.6, 2.8, 1.5, "y", 14) if side > 0 else \
            m.tube(z + 9.5, back + u, y - 10.6, y - 9.5, 2.8, 1.5, "y", 14)
    m.box(back + 41, y, z + 2, 6, 17, 15)
    m.cyl(y, z + 9.5, back + 44, back + 63, 9.6, "x", 28)   # Motor can
    m.cyl(y, z + 9.5, back + 63, back + 67, 7.0, "x", 24)
    m.cyl(y, z + 9.5, back + 67, back + 69.5, 2.5, "x", 16)
    for v in (-5.5, 5.5):
        m.box(back + 66.5, y + v, z + 7.5, 4, 0.8, 4)        # Terminals
    m.box(back - 2.5, y, z + 7, 5, 3, 5)                     # Fixing tab
    start = y + side * 9.5
    end = side * reach
    m.cyl(z + 9, back + 20, min(start, end), max(start, end), 2.7, "y", 16)
    return m


def wheel(x, y, z, side: int, width: float, radius: float) -> Mesh:
    """Centre x, y, z."""
    m, a, b = Mesh(), y - width / 2, y + width / 2
    m.tube(z, x, a, b, radius - 1.2, radius - 8, "y", 48)       # Tyre
    for k in range(30):                                        # Tread blocks
        t = k / 30 * math.tau
        ring = []
        for r, dt in ((radius - 1.2, -0.06), (radius, -0.05), (radius, 0.05), (radius - 1.2, 0.06)):
            ring.append((z + r * math.sin(t + dt), x + r * math.cos(t + dt)))
        m.prism(ring[::-1], a + 2, b - 2, "y")
    face = b if side > 0 else a
    low, high = (face - 5, face - 1) if side > 0 else (face + 1, face + 5)
    m.tube(z, x, low, high, radius - 8, radius - 12, "y", 40)   # Rim
    m.cyl(z, x, low, high + (1.5 if side > 0 else 0), 6, "y", 20)
    for k in range(6):
        t = k / 6 * math.tau + 0.3
        c, s = math.cos(t), math.sin(t)
        ring = [(z + r * s + w * c, x + r * c - w * s) for r, w in ((5, -2.2), (radius - 11.5, -2.0), (radius - 11.5, 2.0), (5, 2.2))]
        m.prism(ring[::-1], low + 0.8, high - 0.8, "y")
    m.cyl(z, x, (high + 1.5) if side > 0 else low - 0.6, (high + 2.1) if side > 0 else low, 2.0, "y", 12)
    return m


def battery(x, y, z, w: float, d: float, cells: int = 2) -> Mesh:
    """Cells lie along y. w is along x, d along y."""
    m = Mesh()
    m.box(x, y, z, w, d, 2)
    for side in (-1, 1):
        m.box(x, y + side * (d / 2 - 1.5), z + 2, w, 3, 15)
        m.box(x + side * (w / 2 - 0.75), y, z + 2, 1.5, d - 6, 7)
    m.box(x, y, z + 2, 1.2, d - 6, 6)
    radius = min((w - 4.2) / (2 * cells), 9.2) if cells == 2 else 7.2
    for i in range(cells):
        cx = x + (i - (cells - 1) / 2) * (2 * radius + 0.6)
        flip = 1 if i % 2 == 0 else -1
        half = d / 2 - 6.5
        m.cyl(z + 2 + radius, cx, y - half, y + half, radius, "y", 28)
        for ring in (-half + 4, half - 6):
            m.tube(z + 2 + radius, cx, y + ring, y + ring + 0.5, radius + 0.25, radius, "y", 28)
        m.cyl(z + 2 + radius, cx, min(flip * half, flip * (half + 1.6)) + y, max(flip * half, flip * (half + 1.6)) + y, 3.2, "y", 16)
        for k in range(3):  # Spring
            at = y - flip * (half + 0.6 + k * 1.1)
            m.tube(z + 2 + radius, cx, at, at + 0.4, 4.5 - k * 0.8, 3.7 - k * 0.8, "y", 16)
    for v in (-4, 4):
        m.cyl(y + v, z + 12, x + w / 2, x + w / 2 + 7, 0.9, "x", 8)  # Wires
    return m


def ir_sensor(x, y, z) -> Mesh:
    """Board at the top of its 8 mm box, parts facing the floor."""
    m = Mesh()
    m.box(x, y, z + 6.4, 32, 14, 1.6)
    for v in (-3.2, 3.2):
        m.cyl(x + 13, y + v, z + 0.8, z + 6.4, 2.6, n=18)
        m.ball(x + 13, y + v, z + 0.8, 1.6, 12, 6)
    m.box(x - 1, y, z + 1.6, 7, 7, 4.8)
    m.cyl(x - 1, y, z + 1.0, z + 1.6, 2.4, n=16)
    m.box(x - 1, y, z + 0.6, 3.6, 0.8, 0.4)
    m.box(x + 6, y, z + 4.8, 4, 5, 1.6)
    header(m, x - 13, y, z + 8, 4, "y", 2.4)
    screw(m, x, y, z + 8)
    return m


def caster(x, y, z, height: float) -> Mesh:
    m = Mesh()
    ball = 9.0
    m.box(x, y, z + height - 2.5, 30, 16, 2.5)
    m.cyl(x, y, z + 2 * ball - 2, z + height - 2.5, 5, n=20)
    m.tube(x, y, z + ball + 1, z + 2 * ball - 1, 10, 7.5, n=32)
    m.ball(x, y, z + ball, ball, 24, 12)
    for side in (-1, 1):
        screw(m, x, y + side * 10, z + height - 4.1)  # From below; the board is above
    return m


def generic(lib: str, x, y, z, w: float, d: float, h: float) -> Mesh:
    m = Mesh()
    if lib == "servo_sg90":
        m.box(x, y, z, 23, 12, 23)
        m.box(x, y, z + 16, 32, 12, 2.5)
        m.cyl(x + 6, y, z + 23, z + 27, 5.8)
        m.cyl(x + 6, y, z + 27, z + 29, 2.3, n=12)
        m.box(x + 13, y, z + 29, 18, 4, 1.5)
        return m
    m.box(x, y, z, w, d, 1.6)
    if lib == "hcsr04":
        for v in (-11.5, 11.5):
            m.tube(x + v, y, z + 1.6, z + h, 8, 6, n=28)
            m.cyl(x + v, y, z + 1.6, z + h - 3, 5.5)
        header(m, x, y - d / 2 + 2, z + 1.6, 4)
    elif lib == "oled":
        m.box(x, y - 2, z + 1.6, w - 3, d - 9, max(h - 2.6, 1))
        header(m, x, y + d / 2 - 2, z + 1.6, 4, height=2.5)
    else:
        m.box(x, y, z + 1.6, w * 0.6, d * 0.6, max(h - 1.6, 1))
        header(m, x, y - d / 2 + 2, z + 1.6, 3, height=min(h, 6))
    return m


def esp32(x, y, z) -> Mesh:
    m = Mesh()
    m.box(x, y, z, 55, 28, 1.6)
    m.box(x + 13, y, z + 1.6, 25, 18, 3.2)
    m.box(x - 25, y, z + 1.6, 6, 8, 3)
    for side in (-1, 1):
        header(m, x, y + side * 12, z + 1.6, 19, height=2.5)
    return m


MODELLED = {"uno", "esp32", "l298n", "tt_motor", "battery_2x18650", "battery_4xaa", "ir_sensor", "hcsr04", "servo_sg90", "oled", "caster"}


def part(item: dict, floor: float, wheels: list) -> Mesh:
    """The mesh for one placed item of the body layout."""
    lib, x, y, z, w, d, h = (item[k] for k in ("lib", "x", "y", "z", "w", "d", "h"))
    if lib == "uno":
        return uno(x, y, z)
    if lib == "esp32":
        return esp32(x, y, z)
    if lib == "l298n":
        return l298n(x, y, z)
    if lib == "tt_motor":
        side = 1 if y >= 0 else -1
        reach = max((abs(v) for _, v in wheels), default=abs(y) + 20)
        return tt_motor(x, y, z, side, reach)
    if lib.startswith("battery"):
        return battery(x, y, z, w, d, 4 if lib == "battery_4xaa" else 2)
    if lib == "ir_sensor":
        return ir_sensor(x, y, z)
    if lib == "caster":
        return caster(x, y, -floor, floor)
    return generic(lib, x, y, z, w, d, h)


def pin(item: dict, name: str) -> tuple[float, float, float]:
    """Where a wire joins this part, on the same shapes as drawn above (typical modules)."""
    lib, x, y, z, w, d, h = (item[k] for k in ("lib", "x", "y", "z", "w", "d", "h"))
    name = name.upper()
    number = int("".join(c for c in name if c.isdigit()) or 0)
    if lib == "uno":
        at = lambda u, v: (x - 34.3 + u, y - 26.7 + v, z + 10.6)
        power = {"3V3": 36.2, "5V": 38.8, "GND": 41.3, "VIN": 46.4}
        if name in power:
            return at(power[name], 2.5)
        if name.startswith("A"):
            return at(51.2 + 2.54 * number, 2.5)
        return at(64.4 - 2.54 * number if number < 8 else 43.9 - 2.54 * (number - 8), 50.8)
    if lib == "l298n":
        top = z + 12
        inputs = ["ENA", "IN1", "IN2", "IN3", "IN4", "ENB"]
        if name in inputs:
            return (x + 16.5, y + 4.65 + 2.54 * inputs.index(name), z + 8.2)
        if name.startswith("OUT"):
            return (x - (8.5 if number % 2 else 3.5), y + (17.5 if number < 3 else -17.5), top)
        return (x + 17, y + {"VS": -11, "GND": -6}.get(name, -1), top)
    if lib == "tt_motor":
        return (x + 31.5, y + (-5.5 if number == 1 else 5.5), z + 9.5)
    if lib.startswith("battery"):
        return (x + w / 2 + 7, y + (4 if name == "+" else -4), z + 12)
    if lib == "ir_sensor":
        order = ["VCC", "GND", "DO", "AO"]
        return (x - 13, y - 3.81 + 2.54 * (order.index(name) if name in order else 3), z + 11)
    if lib == "hcsr04":
        order = ["VCC", "TRIG", "ECHO", "GND"]
        return (x - 3.81 + 2.54 * (order.index(name) if name in order else 0), y - d / 2 + 2, z + 10.6)
    if lib == "oled":
        order = ["GND", "VCC", "SCL", "SDA"]
        return (x - 3.81 + 2.54 * (order.index(name) if name in order else 0), y + d / 2 - 2, z + 4.6)
    if lib == "esp32":
        ground = name in {"GND", "VIN", "3V3", "5V"}
        return (x - 20 + (number % 16) * 2.5, y + (-12 if ground else 12), z + 4.1)
    if lib == "servo_sg90":
        return (x - 16, y + {"VCC": 0, "5V": 0, "GND": -2}.get(name, 2), z + 4)
    return (x + {"VCC": -2.54, "GND": 2.54}.get(name, 0), y - d / 2 + 2, z + min(h, 6) + 1.6)
