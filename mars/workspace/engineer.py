"""The Engineer skill: an idea becomes parts, wiring, safety checks, code and a shop folder.

The model only writes design.json and the sketch. The rules below check them, and MARS
writes platformio.ini itself, because that file can run programs on this PC.
Nothing is uploaded to a board unless the owner presses Upload.
"""

import importlib.util
import json
import re
import sys

from mars.workspace import lab, library, robots
from mars.workspace.checks import parse_files

SKETCH = "src/main.cpp"
BOARDS = {
    "uno": {"name": "Arduino Uno", "platform": "atmelavr", "board": "uno", "logic": 5.0, "builtin": "D13", "servo": ("Servo.h", "arduino-libraries/Servo"),
            "io": {f"D{n}" for n in range(14)} | {f"A{n}" for n in range(6)}},
    "esp32": {"name": "ESP32 DevKit", "platform": "espressif32", "board": "esp32dev", "logic": 3.3, "builtin": "GPIO2", "servo": ("ESP32Servo.h", "madhephaestus/ESP32Servo"),
              "io": {f"GPIO{n}" for n in (*range(6), *range(6, 12), *range(12, 20), 21, 22, 23, 25, 26, 27, *range(32, 37), 39)}},
}
POWER = {"5V": 5.0, "3V3": 3.3, "VIN": 9.0}
TYPES = {"led", "resistor", "button", "buzzer", "servo", "motor", "motor_driver", "relay", "relay_module", "sensor", "module", "battery", "display"}
PINS = {"led": {"+", "-"}, "buzzer": {"+", "-"}, "battery": {"+", "-"}, "resistor": {"1", "2"}, "button": {"1", "2"}, "motor": {"1", "2"}}
MAINS = re.compile(r"(?i)\b(?:110|220|230|240)\s*v(?:olts?|ac)?\b|\bmains\b|\bwall (?:socket|power|outlet)\b|\bac (?:bulb|light|fan|motor|pump|appliance)\b")

PROMPT = """You are an electronics engineer for a beginner. Design the request for an Arduino Uno or an ESP32 DevKit.
Use only low voltage and ready-made modules. Reply with exactly two blocks and nothing else:
=== FILE: design.json ===
{"title": "short name", "board": "uno" or "esp32",
 "parts": [{"id": "r1", "type": "resistor", "name": "Resistor", "value": "220"}, {"id": "led1", "type": "led", "name": "Red LED 5mm", "value": ""}],
 "wires": [["board.D13", "r1.1"], ["r1.2", "led1.+"], ["led1.-", "board.GND"]],
 "tests": ["what the owner should see"],
 "checks": [{"name": "button pressed", "set": {"D2": 1}, "expect": {"D13": "on"}, "ms": 300}]}
=== END ===
=== FILE: src/main.cpp ===
#include <Arduino.h>
...
=== END ===
Rules:
- "type" is one of: led, resistor, button, buzzer, servo, motor, motor_driver, relay, relay_module, sensor, module, display, battery.
- Pin names: led and buzzer use + and -; resistor, button and motor use 1 and 2; servo uses signal, vcc, gnd.
- Board pins are written board.D13, board.A0, board.GPIO23, board.5V, board.3V3, board.GND, board.VIN.
- Every LED needs its own resistor. A motor needs a motor_driver with its own battery. Join all grounds.
- Sensor pin names: HC-SR04 vcc, trig, echo, gnd; potentiometer vcc, sig, gnd; PIR vcc, out, gnd; DHT22 vcc, sda, gnd.
- "checks" test an Arduino Uno design in a simulator: "set" gives input pins (0 or 1, or 0 to 1023 for A pins), "expect" is "on", "off" or "blink" per output pin. Write 2 to 5 that show the request is met.
- The code must use the same pins as the wires. Only the Arduino core libraries, EEPROM and Servo.
- Only if the owner asks to tune it over USB: use 115200 baud, answer the line "list" with "@p name value min max" per setting and then "@end", and accept "set name value" and "save".""" + "\n" + library.prompt()


def spaced(text: str) -> str:
    """Forgive words typed without a space, such as 'ledon'."""
    text = re.sub(r"(?i)\bled(on|with|using)\b", r"led \1", text)
    return re.sub(r"(?i)\b(an|one|the)(led)\b", r"\1 \2", text)


def wanted(said: str) -> str | None:
    """The request when this is a job for the Engineer, else None."""
    text = spaced(" ".join(said.split()).strip(" .!"))
    if found := re.match(r"(?i)^engineer\b[ :,-]*(.*)", text):
        return found[1].strip()
    if robots.line_follower(text):
        return text
    if re.match(r"(?i)^blink (?:an? |the |one )?led\b", text):
        return text
    if (re.match(r"(?i)^(?:build|make|create|design)\b", text) and re.search(r"(?i)\b(?:arduino|esp ?32|circuit|breadboard)\b", text)
            and not re.search(r"(?i)\b(?:website|web ?page|web ?app|app|game|page|dashboard)\b", text)):
        return text
    return None


def blink(request: str) -> dict[str, str] | None:
    """The first test needs no model: one LED, one resistor."""
    request = spaced(request)
    if not re.fullmatch(r"(?i)blink (?:an? |the |one )?led(?: (?:on|with|using) (?:an? |the |my )?(?:arduino(?: uno)?|uno|esp ?32))?", request.strip(" .!")):
        return None
    esp = bool(re.search(r"(?i)esp ?32", request))
    pin, number = ("GPIO23", 23) if esp else ("D13", 13)
    design = {"title": "Blink one LED", "board": "esp32" if esp else "uno",
              "parts": [{"id": "r1", "type": "resistor", "name": "Resistor", "value": "220"},
                        {"id": "led1", "type": "led", "name": "Red LED 5mm", "value": ""}],
              "wires": [[f"board.{pin}", "r1.1"], ["r1.2", "led1.+"], ["led1.-", "board.GND"]],
              "tests": ["The LED turns on for one second, then off for one second."],
              "checks": [] if esp else [{"name": "the LED blinks", "expect": {f"D{number}": "blink"}, "ms": 2600}]}
    sketch = (f"#include <Arduino.h>\n\nconst int LED_PIN = {number};\n\nvoid setup() {{\n  pinMode(LED_PIN, OUTPUT);\n}}\n\n"
              "void loop() {\n  digitalWrite(LED_PIN, HIGH);\n  delay(1000);\n  digitalWrite(LED_PIN, LOW);\n  delay(1000);\n}\n")
    return {"design.json": json.dumps(design, indent=2) + "\n", SKETCH: sketch}


def read_reply(reply: str) -> dict[str, str]:
    found = parse_files(reply)
    return {name: found[name] for name in ("design.json", SKETCH) if name in found}


REVIEW = ("You are a strict reviewer trying to break this electronics design. List at most 6 real risks: power, wiring, "
          "code, motors, sensors, what happens if a wire comes loose. One short line each, no praise, no invented facts.")


def load(files: dict[str, str]) -> dict:
    """The design, with its shape checked so the rules can trust it."""
    try:
        design = json.loads(files["design.json"])
        parts = [{"id": str(p["id"]), "type": str(p["type"]).lower(), "name": str(p.get("name") or p["type"])[:60],
                  "value": str(p.get("value") or "")[:30], "part": library.find(p)} for p in design["parts"]]
        for p in parts:
            known = library.PARTS.get(p["part"])
            if known:
                p["type"], p["value"] = known["type"], p["value"] or known.get("value", "")
        wires = [(str(a), str(b)) for a, b in design["wires"]]
        board = str(design["board"]).lower()
        assert board in BOARDS and parts and wires and len(parts) <= 60 and len(wires) <= 200
        return {"title": str(design.get("title") or "Design")[:80], "board": board, "parts": parts, "wires": wires,
                "tests": [str(t)[:200] for t in design.get("tests") or []][:10], "checks": lab.checks(design.get("checks"))}
    except (KeyError, ValueError, TypeError, AssertionError):
        raise ValueError("design.json is missing or not in the right shape") from None


def _board_pin(name: str, board: str) -> str:
    pin = name.upper().replace(" ", "")
    if pin.startswith("GND"):
        return "GND"
    if pin in {"5V", "VCC"}:
        return "5V"
    if pin in {"3V3", "3.3V"}:
        return "3V3"
    if board == "esp32" and (found := re.fullmatch(r"(?:GPIO|D|IO)?(\d+)", pin)):
        return f"GPIO{int(found[1])}"
    if board == "uno" and pin.isdigit():
        return f"D{int(pin)}"
    return pin


def _ohms(value: str) -> float | None:
    found = re.match(r"\s*([\d.]+)\s*([kKmM]?)", value)
    if not found:
        return None
    try:
        return float(found[1]) * {"": 1, "k": 1e3, "m": 1e6}[found[2].lower()]
    except ValueError:
        return None


def _volts(value: str) -> float | None:
    found = re.search(r"([\d.]+)\s*v", value, re.I)
    try:
        return float(found[1]) if found else None
    except ValueError:
        return None


def check(design: dict, sketch: str) -> tuple[list[str], list[str]]:
    """(problems that stop the build, things to look at). Fixed rules, not a model's opinion."""
    errors: list[str] = []
    warnings: list[str] = []
    board = BOARDS[design["board"]]
    parts = {p["id"]: p for p in design["parts"]}
    parent: dict[str, str] = {}

    def root(node: str) -> str:
        while parent.setdefault(node, node) != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    wired: dict[str, set[str]] = {}
    for wire in design["wires"]:
        ends = []
        for end in wire:
            owner, dot, pin = end.partition(".")
            if not dot or (owner != "board" and owner not in parts):
                errors.append(f"Wire end '{end}' does not name a part in the list")
                continue
            if owner == "board":
                pin = _board_pin(pin, design["board"])
                if pin not in board["io"] | {"GND", "5V", "3V3", "VIN"}:
                    errors.append(f"The {board['name']} has no pin {pin}")
                    continue
            else:
                kind = parts[owner]["type"]
                pin = library.pin(parts[owner], pin.lower())
                if kind in PINS and pin not in PINS[kind]:
                    errors.append(f"{owner} ({kind}) has no pin '{pin}'")
                    continue
                wired.setdefault(owner, set()).add(pin)
            ends.append(f"{owner}.{pin}")
        if len(ends) == 2:
            parent[root(ends[0])] = root(ends[1])

    nets: dict[str, set[str]] = {}
    for node in list(parent):
        nets.setdefault(root(node), set()).add(node)

    def net(node: str) -> set[str]:
        return nets.get(root(node), {node}) if node in parent else set()

    def on_board(node: str) -> set[str]:
        return {n.split(".", 1)[1] for n in net(node) if n.startswith("board.")}

    for members in nets.values():
        pins = {n.split(".", 1)[1] for n in members if n.startswith("board.")}
        if "GND" in pins and pins & set(POWER):
            errors.append("Short circuit: power is joined straight to ground")
        io = sorted(pins & board["io"])
        if io and "GND" in pins:
            errors.append(f"Pin {io[0]} is joined straight to ground")
        if io and pins & set(POWER):
            errors.append(f"Pin {io[0]} is joined straight to power")
        if len(io) > 1:
            errors.append(f"Pins {' and '.join(io)} are joined together")

    for ident, part in parts.items():
        kind, have = part["type"], wired.get(ident, set())
        if MAINS.search(f"{part['name']} {part['value']}"):
            errors.append(f"{ident} uses mains power. A qualified person must design that")
        if kind not in TYPES:
            warnings.append(f"{ident}: I have no safety rule for '{kind}'. Check it by hand")
        if not have:
            errors.append(f"{ident} ({part['name']}) is not wired")
            continue
        if kind in PINS and have != PINS[kind]:
            errors.append(f"{ident} needs both pins wired: {' and '.join(sorted(PINS[kind]))}")
            continue
        if kind == "led":
            plus, minus = on_board(f"{ident}.+"), on_board(f"{ident}.-")
            if plus and minus:
                errors.append(f"{ident} has no resistor. It would burn the LED or harm the pin")
            near = [parts[n.split('.')[0]] for n in net(f"{ident}.+") | net(f"{ident}.-") if parts.get(n.split('.')[0], {}).get("type") == "resistor"]
            if near:
                ohms = max((_ohms(r["value"]) or 0) for r in near)
                if not ohms:
                    warnings.append(f"{ident}: the resistor value is unknown. Use 220 ohms")
                elif ohms < 100:
                    errors.append(f"{ident}: {ohms:g} ohms is too small. Use 220 ohms")
                elif ohms < 150:
                    warnings.append(f"{ident}: {ohms:g} ohms is low. 220 ohms is safer")
        if kind in {"motor", "relay"}:
            for pin in have:
                direct = on_board(f"{ident}.{pin}") - {"GND"}
                if direct:
                    errors.append(f"{ident} is connected to {sorted(direct)[0]}. A {kind} needs a driver with its own power")
        if kind == "servo" and on_board(f"{ident}.vcc") & set(POWER):
            warnings.append(f"{ident}: a servo can reset the board. A separate 5 V supply is safer")
        if kind == "battery":
            if f"{ident}.-" in net(f"{ident}.+"):
                errors.append(f"{ident}: the battery is shorted")
            volts = _volts(part["value"])
            for pin, limit in (("5V", 5.5), ("3V3", 3.6), ("VIN", 12)):
                if pin in on_board(f"{ident}.+") and (volts is None or volts > limit):
                    errors.append(f"{ident}: its voltage is too high or unknown for the {pin} pin")
            if "GND" not in on_board(f"{ident}.-"):
                warnings.append(f"{ident}: join the battery's minus to board GND")
        if design["board"] == "esp32" and "vcc" in have and "5V" in on_board(f"{ident}.vcc"):
            for pin in have - {"vcc", "gnd"}:
                if on_board(f"{ident}.{pin}") & board["io"] and kind in {"sensor", "module"}:
                    warnings.append(f"{ident}.{pin}: a 5 V signal can damage an ESP32 pin. Check the module or lower the voltage")

    used = {pin for members in nets.values() for n in members if n.startswith("board.") for pin in [n.split(".", 1)[1]] if pin in board["io"]}
    outputs = _outputs(sketch, design["board"])
    if design["board"] == "esp32":
        for pin in sorted(used):
            number = int(pin[4:])
            if 6 <= number <= 11:
                errors.append(f"{pin} is used by the ESP32's own memory. Pick another pin")
            elif number in (0, 2, 12, 15):
                warnings.append(f"{pin} affects how the ESP32 starts. Another pin is safer")
        for pin in sorted(outputs):
            if pin in {"GPIO34", "GPIO35", "GPIO36", "GPIO39"}:
                errors.append(f"{pin} can only read, but the code uses it as an output")
    elif used & {"D0", "D1"}:
        warnings.append("D0 and D1 are used for uploading. Pick other pins")
    for pin in sorted(outputs - used - {board["builtin"]}):
        errors.append(f"The code drives {pin}, but nothing is wired there")
    more, notes = library.check(design, wired, net, _volts)
    return list(dict.fromkeys(errors + more)), list(dict.fromkeys(warnings + notes))


def _outputs(sketch: str, board: str) -> set[str]:
    """Pins the code sets as outputs, when they can be read from the text."""
    code = re.sub(r"//.*?$|/\*.*?\*/", "", sketch, flags=re.M | re.S)
    names = dict(re.findall(r"(?:#define\s+|(?:const\s+)?(?:int|byte|uint8_t|gpio_num_t)\s+)([A-Za-z_]\w*)\s*=?\s*(A?\d+)\b", code))
    out = set()
    for word in re.findall(r"pinMode\s*\(\s*([A-Za-z_]\w*|\d+)\s*,\s*OUTPUT", code):
        if word == "LED_BUILTIN":
            out.add(BOARDS[board]["builtin"])
            continue
        value = names.get(word, word)
        if value.isdigit() or re.fullmatch(r"A\d", value):
            out.add(_board_pin(value, board))
    return out


def ini(design: dict, sketch: str) -> str:
    """Written by MARS only, never by a model."""
    board = BOARDS[design["board"]]
    header, library = board["servo"]
    lines = [f"[env:{board['board']}]", f"platform = {board['platform']}", f"board = {board['board']}", "framework = arduino",
             "monitor_speed = 9600"]
    if re.search(rf"#include\s*<{re.escape(header)}>", sketch):
        lines.append(f"lib_deps = {library}")
    return "\n".join(lines) + "\n"


def unsafe_files(files: dict[str, str]) -> list[str]:
    """Files that could make the compiler run a program on this PC."""
    return [n for n in files if n.startswith(("lib/", "boards/", "scripts/")) or n.rsplit("/", 1)[-1] in {"library.json", "extra_script.py"}
            or n.endswith((".ini", ".py")) and n != "platformio.ini"]


def shop(design: dict, errors: list[str], warnings: list[str]) -> dict[str, str]:
    """What a shop needs to buy the parts and build it."""
    board = BOARDS[design["board"]]
    counts: dict[tuple[str, str], int] = {}
    for part in design["parts"]:
        key = (part["name"], part["value"] + (" ohm" if part["type"] == "resistor" and part["value"] and "ohm" not in part["value"].lower() else ""))
        counts[key] = counts.get(key, 0) + 1
    clean = lambda text: '"' + re.sub(r'^[=+\-@\t]+', "", text).replace('"', "'") + '"'  # Never a spreadsheet formula.
    listed = [(board["name"], "", 1), *((n, v, c) for (n, v), c in counts.items()), ("USB cable for the board", "", 1),
              ("Breadboard", "", 1), ("Jumper wires", "", len(design["wires"]))]
    rows = "".join(f"{count},{clean(name)},{clean(value) if value else ''},\n" for name, value, count in listed)
    label = {p["id"]: f"{p['name']} ({p['id']})" for p in design["parts"]} | {"board": board["name"]}
    cell = lambda end: f"{label.get(end.split('.')[0], end.split('.')[0])} pin {end.split('.', 1)[-1]}".replace("|", "/")
    wiring = "".join(f"| {i} | {cell(a)} | {cell(b)} |\n" for i, (a, b) in enumerate(design["wires"], 1))
    status = ("**DO NOT BUILD YET. Fix these first:**\n" + "".join(f"- {e}\n" for e in errors)) if errors else \
        "The rule checks found no errors. Rules can't catch everything, so still check by hand.\n"
    return {
        "shop/parts_list.csv": "Quantity,Part,Value,Price (ask the shop)\n" + rows,
        "shop/wiring.md": f"# Wiring: {design['title']}\n\nWire with the USB cable unplugged.\n\n| No. | From | To |\n|---|---|---|\n{wiring}",
        "shop/safety.md": f"# Safety: {design['title']}\n\n{status}\n" + ("## Look at these\n" + "".join(f"- {w}\n" for w in warnings) if warnings else "")
        + "\n## Before power\n- [ ] Every wire matches the table\n- [ ] 5V/3V3 does not touch GND (check with a multimeter)\n- [ ] Parts face the right way\n- [ ] Battery voltage is correct\n",
        "shop/test_steps.md": "# How to test\n\n1. Ask for the parts in parts_list.csv.\n2. Wire as in wiring.md.\n3. Upload src/main.cpp.\n4. Check:\n"
        + "".join(f"   - {t}\n" for t in design["tests"] or ["It does what was asked."]),
    }


def installed() -> bool:
    return importlib.util.find_spec("platformio") is not None


def install_command() -> str:
    return f'& "{sys.executable}" -m pip install platformio'


def command(folder, upload: bool = False) -> list[str]:
    return ["{python}", "-m", "platformio", "run", "-d", str(folder)] + (["-t", "upload"] if upload else [])


# -- Wokwi: the same design as a file their online simulator reads ----------------------
WOKWI_BOARDS = {"uno": ("wokwi-arduino-uno", "https://wokwi.com/projects/new/arduino-uno"),
                "esp32": ("board-esp32-devkit-c-v4", "https://wokwi.com/projects/new/esp32")}
# Design pin name to Wokwi pin name, for each part Wokwi has.
_POWER_PINS = {"vcc": "VCC", "gnd": "GND"}
WOKWI_PARTS = {
    "wokwi-led": {"+": "A", "-": "C"},
    "wokwi-resistor": {"1": "1", "2": "2"},
    "wokwi-pushbutton": {"1": "1.l", "2": "2.l"},
    "wokwi-buzzer": {"-": "1", "+": "2"},
    "wokwi-servo": {"signal": "PWM", "pwm": "PWM", "vcc": "V+", "gnd": "GND"},
    "wokwi-hc-sr04": {**_POWER_PINS, "trig": "TRIG", "echo": "ECHO"},
    "wokwi-pir-motion-sensor": {**_POWER_PINS, "out": "OUT", "signal": "OUT"},
    "wokwi-potentiometer": {**_POWER_PINS, "sig": "SIG", "out": "SIG", "signal": "SIG"},
    "wokwi-dht22": {**_POWER_PINS, "sda": "SDA", "data": "SDA", "out": "SDA", "signal": "SDA"},
}


def _wokwi_type(part: dict) -> str:
    kind, name = part["type"], part["name"].lower()
    plain = {"led": "wokwi-led", "resistor": "wokwi-resistor", "button": "wokwi-pushbutton", "buzzer": "wokwi-buzzer", "servo": "wokwi-servo"}
    if kind in plain:
        return plain[kind]
    if kind in {"sensor", "module"}:
        for words, found in ((r"sr04|ultrasonic", "wokwi-hc-sr04"), (r"\bpir\b|motion", "wokwi-pir-motion-sensor"),
                             (r"potentiometer|\bpot\b|knob", "wokwi-potentiometer"), (r"dht ?22", "wokwi-dht22")):
            if re.search(words, name):
                return found
    return ""


def wokwi(design: dict, sketch: str) -> tuple[dict[str, str], list[str]]:
    """(files for the wokwi folder, parts that could not be put in). Nothing is guessed."""
    board_type = WOKWI_BOARDS[design["board"]][0]
    esp = design["board"] == "esp32"
    brain = "esp" if esp else "uno"
    kinds = {p["id"]: _wokwi_type(p) for p in design["parts"]}
    skipped = {p["id"]: p["name"] for p in design["parts"] if not kinds[p["id"]]}
    used = {end.partition(".")[::2] for wire in design["wires"] for end in wire}
    for owner, pin in used:
        if kinds.get(owner) and pin.lower() not in WOKWI_PARTS[kinds[owner]]:
            skipped[owner] = f"{next(p['name'] for p in design['parts'] if p['id'] == owner)} (unknown pin '{pin}')"
    parts = [{"type": board_type, "id": brain, "top": 0, "left": 0, "attrs": {}}]
    shown = [p for p in design["parts"] if p["id"] not in skipped]
    for number, part in enumerate(shown):
        attrs = {}
        if part["type"] == "resistor" and (ohms := _ohms(part["value"])):
            attrs["value"] = f"{ohms:g}"
        if part["type"] == "led":
            attrs["color"] = next((c for c in ("green", "blue", "yellow", "white") if c in part["name"].lower()), "red")
        parts.append({"type": kinds[part["id"]], "id": part["id"], "top": -120 + (number % 4) * 110,
                      "left": 260 + (number // 4) * 180, "attrs": attrs})

    def end(name: str) -> str | None:
        owner, _, pin = name.partition(".")
        if owner != "board":
            return None if owner in skipped or not kinds.get(owner) else f"{owner}:{WOKWI_PARTS[kinds[owner]][pin.lower()]}"
        pin = _board_pin(pin, design["board"])
        if pin == "GND":
            return f"{brain}:GND.1"
        if pin == "3V3":
            return f"{brain}:{'3V3' if esp else '3.3V'}"
        if pin.startswith("GPIO") or (not esp and re.fullmatch(r"D\d+", pin)):
            return f"{brain}:{pin.lstrip('GPIOD')}"
        return f"{brain}:{pin}"

    connections = []
    for a, b in design["wires"]:
        first, second = end(a), end(b)
        if first and second:
            colour = "black" if "GND" in (first + second).upper() else "red" if re.search(r":(5V|3V3|3\.3V|VIN)\b", f"{first} {second}") else "green"
            connections.append([first, second, colour, []])
    if esp:
        connections += [["esp:TX", "$serialMonitor:RX", "", []], ["esp:RX", "$serialMonitor:TX", "", []]]
    diagram = {"version": 1, "author": "MARS", "editor": "wokwi", "parts": parts, "connections": connections}
    header, library = BOARDS[design["board"]]["servo"]
    out = {"wokwi/diagram.json": json.dumps(diagram, indent=1) + "\n"}
    if re.search(rf"#include\s*<{re.escape(header)}>", sketch):
        out["wokwi/libraries.txt"] = library.split("/")[-1] + "\n"
    left = sorted(skipped.values())
    out["wokwi/README.md"] = (
        "# Simulate in Wokwi\n\n1. Open " + WOKWI_BOARDS[design["board"]][1] + "\n2. Replace sketch.ino with src/main.cpp.\n"
        "3. Replace diagram.json with wokwi/diagram.json.\n"
        + ("4. Add libraries.txt with the line in wokwi/libraries.txt.\n" if "wokwi/libraries.txt" in out else "")
        + "Then press the green play button.\n\nFree Wokwi projects are public: put no passwords in the code.\n"
        "Wokwi checks that the code behaves. It does not prove the circuit is safe.\n"
        + ("\n## Not in the simulation\n" + "".join(f"- {name}\n" for name in left) if left else ""))
    return out, left
