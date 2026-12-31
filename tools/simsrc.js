// Runs compiled Arduino Uno code and measures its pins. Build: see tools/build_sim.sh
import {CPU, avrInstruction, AVRIOPort, portBConfig, portCConfig, portDConfig, AVRTimer, timer0Config, timer1Config, timer2Config,
        AVRUSART, usart0Config, AVRADC, adcConfig, PinState} from "avr8js";

const HZ = 16e6;
function flash(hex) {
  const bytes = new Uint8Array(0x8000);
  for (const line of hex.split(/\r?\n/)) {
    if (line[0] !== ":" || line.slice(7, 9) !== "00") continue;
    const count = parseInt(line.slice(1, 3), 16), at = parseInt(line.slice(3, 7), 16);
    for (let i = 0; i < count; i++) bytes[at + i] = parseInt(line.substr(9 + i * 2, 2), 16);
  }
  return new Uint16Array(bytes.buffer);
}

export async function run(hex, checks, pause) {
  const cpu = new CPU(flash(hex));
  const ports = {B: new AVRIOPort(cpu, portBConfig), C: new AVRIOPort(cpu, portCConfig), D: new AVRIOPort(cpu, portDConfig)};
  new AVRTimer(cpu, timer0Config); new AVRTimer(cpu, timer1Config); new AVRTimer(cpu, timer2Config);
  const usart = new AVRUSART(cpu, usart0Config, HZ), adc = new AVRADC(cpu, adcConfig);
  let serial = "";
  usart.onByteTransmit = byte => { if (serial.length < 4000) serial += String.fromCharCode(byte); };
  const where = name => { const n = Number(name.slice(1));
    if (name[0] === "A") return ["C", n, 14 + n];
    return n < 8 ? ["D", n, n] : ["B", n - 8, n]; };
  const results = [];
  for (const check of checks) {
    for (const [name, value] of Object.entries(check.set || {})) {
      const [port, bit] = where(name);
      if (name[0] === "A" && value > 1) adc.channelValues[bit] = value * 5 / 1023;
      else { ports[port].setPin(bit, !!value); if (name[0] === "A") adc.channelValues[bit] = value ? 5 : 0; }
    }
    const names = Object.keys(check.expect || {});
    const watch = names.map(name => ({name, at: where(name), high: 0, total: 0, last: null, changes: 0}));
    const before = serial.length, start = cpu.cycles, length = check.ms * HZ / 1000;
    let sample = start + length / 4;  // Give the code a moment to react before measuring.
    while (cpu.cycles < start + length) {
      const slice = Math.min(start + length, cpu.cycles + HZ / 100);
      while (cpu.cycles < slice) {
        avrInstruction(cpu); cpu.tick();
        if (cpu.cycles >= sample) {
          sample += 101;  // Not a multiple of any timer period, so PWM is measured fairly.
          for (const w of watch) {
            const high = ports[w.at[0]].pinState(w.at[1]) === PinState.High;
            w.high += high; w.total++; if (w.last !== null && w.last !== high) w.changes++; w.last = high;
          }
        }
      }
      if (pause) await pause();
    }
    const wrong = [];
    for (const w of watch) {
      const duty = w.total ? w.high / w.total : 0, want = check.expect[w.name];
      const got = duty < .02 ? "off" : duty > .98 ? "fully on" : "on " + Math.round(duty * 100) + "%";
      const ok = want === "off" ? duty < .02 : want === "on" ? duty > .05 : want === "blink" ? w.changes >= 2 : false;
      if (!ok) wrong.push(w.name + " should be " + want + " but was " + (want === "blink" ? "steady " : "") + got);
    }
    if (check.serial && !serial.slice(before).includes(check.serial)) wrong.push('the serial monitor never showed "' + check.serial + '"');
    results.push({name: check.name, ok: !wrong.length, wrong});
  }
  return {results, serial: serial.split("\n").filter(line => !line.startsWith("@")).join("\n").trim().slice(-600)};
}
