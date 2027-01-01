"""Parts MARS knows: their pins, voltages and sizes, and the checks that need those facts.

The figures are typical ones for the common hobby versions. A seller's part can differ, so the
owner checks the listing. A part that is not here still works, with a warning.
"""

import re

# volts: what the supply pin accepts. amps: a motor's stall current, or a driver's peak per channel.
# size: length, width, height in mm.
PARTS = {
    "led": {"name": "Red LED 5mm", "type": "led", "match": r"\bled\b", "pins": "+ -", "size": (5, 5, 9)},
    "resistor": {"name": "Resistor", "type": "resistor", "match": r"resistor", "pins": "1 2", "size": (9, 2.5, 2.5)},
    "button": {"name": "Push button", "type": "button", "match": r"button|switch", "pins": "1 2", "size": (6, 6, 5)},
    "buzzer": {"name": "Active buzzer", "type": "buzzer", "match": r"buzzer", "pins": "+ -", "size": (12, 12, 10)},
    "servo_sg90": {"name": "SG90 micro servo", "type": "servo", "match": r"sg90|servo", "pins": "signal vcc gnd", "volts": (4.8, 6), "amps": 0.7, "size": (23, 12, 29)},
    "tt_motor": {"name": "TT gear motor", "type": "motor", "match": r"\btt\b|bo motor|gear(?:ed)? motor|dc motor|^motor|wheel motor", "pins": "1 2", "volts": (3, 6), "amps": 0.8, "size": (70, 22, 19)},
    "n20_motor": {"name": "N20 gear motor 6V", "type": "motor", "match": r"\bn20\b", "pins": "1 2", "volts": (3, 6), "amps": 0.7, "size": (26, 12, 10)},
    "l298n": {"name": "L298N motor driver module", "type": "motor_driver", "match": r"l298", "pins": "vs gnd 5v ena in1 in2 in3 in4 enb out1 out2 out3 out4",
              "volts": (5, 35), "amps": 2.0, "drop": 2.0, "supply": "vs", "size": (43, 43, 27),
              "alias": {"12v": "vs", "vcc": "vs", "vin": "vs", "+12v": "vs", "+5v": "5v"}},
    "tb6612": {"name": "TB6612FNG motor driver module", "type": "motor_driver", "match": r"tb6612", "pins": "vm vcc gnd stby pwma ain1 ain2 pwmb bin1 bin2 ao1 ao2 bo1 bo2",
               "volts": (4.5, 13.5), "amps": 3.0, "drop": 0.5, "supply": "vm", "size": (20, 16, 8), "alias": {"a01": "ao1", "a02": "ao2", "b01": "bo1", "b02": "bo2"}},
    "ir_sensor": {"name": "IR line sensor module", "type": "sensor", "match": r"\bir\b|infrared|line sensor|tcrt", "pins": "vcc gnd do ao", "need": "vcc gnd",
                  "volts": (3.3, 5), "size": (32, 14, 8), "alias": {"out": "do", "d0": "do", "a0": "ao"}},
    "hcsr04": {"name": "HC-SR04 ultrasonic sensor", "type": "sensor", "match": r"sr04|ultrasonic", "pins": "vcc trig echo gnd", "volts": (4.5, 5.5), "size": (45, 20, 15)},
    "dht22": {"name": "DHT22 temperature sensor", "type": "sensor", "match": r"dht", "pins": "vcc sda nc gnd", "need": "vcc sda gnd", "volts": (3.3, 5.5),
              "size": (25, 15, 8), "alias": {"data": "sda", "out": "sda"}},
    "pir": {"name": "PIR motion sensor", "type": "sensor", "match": r"\bpir\b|motion", "pins": "vcc out gnd", "volts": (4.5, 20), "size": (32, 24, 25)},
    "potentiometer": {"name": "Potentiometer 10k", "type": "sensor", "match": r"potentiometer|\bpot\b", "pins": "vcc sig gnd", "size": (17, 17, 20)},
    "oled": {"name": "OLED display 0.96 inch I2C", "type": "display", "match": r"oled|ssd1306", "pins": "vcc gnd scl sda", "volts": (3.3, 5), "size": (27, 27, 4)},
    "relay_module": {"name": "Relay module 5V", "type": "relay_module", "match": r"relay", "pins": "vcc gnd in com no nc", "need": "vcc gnd in", "volts": (5, 5), "size": (50, 26, 18)},
    "battery_2x18650": {"name": "2 x 18650 battery holder", "type": "battery", "match": r"18650|li-?ion", "pins": "+ -", "value": "7.4V", "size": (77, 41, 20)},
    "battery_4xaa": {"name": "4 x AA battery holder", "type": "battery", "match": r"\baa\b", "pins": "+ -", "value": "6V", "size": (62, 57, 15)},
}
MOVES = {"motor", "servo", "relay", "relay_module"}
EXTRA = {"uno": r"arduino|\buno\b", "esp32": r"esp ?32"}  # Boards can be in the parts bin too.


def find(part: dict) -> str:
    """The library entry for a design's part, or an empty string."""
    named = str(part.get("part") or "").lower()
    if named in PARTS:
        return named
    kind, name = str(part.get("type", "")).lower(), str(part.get("name", "")).lower()
    for key, known in PARTS.items():
        same = known["type"] == kind or {known["type"], kind} <= {"sensor", "module", "motor_driver", "display", "relay_module"}
        if same and re.search(known["match"], name):
            return key
    return kind if kind in {"led", "resistor", "button", "buzzer"} else ""


def spoken(words: str) -> str:
    """The library or board key a person means, or an empty string."""
    words = words.lower()
    patterns = {**EXTRA, **{k: v["match"].replace(r"|^motor", "") for k, v in PARTS.items()}}
    for text in (words, words.rstrip("s")):
        for key, pattern in patterns.items():
            if re.search(pattern, text):
                return key
    return "tt_motor" if re.fullmatch(r"(?:dc |gear(?:ed)? )?motors?", words) else ""


def title(key: str) -> str:
    return PARTS[key]["name"] if key in PARTS else {"uno": "Arduino Uno", "esp32": "ESP32 DevKit"}.get(key, key)


def pin(part: dict, name: str) -> str:
    return PARTS.get(part.get("part", ""), {}).get("alias", {}).get(name, name)


def prompt() -> str:
    return "Use these parts when they fit. Put the key in \"part\" and wire only the pins listed:\n" + "\n".join(
        f"- {key}: {p['name']} (type {p['type']}): {p['pins']}" for key, p in PARTS.items())


def check(design: dict, wired: dict[str, set[str]], net, volts_of) -> tuple[list[str], list[str]]:
    """Rules that need part facts. net(node) gives every node joined to it."""
    errors: list[str] = []
    warnings: list[str] = []
    parts = {p["id"]: p for p in design["parts"]}
    logic = 3.3 if design["board"] == "esp32" else 5.0

    def rails(node: str) -> set[str]:
        return {n.split(".", 1)[1] for n in net(node) if n.startswith("board.")}

    def batteries(node: str) -> list[float]:
        return [v for n in net(node) if n.endswith(".+") and parts.get(n[:-2], {}).get("type") == "battery" and (v := volts_of(parts[n[:-2]]["value"]))]

    for ident, part in parts.items():
        known, have = PARTS.get(part.get("part", "")), wired.get(ident, set())
        if part["type"] == "battery" and (volts_of(part["value"]) or 0) > 24:
            errors.append(f"{ident}: more than 24 V. That needs a qualified person")
        if not known:
            if part["type"] not in {"led", "resistor", "button", "buzzer", "battery"}:
                warnings.append(f"{ident}: '{part['name']}' is not in my parts library. Check its pins and voltage")
            continue
        for name in sorted(have - set(known["pins"].split())):
            errors.append(f"{ident} ({known['name']}) has no pin '{name}'. It has: {known['pins']}")
        if need := set(known.get("need", "").split()) - have:
            errors.append(f"{ident} ({known['name']}) still needs: {', '.join(sorted(need))}")
        if "gnd" in known["pins"].split() and "gnd" in have and "GND" not in rails(f"{ident}.gnd"):
            errors.append(f"{ident}: its gnd is not joined to the board's GND")
        if "volts" in known and "vcc" in have:
            low, high = known["volts"]
            supply = [5.0 for r in rails(f"{ident}.vcc") if r == "5V"] + [3.3 for r in rails(f"{ident}.vcc") if r == "3V3"] + batteries(f"{ident}.vcc")
            for v in supply:
                if not low - 0.05 <= v <= high + 0.05:
                    errors.append(f"{ident} ({known['name']}) needs {low:g} to {high:g} V, not {v:g} V")

    for ident, part in parts.items():
        if part["type"] != "motor" or not (known := PARTS.get(part.get("part", ""))):
            continue
        ends = [{n.split(".")[0] for n in net(f"{ident}.{end}")
                 if parts.get(n.split(".")[0], {}).get("type") == "motor_driver" and re.search(r"\.(?:out\d|[ab]o\d)$", n)} for end in ("1", "2")]
        drivers = ends[0] & ends[1]
        if not drivers:
            errors.append(f"{ident}: both motor wires must go to output pins of one motor driver")
        for driver in drivers:
            chip = PARTS.get(parts[driver].get("part", ""))
            if not chip:
                continue
            if known["amps"] > chip["amps"]:
                errors.append(f"{ident} can draw {known['amps']:g} A, more than {driver} can give")
            for v in batteries(f"{driver}.{chip['supply']}"):
                reaching = v - chip["drop"]
                if reaching > known["volts"][1] + 1.5:
                    errors.append(f"{ident}: about {reaching:g} V reaches a {known['volts'][1]:g} V motor. Use a lower battery")
                elif reaching > known["volts"][1]:
                    warnings.append(f"{ident}: about {reaching:g} V reaches a {known['volts'][1]:g} V motor. Keep the speed below full in the code")
                elif reaching < known["volts"][0]:
                    errors.append(f"{ident}: the battery is too weak for this motor")

    for ident, part in parts.items():
        chip = PARTS.get(part.get("part", ""))
        if not chip or part["type"] != "motor_driver":
            continue
        supply = f"{ident}.{chip['supply']}"
        if rails(supply) & {"5V", "3V3"}:
            errors.append(f"{ident}: motor power must come from a battery, not the board")
        volts = batteries(supply)
        if not volts:
            errors.append(f"{ident}: join a battery to its {chip['supply']} pin")
        for v in volts:
            low, high = chip["volts"]
            if not low <= v <= high:
                errors.append(f"{ident} needs {low:g} to {high:g} V for motors, not {v:g} V")

    for ident, part in parts.items():
        if part["type"] == "battery" and "VIN" in rails(f"{ident}.+") and (volts_of(part["value"]) or 0) < 7:
            warnings.append(f"{ident}: VIN wants 7 V or more. The board may reset")
        if design["board"] == "esp32" and part.get("part") == "hcsr04" and rails(f"{ident}.echo") - {"GND"}:
            warnings.append(f"{ident}: echo is 5 V and the ESP32 takes {logic:g} V. Put two resistors in between")
    if any(p["type"] in MOVES for p in parts.values()) and any(p["type"] == "motor" for p in parts.values()):
        warnings.append("Keep the wheels off the ground the first time you power it")
    return errors, warnings
