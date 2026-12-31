"""Where the current goes: fixed sums on typical figures. Not a circuit simulation."""

from mars.workspace import body, engineer, library

# milliamps taken from the 5 V rail while working
FIVE_VOLT = {"ir_sensor": 20, "hcsr04": 15, "dht22": 3, "pir": 1, "oled": 20, "potentiometer": 1, "relay_module": 75, "servo_sg90": 250}
BOARD_MA, USB_MA, PIN_MA = 50, 500, 20
RUN_MA, STALL_A = {"tt_motor": 200, "n20_motor": 150}, {"tt_motor": 0.8, "n20_motor": 0.7}


def _milliamps(value: str) -> float | None:
    ohms = engineer._ohms(value)
    return (5.0 - 2.0) / ohms * 1000 if ohms else None


def check(design: dict) -> list[tuple[str, str]]:
    """Lines of (level, words); level is "ok" or "warn"."""
    lines: list[tuple[str, str]] = []
    parts = design["parts"]
    add = lambda level, words: lines.append((level, words))
    if design["board"] != "uno":
        return [("warn", "The power check only knows the Arduino Uno.")]
    pins_to_board = {e for wire in design["wires"] for e in wire if e.startswith("board.")}
    batteries = [v for p in parts if p["type"] == "battery" and (v := engineer._volts(p["value"]))]
    on_vin = any(e.upper().endswith("VIN") for e in pins_to_board) and bool(batteries)

    five = sum(FIVE_VOLT.get(p["part"], 0) for p in parts)
    leds = [p for p in parts if p["type"] == "led"]
    resistors = [p for p in parts if p["type"] == "resistor"]
    each = [ma for r in resistors if (ma := _milliamps(r["value"]))]
    led_ma = max(each, default=14.0)
    if leds:
        five += led_ma * len(leds)
        add("ok" if led_ma <= PIN_MA else "warn", f"Each LED takes about {led_ma:.0f} mA from its pin (safe up to {PIN_MA} mA).")
    five += 30 * sum(p["type"] == "buzzer" for p in parts)
    total = five + BOARD_MA
    servos = sum(p["type"] == "servo" for p in parts)
    if on_vin:
        volts = max(batteries)
        heat = (volts - 5) * total / 1000
        add("ok" if heat <= 1.0 else "warn", f"Board and 5 V parts take about {total:.0f} mA. The Uno's regulator turns {heat:.1f} W into heat"
            + (" (fine)." if heat <= 1.0 else ". It will run hot. Power the 5 V parts from a separate 5 V converter."))
        if volts < 7:
            add("warn", f"{volts:g} V on VIN is low. The Uno wants 7 V or more, or it may reset.")
    else:
        add("ok" if total <= USB_MA else "warn", f"Board and 5 V parts take about {total:.0f} mA. USB gives about {USB_MA} mA.")
    if servos:
        add("warn", f"A stuck servo can pull about 700 mA ({servos} servo(s)). Give servos their own 5 V supply and join the grounds.")

    motors = [p for p in parts if p["type"] == "motor"]
    if motors:
        running = sum(RUN_MA.get(p["part"], 200) for p in motors)
        stall = sum(STALL_A.get(p["part"], 0.8) for p in motors)
        add("ok", f"{len(motors)} motor(s): about {running} mA while running, up to {stall:.1f} A if all are stuck.")
        for p in parts:
            chip = library.PARTS.get(p["part"], {})
            if p["type"] == "motor_driver" and batteries:
                add("ok", f"{chip.get('name', p['name'])} allows {chip.get('amps', 0):g} A per channel. About {max(batteries) - chip.get('drop', 0):.1f} V reaches the motors.")
        cells = next((p["part"] for p in parts if p["part"] in body.CAPACITY), "")
        if cells == "battery_4xaa" and stall > 1:
            add("warn", "AA cells sag badly at this current. The Uno may reset when the motors start.")
        if cells:
            minutes = body.budget(design, {"robot": False}, 0)["minutes"]  # The same figure the body view shows.
            add("ok", f"Battery life: roughly {minutes:.0f} minutes.")
    return lines


def report(design: dict) -> str:
    return "# Power check\n\nTypical figures, not measured and not a circuit simulation.\n\n" + "".join(
        f"- {'OK' if level == 'ok' else '**CHECK**'}: {words}\n" for level, words in check(design))
