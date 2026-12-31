// A simulated Uno that can be stepped, with pretend parts on its pins.
import {CPU, avrInstruction, AVRIOPort, portBConfig, portCConfig, portDConfig, AVRTimer, timer0Config, timer1Config, timer2Config,
        AVRUSART, usart0Config, AVRADC, adcConfig, AVREEPROM, EEPROMMemoryBackend, eepromConfig, PinState} from "avr8js";

export const HZ = 16e6;
const where = name => { const n = Number(name.slice(1)); return name[0] === "A" ? ["C", n] : n < 8 ? ["D", n] : ["B", n - 8]; };

export class Machine {
  constructor(hex) {
    const bytes = new Uint8Array(0x8000);
    for (const line of hex.split(/\r?\n/)) {
      if (line[0] !== ":" || line.slice(7, 9) !== "00") continue;
      const count = parseInt(line.slice(1, 3), 16), at = parseInt(line.slice(3, 7), 16);
      for (let i = 0; i < count; i++) bytes[at + i] = parseInt(line.substr(9 + i * 2, 2), 16);
    }
    this.cpu = new CPU(new Uint16Array(bytes.buffer));
    this.ports = {B: new AVRIOPort(this.cpu, portBConfig), C: new AVRIOPort(this.cpu, portCConfig), D: new AVRIOPort(this.cpu, portDConfig)};
    new AVRTimer(this.cpu, timer0Config); new AVRTimer(this.cpu, timer1Config); new AVRTimer(this.cpu, timer2Config);
    new AVREEPROM(this.cpu, new EEPROMMemoryBackend(1024), eepromConfig);
    this.serial = ""; this.outbox = []; this.lines = ""; this.hear = null;
    this.usart = new AVRUSART(this.cpu, usart0Config, HZ);
    this.usart.onByteTransmit = byte => {
      const c = String.fromCharCode(byte);
      this.serial = (this.serial + c).slice(-600);
      if (c === "\n") { this.hear?.(this.lines.trim()); this.lines = ""; } else if (this.lines.length < 200) this.lines += c;
    };
    this.adc = new AVRADC(this.cpu, adcConfig);
    this.watched = new Map(); this.sample = 0;
  }
  send(text) { this.outbox.push(...text); }  // Typed into the board's serial port, a byte at a time.
  set(name, value) {  // 0 or 1; on an A pin, more than 1 is an analog reading up to 1023.
    const [port, bit] = where(name);
    if (name[0] === "A") this.adc.channelValues[bit] = value > 1 ? value * 5 / 1023 : value ? 5 : 0;
    this.ports[port].setPin(bit, name[0] === "A" && value > 1 ? value > 511 : !!value);
  }
  high(name) { const [port, bit] = where(name); return this.ports[port].pinState(bit) === PinState.High; }
  onChange(name, act) {
    const [port, bit] = where(name); let last = false;
    this.ports[port].addListener(() => { const now = this.high(name); if (now !== last) { last = now; act(now, this.cpu.cycles); } });
  }
  servo(name, angle) {  // The angle comes from the length of each pulse, as the Arduino Servo library sends it.
    let rose = 0;
    this.onChange(name, (up, at) => { if (up) rose = at; else { const us = (at - rose) / 16; if (us > 400 && us < 2700) angle(Math.max(0, Math.min(180, (us - 544) / 1856 * 180))); } });
  }
  sonar(trig, echo, distance) {  // HC-SR04: after the trigger pulse, echo stays high 58 µs for each cm.
    let busy = false;
    this.onChange(trig, up => {
      if (up || busy) return;
      busy = true;
      this.cpu.addClockEvent(() => { this.set(echo, 1); this.cpu.addClockEvent(() => { this.set(echo, 0); busy = false; }, Math.round(Math.max(2, Math.min(400, distance())) * 58 * 16)); }, 3200);
    });
  }
  // Runs for some milliseconds and returns how much of that time each asked pin was high.
  run(ms, names) {
    const end = this.cpu.cycles + ms * HZ / 1000, high = names.map(() => 0); let total = 0;
    while (this.cpu.cycles < end) {
      avrInstruction(this.cpu); this.cpu.tick();
      if (this.outbox.length && !this.usart.rxBusy && this.usart.writeByte(this.outbox[0].charCodeAt(0)) !== false) this.outbox.shift();
      if (this.cpu.cycles >= this.sample) {
        this.sample = this.cpu.cycles + 101;  // Not a multiple of any timer period, so PWM is measured fairly.
        for (let i = 0; i < names.length; i++) if (this.high(names[i])) high[i]++;
        total++;
      }
    }
    return Object.fromEntries(names.map((name, i) => [name, total ? high[i] / total : 0]));
  }
}
