"""What the 3D test bench needs to know: which board pin reaches each part, and the robot's size.

The bench runs the compiled code and moves these virtual parts. A part it cannot imitate is
listed as skipped, so a pass never silently leaves something out.
"""

import re

from mars.workspace import body, engineer, library

BOARD_PIN = re.compile(r"D(?:[0-9]|1[0-3])|A[0-5]")
CHANNELS = (("ena", "in1", "in2", "out1", "out2"), ("enb", "in3", "in4", "out3", "out4"),
            ("pwma", "ain1", "ain2", "ao1", "ao2"), ("pwmb", "bin1", "bin2", "bo1", "bo2"))


def _nets(design: dict):
    parts = {p["id"]: p for p in design["parts"]}
    parent: dict[str, str] = {}

    def root(node: str) -> str:
        while parent.setdefault(node, node) != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for wire in design["wires"]:
        ends = []
        for end in wire:
            owner, _, pin = end.partition(".")
            if owner == "board":
                pin = engineer._board_pin(pin, design["board"])
            elif owner in parts:
                pin = library.pin(parts[owner], pin.lower())
            ends.append(f"{owner}.{pin}")
        parent[root(ends[0])] = root(ends[1])
    for ident, part in parts.items():
        if part["type"] == "resistor":  # A signal goes through it.
            parent[root(f"{ident}.1")] = root(f"{ident}.2")
    nets: dict[str, set[str]] = {}
    for node in list(parent):
        nets.setdefault(root(node), set()).add(node)
    return lambda node: nets.get(root(node), {node}) if node in parent else set()


def describe(design: dict, values: dict) -> dict:
    net = _nets(design)
    parts = {p["id"]: p for p in design["parts"]}

    def on_board(node: str) -> list[str]:
        return sorted(n[6:] for n in net(node) if n.startswith("board."))

    def signal(node: str) -> str:
        return next((p for p in on_board(node) if BOARD_PIN.fullmatch(p)), "")

    def motor(ident: str) -> dict | None:
        for one in net(f"{ident}.1"):
            driver, _, out = one.partition(".")
            if parts.get(driver, {}).get("type") != "motor_driver":
                continue
            for en, a, b, out_a, out_b in CHANNELS:
                if out in (out_a, out_b):
                    enable = signal(f"{driver}.{en}")
                    made = {"en": enable, "a": signal(f"{driver}.{a}"), "b": signal(f"{driver}.{b}"), "sign": 1 if out == out_a else -1}
                    return made if made["a"] or made["b"] else None
        return None

    found, skipped = [], []
    counts = {"motor": 0, "ir": 0}
    for ident, part in parts.items():
        kind, lib, item = part["type"], part.get("part", ""), None
        if kind in {"resistor", "battery", "motor_driver"}:
            continue
        if kind in {"led", "buzzer"}:
            if pin := signal(f"{ident}.+"):
                item = {"kind": kind, "pin": pin, "on": 1}
            elif (pin := signal(f"{ident}.-")) and {"5V", "3V3"} & set(on_board(f"{ident}.+")):
                item = {"kind": kind, "pin": pin, "on": 0}
        elif kind == "button":
            for near, far in (("1", "2"), ("2", "1")):
                if pin := signal(f"{ident}.{near}"):
                    press = 1 if {"5V", "3V3"} & set(on_board(f"{ident}.{far}")) else 0
                    item = {"kind": "button", "pin": pin, "press": press}
                    break
        elif kind == "servo" and (pin := signal(f"{ident}.signal")):
            item = {"kind": "servo", "pin": pin}
        elif kind == "motor" and (drive := motor(ident)):
            item = {"kind": "motor", **drive, "index": counts["motor"]}
            counts["motor"] += 1
        elif lib == "ir_sensor" and (pin := signal(f"{ident}.do") or signal(f"{ident}.ao")):
            item = {"kind": "ir", "pin": pin, "index": counts["ir"]}
            counts["ir"] += 1
        elif lib == "hcsr04" and signal(f"{ident}.trig") and signal(f"{ident}.echo"):
            item = {"kind": "sonar", "trig": signal(f"{ident}.trig"), "echo": signal(f"{ident}.echo")}
        elif lib == "potentiometer" and (pin := signal(f"{ident}.sig")):
            item = {"kind": "pot", "pin": pin}
        elif lib == "pir" and (pin := signal(f"{ident}.out")):
            item = {"kind": "pir", "pin": pin}
        elif lib == "relay_module" and (pin := signal(f"{ident}.in")):
            item = {"kind": "relay", "pin": pin}
        if item:
            found.append({"id": ident, "name": part["name"], **item})
        else:
            skipped.append(part["name"])

    motors = [p for p in found if p["kind"] == "motor"]
    eyes = [p for p in found if p["kind"] == "ir"]
    robot = None
    kind = "table"
    if body.is_robot(design) and len(motors) == 2:
        plan = body.layout(design, body.settings(values))
        front = max((x for x, _ in plan["outline"]), default=90.0)
        axle = plan["wheels"][0][0]
        sensors = [i for i in plan["items"] if i["lib"] == "ir_sensor"]
        robot = {"outline": plan["outline"], "axle": axle, "track": abs(plan["wheels"][0][1] - plan["wheels"][1][1]),
                 "wheel": body.WHEEL, "floor": body.FLOOR, "front": front,
                 "eyes": [[i["x"], i["y"]] for i in sensors], "items": [{k: i[k] for k in ("x", "y", "z", "w", "d", "h", "lib", "under")} for i in plan["items"]]}
        kind = "track" if len(eyes) == 2 and len(sensors) == 2 else "room" if any(p["kind"] == "sonar" for p in found) else "table"
    return {"title": design["title"], "kind": kind, "parts": found, "skipped": skipped, "robot": robot}
