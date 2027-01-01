import pytest
import json
from types import SimpleNamespace
from time import sleep

from mars.workspace import engineer


def rules(parts, wires, board="uno", code=""):
    design = engineer.load({"design.json": json.dumps({"board": board, "parts": parts, "wires": wires})})
    return engineer.check(design, code)


LED = {"id": "led1", "type": "led"}
R = {"id": "r1", "type": "resistor", "value": "220"}


def test_blink_designs_pass_for_both_boards():
    for request in ("blink an LED", "blink led on ESP32"):
        files = engineer.blink(request)
        assert engineer.check(engineer.load(files), files[engineer.SKETCH]) == ([], [])


def test_dangerous_wiring_is_refused():
    assert "no resistor" in rules([LED], [["board.D13", "led1.+"], ["led1.-", "board.GND"]])[0][0]
    assert "Short circuit" in " ".join(rules([R], [["board.5V", "board.GND"], ["r1.1", "r1.2"]])[0])
    assert "driver" in " ".join(rules([{"id": "m", "type": "motor"}], [["board.D5", "m.1"], ["m.2", "board.GND"]])[0])
    small = rules([LED, {**R, "value": "10"}], [["board.D13", "r1.1"], ["r1.2", "led1.+"], ["led1.-", "board.GND"]])[0]
    assert "too small" in small[0]
    wrong = rules([LED, R], [["board.GPIO34", "r1.1"], ["r1.2", "led1.+"], ["led1.-", "board.GND"]], "esp32",
                  "void setup(){pinMode(34, OUTPUT);}")[0]
    assert "only read" in wrong[0]


def test_code_must_match_wiring():
    errors = rules([LED, R], [["board.D13", "r1.1"], ["r1.2", "led1.+"], ["led1.-", "board.GND"]],
                   code="#define P 7\nvoid setup(){pinMode(P, OUTPUT);}")[0]
    assert "D7" in errors[0]


def test_only_mars_writes_build_settings():
    assert engineer.unsafe_files({"lib/x/library.json": "", "platformio.ini": ""}) == ["lib/x/library.json"]
    assert engineer.unsafe_files({"extra.ini": ""})
    assert not engineer.unsafe_files({engineer.SKETCH: "", "design.json": "", "platformio.ini": ""})


def test_which_requests_are_for_the_engineer():
    assert engineer.wanted("engineer a rover") == "a rover"
    assert engineer.wanted("build an arduino plant waterer")
    assert engineer.wanted("build a website about arduino") is None
    assert engineer.wanted("what is a circuit") is None


def test_shop_folder_has_no_formulas():
    files = engineer.blink("blink an led")
    design = engineer.load(files)
    design["parts"][0]["name"] = "=cmd()"
    assert '"cmd()"' in engineer.shop(design, [], [])["shop/parts_list.csv"]


def test_voice_request_writes_the_project(tmp_path, monkeypatch):
    from mars.workspace import Workspace

    monkeypatch.setattr(engineer, "installed", lambda: False)

    class Models:
        def ask(self, *a, **k):
            raise AssertionError("blink needs no model")

    app = SimpleNamespace(settings=SimpleNamespace(data_dir=tmp_path))
    space = Workspace(app, tmp_path / "ws", Models())
    monkeypatch.setattr(space, "say_aloud", lambda text: None)
    assert space.chat("", "engineer blink an LED", None, None).startswith("On it")
    for _ in range(100):
        if not space.busy:
            break
        sleep(.05)
    files = space.store.files(space.current)
    assert {"design.json", "src/main.cpp", "platformio.ini", "shop/parts_list.csv", "shop/wiring.md"} <= set(files)


def test_bad_design_from_model_is_marked_unsafe(tmp_path, monkeypatch):
    from mars.workspace import Workspace

    monkeypatch.setattr(engineer, "installed", lambda: False)
    design = {"board": "uno", "parts": [LED], "wires": [["board.D13", "led1.+"], ["led1.-", "board.GND"]]}

    class Models:
        calls = 0

        def ask(self, *a, **k):
            Models.calls += 1
            return f"=== FILE: design.json ===\n{json.dumps(design)}\n=== END ===\n=== FILE: src/main.cpp ===\nvoid setup(){{}}\n=== END ===\n", "m"

    app = SimpleNamespace(settings=SimpleNamespace(data_dir=tmp_path))
    space = Workspace(app, tmp_path / "ws", Models())
    monkeypatch.setattr(space, "say_aloud", lambda text: None)
    ident = space.store.create("led")
    assert "not safe" in space.design(ident, "light a led")
    assert Models.calls == 3
    assert "DO NOT BUILD" in space.store.files(ident)["shop/safety.md"]


def test_missing_space_still_means_the_instant_blink():
    assert engineer.wanted("blink an ledon esp32")
    assert engineer.blink("blink an ledon esp32")


def test_wokwi_file_uses_their_pin_names():
    for request, brain, pin in (("blink an led", "uno", "uno:13"), ("blink led on esp32", "esp", "esp:23")):
        files = engineer.blink(request)
        made, left = engineer.wokwi(engineer.load(files), files[engineer.SKETCH])
        diagram = json.loads(made["wokwi/diagram.json"])
        ends = {end for wire in diagram["connections"] for end in wire[:2]}
        assert {pin, "led1:A", "led1:C", "r1:1", f"{brain}:GND.1"} <= ends and not left


def test_wokwi_lists_what_it_cannot_show():
    design = engineer.load({"design.json": json.dumps({"board": "uno", "parts": [{"id": "d", "type": "motor_driver", "name": "L298N"}],
                                                       "wires": [["board.D5", "d.in1"]]})})
    made, left = engineer.wokwi(design, "")
    assert left == ["L298N"] and json.loads(made["wokwi/diagram.json"])["connections"] == []
    assert "L298N" in made["wokwi/README.md"]


def _closed(stl: bytes):
    import struct
    from collections import Counter

    count = struct.unpack_from("<I", stl, 80)[0]
    assert len(stl) == 84 + 50 * count
    edges = Counter()
    for i in range(count):
        v = struct.unpack_from("<12f", stl, 84 + 50 * i)
        a, b, c = v[3:6], v[6:9], v[9:12]
        for pair in ((a, b), (b, c), (c, a)):
            edges[frozenset(pair)] += 1
    return count and all(n == 2 for n in edges.values())


def test_case_meshes_are_closed_and_holes_fit():
    from mars.workspace import case

    design = engineer.load({"design.json": json.dumps({"board": "uno", "wires": [["board.D13", "l.+"]], "parts": [
        {"id": "l", "type": "led"}, {"id": "b", "type": "button"}, {"id": "u", "type": "sensor", "name": "HC-SR04"},
        {"id": "p", "type": "sensor", "name": "PIR motion"}, {"id": "s", "type": "servo", "name": "SG90"}]})})
    made, files = case.make(design, case.settings("uno", {}))
    assert all(_closed(stl) for stl in files.values())
    assert len(made["front"]) == 2 and made["left_out"][0].startswith("SG90")
    for hole in made["lid"]:
        assert hole["x"] + hole["r"] < made["outer"][0] - 2 and hole["y"] + hole["r"] < made["outer"][1] - 2


def test_case_orders():
    from mars.workspace import case

    assert case.order("make it 10 mm taller") == {"add": ("height", 10.0)}
    assert case.order("board 55 by 28") == {"board_length": 55.0, "board_width": 28.0}
    assert case.order("make a case") == {}
    assert case.order("make it blue") is None
    assert case.settings("esp32", {"height": 500})["height"] == 90


def test_total_uses_only_typed_prices_and_whole_packs(tmp_path):
    from mars.workspace import prices

    design = engineer.load(engineer.blink("blink an led"))
    book = tmp_path / "prices.json"
    assert prices.total(design, prices.load(book))["total"] == 0
    prices.remember(book, "jumper wires", "60", "40", "Robu")
    prices.remember(book, "resistor 220 ohm", "20", "10", "")
    made = prices.total(design, prices.load(book))
    assert made["total"] == 80 and made["missing"] == len(made["rows"]) - 2
    assert ",80," in prices.files(design, prices.load(book))["shop/parts_list.csv"]
    prices.remember(book, "jumper wires", "", "", "")
    assert prices.total(design, prices.load(book))["total"] == 20


def test_bad_prices_and_unknown_shops_are_refused(tmp_path):
    import pytest
    from mars.workspace import prices

    design = engineer.load(engineer.blink("blink an led"))
    for price in ("-1", "nan", "abc"):
        with pytest.raises(ValueError):
            prices.remember(tmp_path / "p.json", "breadboard", price, "1", "")
    with pytest.raises(ValueError):
        prices.search_url(design, "breadboard", "evil.example")
    assert "site%3Arobu.in" in prices.search_url(design, "breadboard", "Robu")
    assert prices.ASKED.match("how much will it cost?") and not prices.ASKED.match("build a price tracker")


def test_the_line_follower_is_complete_and_passes_the_rules():
    from mars.workspace import robots

    assert engineer.wanted("build a line follower robot") and not engineer.wanted("build a line follower game")
    files = robots.line_follower("line follower robot with Arduino Uno")
    errors, warnings = engineer.check(engineer.load(files), files[engineer.SKETCH])
    assert errors == []
    assert any("wheels off the ground" in w for w in warnings)


def test_part_facts_catch_bad_motor_wiring():
    import json
    from mars.workspace import robots

    def errors_after(change):
        design = json.loads(robots.line_follower("line follower")["design.json"])
        change(design)
        return " ".join(engineer.check(engineer.load({"design.json": json.dumps(design)}), "")[0])

    assert "motor power must come from a battery" in errors_after(lambda d: d["wires"].__setitem__(0, ["board.5V", "drv.vs"]))
    assert "has no pin 'vcc9'" in errors_after(lambda d: d["wires"].append(["eye_l.vcc9", "board.5V"]))
    assert "still needs: gnd" in errors_after(lambda d: d["wires"].remove(["eye_l.gnd", "board.GND"]))
    assert "output pins of one" in errors_after(lambda d: d["wires"].__setitem__(d["wires"].index(["drv.out1", "left.1"]), ["drv.5v", "left.1"]))
    assert "Use a lower battery" in errors_after(lambda d: d["parts"][-1].update(value="12V"))


def test_workshop_remembers_parts_lessons_and_budget(tmp_path):
    from mars.workspace import prices, robots, workshop

    db = tmp_path / "w.db"
    assert "2 TT gear motor" in workshop.said(db, "I have two TT motors")
    assert workshop.said(db, "I have 2 problems with my code") is None
    assert workshop.said(db, "I have an idea") is None
    design = engineer.load(robots.line_follower("line follower"))
    rows = prices.total(design, {}, workshop.parts(db))["rows"]
    assert next(r for r in rows if r["name"] == "TT gear motor")["have"] == 2
    assert workshop.said(db, "lesson: GPIO12 stopped my ESP32 from starting")
    assert workshop.lessons(db) == ["GPIO12 stopped my ESP32 from starting"]
    assert workshop.said(db, "my budget is 1500 rupees") and workshop.budget(db) == 1500
    workshop.said(db, "remove tt motor from my parts")
    assert workshop.parts(db) == {}


def test_bad_test_lists_are_dropped():
    from mars.workspace import lab

    good = {"name": "ok", "set": {"d2": 1}, "expect": {"D13": "ON"}}
    assert lab.checks([good, {"expect": {"D99": "on"}}, {"expect": {"D5": "explode"}}, {"set": {"D2": 5000}, "expect": {"D5": "on"}}, "junk", {}]) == [
        {"name": "ok", "set": {"D2": 1}, "expect": {"D13": "on"}, "serial": "", "ms": 300}]
    assert lab.speed("Serial.begin(115200);") == 115200 and lab.speed("") == 9600


def test_versions_are_saved_and_git_folders_cannot_be_written(tmp_path):
    import pytest
    from mars.workspace import lab
    from mars.workspace.store import safe_name

    (tmp_path / "a.txt").write_text("one")
    assert lab.save_version(tmp_path, "first") == "Version saved on this PC."
    assert "nothing has changed" in lab.save_version(tmp_path, "again")
    assert ".pio/" in (tmp_path / ".gitignore").read_text()
    assert lab.remote(tmp_path) == ""
    for name in (".git/config", ".GIT/config", "x/.Git/hooks/pre-commit"):
        with pytest.raises(ValueError):
            safe_name(name)


def test_old_firmware_is_not_tested(tmp_path):
    import os
    import pytest
    from mars.workspace import lab

    sketch = tmp_path / "main.cpp"
    sketch.write_text("x")
    built = tmp_path / ".pio" / "build" / "uno" / "firmware.hex"
    built.parent.mkdir(parents=True)
    built.write_text(":00000001FF")
    assert lab.firmware(tmp_path, sketch) == ":00000001FF"
    os.utime(built, (1, 1))
    with pytest.raises(ValueError):
        lab.firmware(tmp_path, sketch)


def test_body_layout_has_no_overlaps_and_wheels_are_clear():
    from mars.workspace import body, robots

    design = engineer.load(robots.line_follower("line follower"))
    assert body.is_robot(design)
    for shape in body.SHAPES:
        for layers in (1, 2):
            plan = body.layout(design, body.settings({}, {"shape": shape, "layers": layers}))
            items = plan["items"]
            for i, a in enumerate(items):
                for b in items[i + 1:]:
                    if (a["deck"], a["under"]) == (b["deck"], b["under"]):
                        assert abs(a["x"] - b["x"]) >= (a["w"] + b["w"]) / 2 - 0.1 or abs(a["y"] - b["y"]) >= (a["d"] + b["d"]) / 2 - 0.1
            for wx, wy in plan["wheels"]:
                for item in items:
                    if item["deck"] == 0 and item["id"] != "caster":
                        assert abs(item["x"] - wx) >= item["w"] / 2 + 32.4 or abs(item["y"] - wy) >= item["d"] / 2 + 13.4


def test_body_orders_and_shopping_extras():
    from mars.workspace import body, prices, robots

    assert body.order("make it round") == {"shape": "round"}
    assert body.order("make the body 20 mm longer") == {"add": ("length", 20.0)}
    assert body.order("two layers") == {"layers": 2} and body.order("sensors 30 mm apart") == {"spacing": 30.0}
    assert body.order("make a website round") is None and body.order("make it better") is None
    assert body.settings({"length": "900"}, {"add": ("width", -50)})["width"] == 0
    design = {**engineer.load(robots.line_follower("line follower")), "layers": 2}
    names = {row["name"]: row["qty"] for row in prices.buy_list(design)}
    assert names["18650 rechargeable cell"] == 2 and names["Robot wheel 65 mm"] == 2 and names["M3 standoff 30 mm"] == 4


def test_body_print_files_are_closed_solids(tmp_path):
    import struct
    import pytest
    from mars.workspace import body, robots

    pytest.importorskip("manifold3d")
    design = engineer.load(robots.line_follower("line follower"))
    screen, texts = body.make(design, body.settings({}, {"layers": 2}), tmp_path, (220, 220))
    assert screen["files"] == ["plate_bottom.stl", "plate_top.stl"] and "shop/print/print_order.md" in texts
    for name in screen["files"]:
        data = (tmp_path / name).read_bytes()
        count = struct.unpack("<I", data[80:84])[0]
        assert len(data) == 84 + 50 * count
        edges = {}
        for i in range(count):
            v = [data[96 + 50 * i + 12 * k:108 + 50 * i + 12 * k] for k in range(3)]
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[v[a], v[b]] = edges.get((v[a], v[b]), 0) + 1
        assert all(edges.get((b, a)) == n for (a, b), n in edges.items())


def test_bench_describes_the_robot_and_names_what_it_cannot_imitate():
    from mars.workspace import bench, robots

    robot = bench.describe(engineer.load(robots.line_follower("build a line follower")), {})
    assert robot["kind"] == "track" and not robot["skipped"]
    motors = [p for p in robot["parts"] if p["kind"] == "motor"]
    assert [(m["en"], m["a"], m["b"], m["sign"]) for m in motors] == [("D5", "D7", "D8", 1), ("D6", "D9", "D10", 1)]
    assert [p["pin"] for p in robot["parts"] if p["kind"] == "ir"] == ["D2", "D3"]
    design = {"title": "x", "board": "uno", "wires": [("board.D13", "r.1"), ("r.2", "l.+"), ("l.-", "board.GND"), ("board.A4", "o.sda")],
              "parts": [{"id": i, "type": t, "name": n, "part": k, "value": ""} for i, t, n, k in
                        (("r", "resistor", "Resistor", "resistor"), ("l", "led", "LED", "led"), ("o", "display", "OLED", "oled"))]}
    made = bench.describe(design, {})
    assert made["kind"] == "table" and made["skipped"] == ["OLED"]
    assert made["parts"][0]["pin"] == "D13" and made["parts"][0]["on"] == 1


def test_circuit_board_is_routed_checked_and_keeps_motor_power_off_it(tmp_path):
    from mars.workspace import pcb, power, robots

    design = engineer.load(robots.line_follower("build a line follower"))
    board = pcb.build(design)
    assert not pcb.verify(board) and board["width"] <= pcb.MAX_WIDTH
    assert any("OUT1" in wire for wire in board["direct"]) and not any(p["pin"].startswith("out") or p["pin"] == "vs" for p in board["pads"])
    made = pcb.make(design, tmp_path)
    assert (tmp_path / "gerbers.zip").is_file() and (tmp_path / "board.kicad_pcb").is_file() and made["svg"].startswith("<svg")
    assert not [words for level, words in power.check(design) if level == "warn"]


def test_board_check_catches_tracks_that_touch_or_are_missing():
    from mars.workspace import pcb

    board = pcb.build(engineer.load(engineer.blink("blink an led")))
    assert pcb.verify({**board, "tracks": []})
    net, layer, a, b, width = board["tracks"][0]
    other = next(t for t in board["tracks"] if t[0] != net)
    assert pcb.verify({**board, "tracks": [*board["tracks"], (other[0], layer, a, b, width)]})


def test_tuning_only_sends_tuning_words_and_writes_values_inside_their_limits():
    from mars.workspace import lab, robots

    class Board:
        def __init__(self): self.sent, self.closed, self.queue = [], False, [b"@p speed 170 0 255\r\n"]
        def readline(self): return self.queue.pop() if self.queue else b""
        def write(self, data): self.sent.append(data)
        def close(self): self.closed = True

    board = Board()
    link = lab.Link(lambda speed: ("COM9", board))
    assert link.open(115200) == "COM9"
    link.send("set turn -120")
    for bad in ("rm -rf", "set speed 1\nreset", "set speed 999999"):
        with pytest.raises(ValueError):
            link.send(bad)
    assert board.sent == [b"set turn -120\n"]
    link.close()
    assert board.closed
    code, changed = lab.tuned(robots.CODE, {"speed": 200, "turn": -900, "run": 0, "cross": 1, "hold": "5"})
    assert changed == 2 and '{"speed", 200, 0, 255}' in code and '{"cross", 1, 0, 2}' in code and '{"turn", 0, -200, 200}' in code
    assert lab.speed(robots.CODE) == 115200 and robots.is_line_follower(engineer.load(robots.line_follower("build a line follower")))


def test_sheet_removes_hidden_lines():
    from mars.workspace import sheet, sheet_parts

    low = sheet_parts.Mesh().box(0, 0, 0, 10, 10, 1)
    lid = sheet_parts.Mesh().box(0, 0, 5, 30, 30, 1)
    assert "low" in sheet.drawing([("low", "Low", low)], sheet.TOP)[1]
    assert "low" not in sheet.drawing([("low", "Low", low), ("lid", "Lid", lid)], sheet.TOP)[1]


def test_sheet_names_the_parts_and_sizes(tmp_path):
    pytest.importorskip("manifold3d")
    import xml.dom.minidom

    from mars.workspace import body, robots, sheet

    made = sheet.make(engineer.load(robots.line_follower("build a line follower robot")), body.settings({}), tmp_path)
    xml.dom.minidom.parseString(made["svg"])
    assert (tmp_path / "blueprint.html").is_file()
    names = {name: qty for _, name, qty in made["parts"]}
    assert names["TT gear motor"] == 2 and names["Wheel 65 mm"] == 2
    for words in ("TOP VIEW", "SIDE VIEW", "EXPLODED VIEW", "overall width", "PROJECT:"):
        assert words in made["svg"]
    assert made["size"][1] > 97  # The wheels stick out past the plate.


def test_3d_sheet_has_parts_wires_and_prices():
    pytest.importorskip("manifold3d")
    from mars.workspace import body, robots, sheet

    design = engineer.load(robots.line_follower("build a line follower robot"))
    made = sheet.model(design, body.settings({}), {"Arduino Uno": "Price: 500 rupees for 1"})
    parts = {p["name"]: p for p in made["parts"]}
    assert parts["Arduino Uno"]["about"]["price"] == "Price: 500 rupees for 1"
    assert parts["TT gear motor"]["qty"] == 2 and parts["TT gear motor"]["about"]["wires"]
    assert all(max(i for f in p["faces"] for i in f) < len(p["points"]) // 3 for p in made["parts"])


def test_wiring_sheet_lists_every_wire_in_a_safe_order():
    import xml.dom.minidom

    from mars.workspace import robots, wiring

    design = engineer.load(robots.line_follower("build a line follower robot"))
    svg, words = wiring.render(design)
    xml.dom.minidom.parseString(svg)
    assert len(words) == len(design["wires"])
    assert "black wire" in words[0] and "battery" in words[-1] and "+" in words[-1]
    assert any("Left motor" in w for w in words) and "Join on a breadboard row" in svg


def test_3d_wires_match_the_wiring_sheet():
    pytest.importorskip("manifold3d")
    from mars.workspace import body, robots, sheet, wiring

    design = engineer.load(robots.line_follower("build a line follower robot"))
    made = sheet.model(design, body.settings({}), {})
    assert made["missing"] == 0 and len(made["wires"]) == len(design["wires"])
    assert [w["text"] for w in made["wires"]] == wiring.render(design)[1]
    assert len({tuple(w["ends"][0]["at"] + w["ends"][1]["at"]) for w in made["wires"]}) == len(made["wires"])
