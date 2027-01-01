"""Ready designs that need no AI model, so they are the same every time."""

import json
import re

SKETCH = "src/main.cpp"

CODE = """#include <Arduino.h>
#include <EEPROM.h>

// Left motor on ENA, IN1, IN2. Right motor on ENB, IN3, IN4.
const int ENA = 5, IN1 = 7, IN2 = 8, ENB = 6, IN3 = 9, IN4 = 10;
const int LEFT = 2, RIGHT = 3;

// MARS-TUNE: these can be changed over USB while the robot is plugged in.
struct Setting { const char *name; int value, low, high; };
Setting settings[] = {
  {"speed", 170, 0, 255},    // Keep below 220 for 6 V motors.
  {"turn", 0, -200, 200},    // Inner wheel while turning. Below 0 it runs backwards.
  {"hold", 0, 0, 400},       // Milliseconds to keep turning after the line is lost sideways.
  {"cross", 0, 0, 2},        // Both sensors black: 0 stop, 1 go straight, 2 keep the last turn.
  {"online", 1, 0, 1},       // What a sensor reads on black.
  {"trim", 0, -60, 60},      // Above 0 slows the left wheel, below 0 the right one.
  {"run", 1, 0, 1},          // 0 stops the motors. Not saved.
};
enum { SPEED, TURN, HOLD, CROSS, ONLINE, TRIM, RUN, COUNT };
const byte MARK = 0x5A;

char line[32];
byte length = 0;
int side = 0;                 // Which way the last turn went: -1 left, 1 right.
unsigned long seen = 0, told = 0;

void wheel(int en, int forward, int back, int power) {
  digitalWrite(forward, power >= 0 ? HIGH : LOW);
  digitalWrite(back, power >= 0 ? LOW : HIGH);
  analogWrite(en, min(abs(power), 255));
}

void drive(int left, int right) {
  int trim = settings[TRIM].value;
  if (left > 0) left = max(left - max(trim, 0), 0);
  if (right > 0) right = max(right + min(trim, 0), 0);
  if (!settings[RUN].value) left = right = 0;
  wheel(ENA, IN1, IN2, left);
  wheel(ENB, IN3, IN4, right);
}

void show(int i) {
  Serial.print(F("@p "));
  Serial.print(settings[i].name); Serial.print(' ');
  Serial.print(settings[i].value); Serial.print(' ');
  Serial.print(settings[i].low); Serial.print(' ');
  Serial.println(settings[i].high);
}

void command() {
  if (!strcmp(line, "list")) {
    for (int i = 0; i < COUNT; i++) show(i);
    Serial.println(F("@end"));
  } else if (!strcmp(line, "save")) {
    EEPROM.update(0, MARK);
    for (int i = 0; i < RUN; i++) EEPROM.put(1 + i * 2, settings[i].value);
    Serial.println(F("@saved"));
  } else if (!strcmp(line, "reset")) {
    EEPROM.update(0, 0);
    Serial.println(F("@reset"));
  } else if (!strncmp(line, "set ", 4)) {
    char *name = line + 4, *space = strchr(name, ' ');
    if (!space) return;
    *space = 0;
    for (int i = 0; i < COUNT; i++)
      if (!strcmp(name, settings[i].name)) {
        settings[i].value = constrain(atol(space + 1), settings[i].low, settings[i].high);
        show(i);
      }
  }
}

void listen() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\\n') { line[length] = 0; length = 0; command(); }
    else if (c != '\\r' && length < sizeof(line) - 1) line[length++] = c;
  }
}

void setup() {
  pinMode(ENA, OUTPUT);
  pinMode(IN1, OUTPUT);
  pinMode(IN2, OUTPUT);
  pinMode(ENB, OUTPUT);
  pinMode(IN3, OUTPUT);
  pinMode(IN4, OUTPUT);
  pinMode(LEFT, INPUT);
  pinMode(RIGHT, INPUT);
  Serial.begin(115200);
  if (EEPROM.read(0) == MARK)
    for (int i = 0; i < RUN; i++) {
      int saved;
      EEPROM.get(1 + i * 2, saved);
      settings[i].value = constrain(saved, settings[i].low, settings[i].high);
    }
  drive(0, 0);
}

void loop() {
  listen();
  bool left = digitalRead(LEFT) == settings[ONLINE].value;
  bool right = digitalRead(RIGHT) == settings[ONLINE].value;
  int speed = settings[SPEED].value, turn = settings[TURN].value;
  bool holding = side && millis() - seen < (unsigned long)settings[HOLD].value;

  if (left && right) {                          // A crossing, a sharp corner or the finish.
    if (settings[CROSS].value == 1 || (settings[CROSS].value == 2 && !side)) drive(speed, speed);
    else if (settings[CROSS].value == 2) drive(side < 0 ? turn : speed, side < 0 ? speed : turn);
    else drive(0, 0);
  } else if (left) { side = -1; seen = millis(); drive(turn, speed); }     // Turn left.
  else if (right) { side = 1; seen = millis(); drive(speed, turn); }       // Turn right.
  else if (holding) drive(side < 0 ? turn : speed, side < 0 ? speed : turn);
  else drive(speed, speed);                     // The line is between the sensors.

  if (millis() - told > 250 && Serial.availableForWrite() > 30) {
    told = millis();
    Serial.print(F("@v left ")); Serial.print(left);
    Serial.print(F(" right ")); Serial.println(right);
  }
}
"""


def is_line_follower(design: dict) -> bool:
    """The same wiring as the ready design, so the ready code fits it."""
    ready = json.loads(line_follower("build a line follower")["design.json"])
    wires = lambda d: {tuple(w) for w in d["wires"]}
    return design["board"] == "uno" and wires(design) == wires(ready)


def line_follower(request: str) -> dict[str, str] | None:
    if not re.fullmatch(r"(?i)(?:(?:build|make|create|design)(?: me)? )?(?:a |an )?(?:simple |basic )?line[ -]?follow(?:er|ing)(?: robot| car| bot)?(?: (?:with|using|on) (?:an? )?(?:arduino(?: uno)?|uno))?", request.strip(" .!")):
        return None
    part = lambda ident, key, kind, name, value="": {"id": ident, "part": key, "type": kind, "name": name, "value": value}
    design = {
        "title": "Line follower robot", "board": "uno",
        "parts": [part("drv", "l298n", "motor_driver", "L298N motor driver module"),
                  part("left", "tt_motor", "motor", "TT gear motor"), part("right", "tt_motor", "motor", "TT gear motor"),
                  part("eye_l", "ir_sensor", "sensor", "IR line sensor module"), part("eye_r", "ir_sensor", "sensor", "IR line sensor module"),
                  part("bat", "battery_2x18650", "battery", "2 x 18650 battery holder", "7.4V")],
        "wires": [["bat.+", "drv.vs"], ["bat.+", "board.VIN"], ["bat.-", "board.GND"], ["drv.gnd", "board.GND"],
                  ["board.D5", "drv.ena"], ["board.D7", "drv.in1"], ["board.D8", "drv.in2"],
                  ["board.D6", "drv.enb"], ["board.D9", "drv.in3"], ["board.D10", "drv.in4"],
                  ["drv.out1", "left.1"], ["drv.out2", "left.2"], ["drv.out3", "right.1"], ["drv.out4", "right.2"],
                  ["eye_l.vcc", "board.5V"], ["eye_l.gnd", "board.GND"], ["eye_l.do", "board.D2"],
                  ["eye_r.vcc", "board.5V"], ["eye_r.gnd", "board.GND"], ["eye_r.do", "board.D3"]],
        "tests": ["Press Tune to change speed and turning over USB without rewriting the code.",
                  "Remove the two small jumpers on ENA and ENB of the L298N before wiring those pins.",
                  "With the wheels off the ground, both wheels turn forward. If one turns backward, swap its two wires.",
                  "Cover one sensor with black tape: the wheel on that side stops. If the opposite happens, set online to 0 in Tune.",
                  "Put it on a black line on a white floor."],
        "checks": [
            {"name": "line between the sensors: go straight", "set": {"D2": 0, "D3": 0}, "expect": {"D5": "on", "D6": "on", "D7": "on", "D8": "off", "D9": "on", "D10": "off"}},
            {"name": "line under the left sensor: turn left", "set": {"D2": 1, "D3": 0}, "expect": {"D5": "off", "D6": "on"}},
            {"name": "line under the right sensor: turn right", "set": {"D2": 0, "D3": 1}, "expect": {"D5": "on", "D6": "off"}},
            {"name": "both on a line: stop", "set": {"D2": 1, "D3": 1}, "expect": {"D5": "off", "D6": "off"}},
        ],
    }
    return {"design.json": json.dumps(design, indent=2) + "\n", SKETCH: CODE}
