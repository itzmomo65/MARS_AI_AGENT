// The Blueprint view: watch a design come together in 3D. It draws design.json; it is not a simulation.
"use strict";
const Blueprint = (() => {
  const css = `
#blueprint{position:fixed;left:8px;right:8px;top:62px;bottom:8px;z-index:9500;border:1px solid #1f6f8b;border-radius:14px;overflow:hidden;
  background:radial-gradient(circle at 50% 45%,#08202c 0,#02070b 70%);color:#cdf6ff;font:13px system-ui,sans-serif;box-shadow:0 0 40px #0ff2}
#blueprint[hidden]{display:none}
#blueprint canvas{position:absolute;inset:0;width:100%;height:100%;cursor:grab;touch-action:none}
#bptop{position:absolute;left:14px;right:14px;top:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;pointer-events:none}
#bptop b{letter-spacing:3px;margin-right:8px}#bptop .grow{flex:1}#bptop button{pointer-events:auto}
#blueprint button{background:#06222e;color:#cdf6ff;border:1px solid #1f6f8b;border-radius:6px;padding:4px 12px;cursor:pointer}
.bpstage{padding:2px 10px;border:1px solid #244;border-radius:20px;color:#5b8791}
.bpstage.now{border-color:#4ff;color:#fff;box-shadow:0 0 12px #4ff8}.bpstage.ok{border-color:#3d8;color:#7fa}.bpstage.bad{border-color:#f55;color:#f99}
#bpsay{position:absolute;left:14px;right:14px;bottom:12px;text-align:center;font-size:15px;text-shadow:0 0 8px #4ff8;pointer-events:none;white-space:pre-wrap}
#bpinfo{position:absolute;right:14px;top:52px;width:240px;max-height:60%;overflow:auto;background:#04131ccc;border:1px solid #1f6f8b;border-radius:10px;padding:10px;white-space:pre-wrap}
#bpinfo[hidden]{display:none}
#bpwokwi{position:absolute;left:14px;top:52px;width:330px;max-height:75%;overflow:auto;background:#04131cee;border:1px solid #1f6f8b;border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:8px;white-space:pre-wrap}
#bpwokwi[hidden]{display:none}
#bpbuild{position:absolute;right:14px;top:52px;width:300px;max-height:calc(100% - 100px);overflow:auto;background:#04131cf2;border:1px solid #1f6f8b;border-radius:10px;padding:12px;white-space:pre-wrap}
#bpbuild[hidden]{display:none}#bpbuild button{margin:0 4px 6px 0;padding:3px 8px}#bpbuild .step{margin:6px 0;font-size:15px}
#bptests{position:absolute;right:14px;top:52px;width:320px;max-height:75%;overflow:auto;background:#04131cf2;border:1px solid #1f6f8b;border-radius:10px;padding:12px;white-space:pre-wrap}
#bptests[hidden]{display:none}#bptests .ok{color:#4dff9e}#bptests .bad{color:#ff7a88}
#bpcost{position:absolute;left:14px;top:52px;bottom:44px;width:min(560px,calc(100% - 28px));overflow-x:hidden;overflow-y:auto;background:#04131cf2;border:1px solid #1f6f8b;border-radius:10px;padding:12px}
#bpcost[hidden]{display:none}#bpcost .line{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px 0;border-bottom:1px solid #12465a}
#bpcost .line span{flex:1 0 100%}#bpcost input{width:72px;background:#02070b;color:#cdf6ff;border:1px solid #1f6f8b;border-radius:4px;padding:3px}
#bpcost select{width:auto;margin:0;padding:3px;background:#02070b;color:#cdf6ff;border:1px solid #1f6f8b}#bpcost input{margin:0}#bpcost button{margin:0;padding:3px 8px}#bpcost .sum{font-size:17px;padding:8px 0;white-space:pre-wrap}
#bpboard{position:absolute;left:14px;right:14px;top:52px;bottom:14px;overflow:auto;background:#04131cf7;border:1px solid #1f6f8b;border-radius:10px;padding:12px;display:flex;gap:14px;flex-wrap:wrap;align-content:flex-start;z-index:4}
#bpboard[hidden]{display:none}#bpboard img{flex:2 1 420px;min-width:0;max-width:760px;height:auto;align-self:flex-start}#bpboard .side{flex:1 1 260px;white-space:pre-wrap}#bpboard .warn{color:#ffd166}
#bpusb{position:absolute;right:14px;top:52px;width:330px;max-height:calc(100% - 70px);overflow-y:auto;background:#04131cf7;border:1px solid #1f6f8b;border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:6px;white-space:pre-wrap;z-index:4}
#bpusb[hidden]{display:none}#bpusb input{width:100%;margin:0}#bpusb .row{display:flex;gap:6px;flex-wrap:wrap}
#bpdraw{position:absolute;left:14px;right:14px;top:52px;bottom:14px;overflow:auto;background:#0c2340f7;border:1px solid #1f6f8b;border-radius:10px;padding:10px;z-index:4}#bpdraw[hidden]{display:none}#bpdraw .bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px}#bpdraw img{width:100%;height:calc(100% - 44px);object-fit:contain;display:block}#bpdraw img.big{width:220%;height:auto;max-width:none}
#bpwiring{position:absolute;left:14px;right:14px;top:52px;bottom:14px;overflow:auto;background:#0c2340f7;border:1px solid #1f6f8b;border-radius:10px;padding:10px;z-index:4}#bpwiring[hidden]{display:none}#bpwiring .bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:8px;align-items:center}#bpwiring svg{width:100%;height:auto;display:block}#bpwiring .wire{cursor:pointer}#bpwiring svg.picking .wire:not(.on){opacity:.18}
#bpcasebar{position:absolute;left:14px;bottom:44px;display:flex;gap:8px}#bpcasebar[hidden]{display:none}#bpwokwi textarea{height:90px;background:#02070b;color:#cdf6ff;border:1px solid #1f6f8b}`;
  document.head.append(Object.assign(document.createElement("style"), {textContent: css}));
  const box = document.createElement("section"); box.id = "blueprint"; box.hidden = true; box.setAttribute("aria-label", "Blueprint");
  box.innerHTML = '<canvas></canvas><div id="bptop"><b>BLUEPRINT</b><span class="bpstage">Design</span><span class="bpstage">Safety check</span>' +
    '<span class="bpstage">Compile</span><span class="bpstage">Ready</span><span class="grow"></span><button id="bptest">Test</button><button id="bpserial">Read board</button><button id="bpbackup">Back up</button><button id="bpprices">Prices</button><button id="bpcase">Case</button><button id="bpbody">Body</button><button id="bptune">Tune</button><button id="bppcb">PCB</button><button id="bpsheet">Sheet</button><button id="bpsheet3d">3D sheet</button><button id="bpwires">Wiring</button><button id="bpbench">3D test</button><button id="bpsim">Simulate</button><button id="bpcompile">Compile</button><button id="bpreplay">Replay</button><button id="bpclose">✕</button></div>' +
    '<div id="bpinfo" hidden></div><div id="bpwokwi" hidden></div><div id="bptests" hidden></div><div id="bpbuild" hidden></div><div id="bpcost" hidden></div><div id="bpcasebar" hidden><button data-do="taller">Taller</button><button data-do="shorter">Shorter</button><button data-do="folder">Open STL folder</button></div><div id="bpboard" hidden></div><div id="bpdraw" hidden></div><div id="bpwiring" hidden></div><div id="bpusb" hidden></div><div id="bpsay"></div>';
  document.body.append(box);
  const canvas = box.querySelector("canvas"), pen = canvas.getContext("2d"), say = box.querySelector("#bpsay"), info = box.querySelector("#bpinfo");
  const stages = [...box.querySelectorAll(".bpstage")];
  let data = {}, design = null, found = null, key = "", project = "", log = "", began = 0, yaw = -.5, pitch = .85, zoom = 1,
      held = null, touched = 0, box3 = null, running = false, asking = false, polled = 0, hits = [], frame = 0;

  const text = v => String(v ?? "");
  function read(raw) {
    try {
      const d = JSON.parse(raw), esp = text(d.board).toLowerCase() === "esp32";
      const parts = d.parts.slice(0, 60).map(p => ({id: text(p.id), type: text(p.type).toLowerCase(), name: text(p.name || p.type), value: text(p.value)}));
      const pinName = p => { const u = p.toUpperCase().replace(/ /g, ""); if (u.startsWith("GND")) return "GND";
        const n = u.match(/^(?:GPIO|D|IO)?(\d+)$/); return n ? (esp ? "GPIO" : "D") + Number(n[1]) : u; };
      const wires = d.wires.slice(0, 200).map(w => w.map(end => { const s = text(end), at = s.indexOf("."), owner = s.slice(0, at), pin = s.slice(at + 1);
        return {owner, pin: owner === "board" ? pinName(pin) : pin.toLowerCase()}; }));
      return {title: text(d.title), board: esp ? "ESP32 DevKit" : "Arduino Uno", parts, wires, checks: Array.isArray(d.checks) ? d.checks.length : 0};
    } catch { return null; }
  }
  // Where everything stands: the board in the middle, the parts around it, and a point for every pin.
  function place(d) {
    const points = {}, pins = [...new Set(d.wires.flat().filter(e => e.owner === "board").map(e => e.pin))];
    const bw = 190, bd = Math.max(120, Math.ceil(pins.length / 2) * 26);
    pins.forEach((pin, i) => { const side = i % 2 ? 1 : -1; points["board." + pin] = [side * (bw / 2 - 12), 16, -bd / 2 + 20 + Math.floor(i / 2) * 26]; });
    const radius = Math.max(230, d.parts.length * 34);
    d.parts.forEach((part, i) => {
      const angle = -Math.PI / 2 + i * 2 * Math.PI / Math.max(d.parts.length, 3);
      part.at = [Math.cos(angle) * radius, 0, Math.sin(angle) * radius * .8];
      const names = [...new Set(d.wires.flat().filter(e => e.owner === part.id).map(e => e.pin))];
      // Pins stay on top of their own part: many pins go in two rows, and the box grows to hold them.
      const rows = names.length > 4 ? 2 : 1, across = Math.ceil(names.length / rows);
      const shape = [...({led: [20, 34, 20], resistor: [52, 14, 14], battery: [70, 40, 34], servo: [46, 40, 24], motor: [40, 40, 40], sensor: [56, 14, 36], module: [56, 14, 36], display: [70, 8, 42]}[part.type] || [36, 20, 28])];
      shape[0] = Math.max(shape[0], across * 14 + 8); if (rows > 1) shape[2] = Math.max(shape[2], 36);
      part.shape = shape;
      names.forEach((pin, n) => points[part.id + "." + pin] = [part.at[0] + (n % across - (across - 1) / 2) * 14, shape[1],
        part.at[2] + (rows > 1 ? (n < across ? -1 : 1) * shape[2] / 4 : 0)]);
    });
    d.points = points; d.pins = pins; d.size = [bw, bd]; d.radius = radius;
  }

  const project3 = ([x, y, z]) => {
    const cx = x * Math.cos(yaw) - z * Math.sin(yaw), cz = x * Math.sin(yaw) + z * Math.cos(yaw);
    const up = y * Math.cos(pitch) - cz * Math.sin(pitch), depth = y * Math.sin(pitch) + cz * Math.cos(pitch);
    const room = Math.min(canvas.clientWidth / (design ? design.radius * 2.6 : 600), (canvas.clientHeight - 90) / (design ? design.radius * 2 : 460));
    const scale = room * zoom * 900 / (900 - depth);
    return [canvas.clientWidth / 2 + cx * scale, canvas.clientHeight / 2 - up * scale, depth, scale];
  };
  function line(points, colour, width, glow) {
    pen.strokeStyle = colour; pen.lineWidth = width; pen.shadowColor = colour; pen.shadowBlur = glow || 0;
    pen.beginPath(); points.forEach((p, i) => { const [x, y] = project3(p); i ? pen.lineTo(x, y) : pen.moveTo(x, y); }); pen.stroke(); pen.shadowBlur = 0;
  }
  function solid(centre, w, h, d, colour, grow) {
    const [x, y, z] = centre, a = w * grow / 2, b = d * grow / 2, top = y + h * grow;
    const low = [[x - a, y, z - b], [x + a, y, z - b], [x + a, y, z + b], [x - a, y, z + b]], high = low.map(p => [p[0], top, p[2]]);
    pen.fillStyle = colour + "22";
    pen.beginPath(); high.forEach((p, i) => { const [sx, sy] = project3(p); i ? pen.lineTo(sx, sy) : pen.moveTo(sx, sy); }); pen.fill();
    line([...low, low[0]], colour, 1, 4); line([...high, high[0]], colour, 1.6, 10);
    low.forEach((p, i) => line([p, high[i]], colour, 1, 4));
  }
  function label(point, words, colour, size = 12) {
    const [x, y] = project3(point); pen.font = size + "px system-ui,sans-serif"; pen.textAlign = "center"; pen.fillStyle = colour;
    pen.shadowColor = "#000"; pen.shadowBlur = 4; pen.fillText(words, x, y); pen.shadowBlur = 0;
  }
  // What is wrong with a part, in the words of the rule check.
  const faults = part => !found ? [] : [...found.errors.filter(e => new RegExp("(^|\\s)" + part.id.replace(/\W/g, "\\$&") + "(\\W|$)").test(e))];
  const ease = v => v <= 0 ? 0 : v >= 1 ? 1 : 1 - Math.pow(1 - v, 3);

  function draw(now) {
    if (box.hidden) return;
    frame = requestAnimationFrame(draw);
    const ratio = devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
    pen.setTransform(ratio, 0, 0, ratio, 0, 0); pen.clearRect(0, 0, w, h); hits = [];
    if (shell) return drawBody(now);
    if (!held && now - touched > 4000) yaw += .0022;
    if (box3 && design) return drawCase(now);
    const reach = design ? design.radius * 1.3 : 300;
    for (let v = -reach; v <= reach; v += reach / 6) { line([[v, -2, -reach], [v, -2, reach]], "#12506455", 1); line([[-reach, -2, v], [reach, -2, v]], "#12506455", 1); }
    if (!design) {  // Still thinking: a scanner.
      const turn = now / 500;
      for (let r = 40; r <= 160; r += 40) line(Array.from({length: 49}, (_, i) => [Math.cos(i / 48 * Math.PI * 2) * r, 0, Math.sin(i / 48 * Math.PI * 2) * r]), "#2bd8ff66", 1, 6);
      line([[0, 0, 0], [Math.cos(turn) * 160, 0, Math.sin(turn) * 160]], "#7ff", 2, 16);
      stage(data.busy ? 0 : -1);
      say.textContent = data.busy ? "FRIDAY is designing…" : "No design here yet. Type: engineer blink an LED";
      return;
    }
    const t = (now - began) / 1000, partsEnd = 1 + design.parts.length * .7, wiresEnd = partsEnd + design.wires.length * .55, scanEnd = wiresEnd + design.parts.length * .45 + .4;
    let words = "Placing the " + design.board;
    const grow = ease(t);
    solid([0, 0, 0], design.size[0], 14, design.size[1], "#2bd8ff", grow);
    if (grow > .9) {
      solid([0, 14, -design.size[1] / 2 + 14], 46, 14, 22, "#8aa4ff", 1);
      label([0, 44, 0], design.board, "#eaffff", 14);
      for (const pin of design.pins) { const p = design.points["board." + pin]; solid(p, 7, 5, 7, "#ffd166", 1); label([p[0] * 1.3, 18, p[2]], pin, "#ffd166", 11); }
    }
    design.parts.forEach((part, i) => {
      const k = ease((t - 1 - i * .7) / .7); if (!k) return;
      if (k < 1) words = "Adding " + part.name + (part.value ? " (" + part.value + ")" : "");
      const scanned = t > wiresEnd + i * .45, bad = faults(part).length;
      const colour = scanned && found ? (bad ? "#ff5566" : "#4dff9e") : "#7fe9ff";
      const at = [part.at[0], (1 - k) * 260, part.at[2]];
      const shape = part.shape;
      solid(at, ...shape, colour, .4 + .6 * k);
      if (part.type === "led") { const [x, y, , s] = project3([at[0], at[1] + 40, at[2]]); pen.fillStyle = "#ff4d6d"; pen.shadowColor = "#ff4d6d";
        pen.shadowBlur = t > scanEnd && Math.floor(now / 1000) % 2 ? 28 : 6; pen.beginPath(); pen.arc(x, y, 7 * s, 0, 7); pen.fill(); pen.shadowBlur = 0; }
      label([at[0], at[1] + shape[1] + 26, at[2]], part.name, colour);
      if (part.value) label([at[0], at[1] - 14, at[2]], part.value, "#9ac");
      const [x, y, , s] = project3([at[0], at[1] + 14, at[2]]); hits.push({x, y, r: 34 * s + 8, part});
      if (scanned && t < wiresEnd + i * .45 + .45) words = "Safety check: " + part.name;
    });
    design.wires.forEach((wire, i) => {
      const k = ease((t - partsEnd - i * .55) / .55); if (!k) return;
      const a = design.points[wire[0].owner + "." + wire[0].pin], b = design.points[wire[1].owner + "." + wire[1].pin]; if (!a || !b) return;
      const pins = [wire[0].pin, wire[1].pin], colour = pins.includes("GND") ? "#c9d6df" : pins.some(p => p === "5V" || p === "3V3" || p === "VIN") ? "#ff6b6b" : "#39f0d0";
      const lift = 55 + (i % 4) * 16, curve = [];
      for (let s = 0; s <= 24; s++) { const u = s / 24 * k; curve.push([a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u + Math.sin(u * Math.PI) * lift, a[2] + (b[2] - a[2]) * u]); }
      line(curve, colour, 2.4, 12);
      const [x, y] = project3(curve[curve.length - 1]); pen.fillStyle = "#fff"; pen.beginPath(); pen.arc(x, y, k < 1 ? 4 : 2.5, 0, 7); pen.fill();
      if (k < 1) words = "Wiring " + end(wire[0]) + "  →  " + end(wire[1]);
    });
    let now_ = 0;
    if (t > wiresEnd) now_ = 1;
    const failed = /\nFailed\.\s*$/.test(log), compiled = /(Compiled|Uploaded)\.[^\n]*\s*$/.test(log);
    if (t > scanEnd) {
      if (!found) words = data.busy ? "Checking…" : "Design drawn.";
      else if (found.errors.length) words = "Do not build yet.\n" + found.errors.slice(0, 2).join("\n");
      else if (running) { now_ = 2; const last = log.trim().split("\n").pop() || ""; words = "Compiling…  " + last.slice(-90); }
      else if (failed) { now_ = 2; words = "Compile failed. Open the Run log."; }
      else if (compiled) { now_ = 3; words = "Ready to build. The code compiles and the rule check passed."; if (design.checks && design.board === "Arduino Uno" && tested !== key && !data.busy) test(); }
      else { now_ = 2; words = "Safety check passed" + (found.warnings.length ? " with " + found.warnings.length + " warning(s)" : "") + ". Press Compile when ready."; }
    }
    stage(now_, found && found.errors.length && t > wiresEnd ? 1 : failed && !running ? 2 : -1);
    say.textContent = words;
  }
  const end = e => e.owner === "board" ? "board " + e.pin : ((design.parts.find(p => p.id === e.owner) || {}).name || e.owner) + " " + e.pin;
  // The case, with the lid coming down over the board. 3 units are 1 mm.
  function drawCase(now) {
    const s = 3, [ox, oy, oz] = box3.outer, at = (x, y, z) => [(x - ox / 2) * s, z * s, (y - oy / 2) * s];
    const rect = (x0, y0, x1, y1, z, colour, width = 1.4) => line([at(x0, y0, z), at(x1, y0, z), at(x1, y1, z), at(x0, y1, z), at(x0, y0, z)], colour, width, 8);
    const ring = (point, r, colour) => line(Array.from({length: 25}, (_, i) => point(Math.cos(i / 24 * 6.2832) * r, Math.sin(i / 24 * 6.2832) * r)), colour, 1.6, 8);
    const low = oz - 2;
    for (let v = -300; v <= 300; v += 60) { line([at(ox / 2 + v / s, oy / 2 - 100, -1), at(ox / 2 + v / s, oy / 2 + 100, -1)], "#12506455", 1); line([at(ox / 2 - 100, oy / 2 + v / s, -1), at(ox / 2 + 100, oy / 2 + v / s, -1)], "#12506455", 1); }
    rect(0, 0, ox, oy, 0, "#2bd8ff"); rect(0, 0, ox, oy, low, "#2bd8ff"); rect(2, 2, ox - 2, oy - 2, low, "#2bd8ff88", 1);
    for (const [x, y] of [[0, 0], [ox, 0], [ox, oy], [0, oy]]) line([at(x, y, 0), at(x, y, low)], "#2bd8ff", 1.4, 8);
    const u = box3.usb; line([at(0, u.y0, u.z0), at(0, u.y1, u.z0), at(0, u.y1, u.z1), at(0, u.y0, u.z1), at(0, u.y0, u.z0)], "#ffd166", 2, 10);
    for (const h of box3.front) ring((a, b) => at(ox, h.y + a, h.z + b), h.r, "#ffd166");
    const p = box3.pcb; solid(at(p.x + p.length / 2, p.y + p.width / 2, p.z), p.length * s, 1.6 * s, p.width * s, "#4dff9e", 1);
    label(at(p.x + p.length / 2, p.y + p.width / 2, p.z + 8), design.board, "#eaffff", 13);
    for (const h of box3.lid) solid(at(h.x, h.y, low - 9), h.r * 1.6 * s, 7 * s, h.r * 1.6 * s, "#7fe9ff", 1);
    const down = ease((now - began) / 1000 / 2.2 - .2), z = oz + (1 - down) * 45;
    rect(0, 0, ox, oy, z, "#c58bff", 2); rect(0, 0, ox, oy, z - 2, "#c58bff", 1);
    for (const h of box3.lid) ring((a, b) => at(h.x + a, h.y + b, z), h.r, "#fff");
    const named = new Set();
    for (const h of box3.lid) if (!named.has(h.id)) { named.add(h.id); label(at(h.x, h.y, z + 6), h.name, "#cdf6ff", 11); }
    stages.forEach(x => x.className = "bpstage");
    say.textContent = "Case: " + box3.outer.join(" × ") + " mm. Board assumed " + box3.settings.board_length + " × " + box3.settings.board_width + " mm, measure yours."
      + (box3.left_out.length ? "\nNot fitted: " + box3.left_out.map(t => t.split(":")[0]).join(", ") : "");
  }
  async function showCase(order) {
    leaveBody();
    box.querySelector("#bpcost").hidden = true; box.querySelector("#bpwokwi").hidden = true;
    if (data.busy) { say.textContent = "Wait until the design is finished."; return; }
    try { const made = await call("engineer", {do: order}); if (order !== "folder") { box3 = made; if (order === "case") began = performance.now(); } } catch { return; }
    caseBar.hidden = false; info.hidden = true;
  }
  const caseBar = box.querySelector("#bpcasebar");
  caseBar.querySelectorAll("button").forEach(b => b.onclick = () => showCase(b.dataset.do));
  function leaveCase() { box3 = null; caseBar.hidden = true; }
  box.querySelector("#bpcase").onclick = () => { if (box3) { leaveCase(); began = performance.now(); } else if (design) showCase("case"); };
  function stage(now, bad = -1) {
    stages.forEach((s, i) => s.className = "bpstage" + (i === bad ? " bad" : i < now || now === 3 ? " ok" : i === now ? " now" : ""));
  }

  async function check() {
    if (asking || data.busy || !design) return;
    asking = true;
    const asked = key;
    try { const res = await call("engineer", {do: "check"}); if (asked === key) found = res; } catch { /* Shown in the caption. */ }
    asking = false;
  }
  async function watch() {
    if (Date.now() - polled < 900) return;
    polled = Date.now();
    try { log = (await call("runlog")).output || ""; } catch { /* Next time. */ }
  }
  // Called on every refresh of the page.
  function update(state) {
    if (retest && !state.busy && retest === state.current) { retest = ""; setTimeout(test, 1500); }
    data = state;
    const raw = (state.files || {})["design.json"] || "";
    if (state.current !== project) unplug();
    if (raw !== key || state.current !== project) { leaveBench(); box.querySelector("#bpboard").hidden = true; box.querySelector("#bpdraw").hidden = true; box.querySelector("#bpwiring").hidden = true; leaveModel(); }
    if (state.current !== project) { project = state.current; log = ""; key = ""; design = null; found = null; info.hidden = true; box.querySelector("#bpwokwi").hidden = true; box.querySelector("#bpcost").hidden = true; tests.hidden = true; leaveCase(); leaveBody(); }
    if (raw !== key) { key = raw; design = raw ? read(raw) : null; found = null; began = performance.now(); if (design) place(design); }
    running = !!state.running;
    if (box.hidden) return;
    if (design && !found) check();
    if (design && (running || !log)) watch();
    else if (design && !/(Compiled\.|Uploaded\.|Failed\.)[^\n]*\s*$/.test(log)) watch();
  }
  function open() {
    leaveBench(); box.querySelector("#bpboard").hidden = true; box.querySelector("#bpdraw").hidden = true; box.querySelector("#bpwiring").hidden = true; leaveModel(); leaveBody(); leaveCase(); box.querySelector("#bpcost").hidden = true;
    box.hidden = false; began = performance.now(); log = ""; cancelAnimationFrame(frame); frame = requestAnimationFrame(draw); update(data.files ? data : state);
  }
  function close() { unplug(); leaveBench(); leaveModel(); box.hidden = true; info.hidden = true; box.querySelector("#bpwokwi").hidden = true; }

  canvas.onpointerdown = e => { held = {x: e.clientX, y: e.clientY, far: 0}; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = e => { if (!held) return; const dx = e.clientX - held.x, dy = e.clientY - held.y; held.far += Math.abs(dx) + Math.abs(dy);
    yaw += dx * .008; pitch = Math.max(.2, Math.min(1.45, pitch + dy * .006)); held.x = e.clientX; held.y = e.clientY; touched = performance.now(); };
  canvas.onpointerup = e => {
    if (held && held.far < 6) {
      const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, hit = hits.find(h => Math.hypot(h.x - x, h.y - y) < h.r);
      info.hidden = !hit;
      if (hit) { const p = hit.part, to = design.wires.filter(w => w.some(n => n.owner === p.id)).map(w => "• " + end(w[0]) + " → " + end(w[1]));
        info.textContent = [p.name + (p.value ? " (" + p.value + ")" : ""), "", ...to, "", ...(faults(p).length ? faults(p) : found ? ["No error for this part."] : [])].join("\n"); }
    }
    held = null;
  };
  canvas.onpointercancel = () => held = null;
  canvas.onwheel = e => { e.preventDefault(); zoom = Math.max(.5, Math.min(2.5, zoom * (e.deltaY < 0 ? 1.1 : .9))); };
  box.querySelector("#bpcompile").onclick = () => { if (design) { log = ""; engineer(false); } };
  // Prices the owner typed. MARS does not read the shops itself.
  const cost = box.querySelector("#bpcost");
  const make = (tag, props) => Object.assign(document.createElement(tag), props);
  function showPrices(made) {
    const at = cost.scrollTop;
    const lines = made.rows.map(row => {
      const price = make("input", {type: "number", min: "0", value: row.price ?? "", placeholder: "₹"});
      const pack = make("input", {type: "number", min: "1", value: row.pack ?? 1, title: "Pieces in one pack"});
      const shop = make("select", {}); shop.append(...["", ...made.shops].map(n => make("option", {value: n, textContent: n || "shop?"}))); shop.value = row.shop || "";
      const save = async () => { try { showPrices(await call("engineer", {do: "price_set", key: row.key, price: price.value, pack: pack.value, shop: shop.value})); } catch { /* Shown in the caption. */ } };
      price.onchange = pack.onchange = shop.onchange = save;
      const line = make("div", {className: "line"});
      line.append(make("span", {textContent: row.qty + " × " + row.name + (row.value ? " (" + row.value + ")" : "") + (row.have ? " · you have " + row.have : "") + (row.cost !== undefined ? " = ₹" + row.cost : "")}),
        price, make("small", {textContent: "for"}), pack, make("small", {textContent: "pc"}), shop,
        ...made.shops.map(n => make("button", {textContent: n[0], title: "Search " + n, onclick: () => call("engineer", {do: "price_search", key: row.key, shop: n})})));
      return line;
    });
    cost.replaceChildren(make("div", {textContent: "Press R (Robu), E (ElectronicsComp) or T (Thingbits) to search, then type the price and pack size."}), ...lines,
      make("div", {className: "sum", textContent: "Total: ₹" + made.total + (made.missing ? "  (" + made.missing + " item(s) without a price)" : "") + (made.budget && made.total > made.budget ? "\nOver your budget of ₹" + made.budget + "." : "") + "\nCheck whether GST and delivery are extra."}));
    cost.hidden = false; cost.scrollTop = at;
  }
  async function openPrices() {
    leaveBody();
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    leaveCase(); box.querySelector("#bpwokwi").hidden = true; info.hidden = true;
    try { showPrices(await call("engineer", {do: "prices"})); } catch { /* Shown in the caption. */ }
  }
  box.querySelector("#bpprices").onclick = () => { if (cost.hidden) openPrices(); else cost.hidden = true; };
  // A simulated Uno runs the compiled code with pretend inputs. The library is loaded only when needed.
  const tests = box.querySelector("#bptests");
  let testing = false;
  function simulator() {
    if (window.Sim) return Promise.resolve();
    return new Promise((done, fail) => document.head.append(Object.assign(document.createElement("script"), {src: "/sim.js", onload: done, onerror: fail})));
  }
  const show = (words, kind) => { const line = document.createElement("div"); line.textContent = words; line.className = kind || ""; tests.append(line); tests.hidden = false; };
  async function test() {
    if (testing || !design) return;
    if (data.busy) { say.textContent = "Wait until I finish."; return; }
    testing = true; tested = key; info.hidden = true; leaveBody(); const mine = project;
    try {
      const made = await call("engineer", {do: "test_data"});
      tests.replaceChildren(); show("Running the code on a simulated Uno…");
      await simulator();
      const out = await Sim.run(made.hex, made.checks, () => new Promise(go => setTimeout(go)));
      if (mine !== project) return;
      tests.replaceChildren(); show("Simulated Uno test");
      out.results.forEach(r => { show((r.ok ? "✓ " : "✗ ") + r.name, r.ok ? "ok" : "bad"); r.wrong.forEach(w => show("    " + w, "bad")); });
      if (out.serial) show("Board printed: " + out.serial);
      const after = await call("engineer", {do: "test_result", results: out.results});
      if (after.passed) show("All passed. " + after.message + "\nMotors, sensors and power are not tested.", "ok");
      else if (after.fixing) { show("Sending the failure to the AI to fix. It will test again."); retest = mine; }
      else show("Not passed. Fix the code or wiring, compile, then press Test.", "bad");
    } catch (error) { if (tests.hidden) say.textContent = "Compile first, then press Test. (Uno only.)"; else show("The test could not run: " + (error?.message || "see the message above"), "bad"); }
    finally { testing = false; }
  }
  // The body: plates, wheels and every part where it will be fixed, with the assembly steps.
  const build = box.querySelector("#bpbuild");
  let shell = null, step = -1;
  function leaveBody() { shell = null; step = -1; build.hidden = true; began = performance.now(); }
  function drawBody(now) {
    const b = shell, s = 2.3, at = (x, y, z) => [x * s, (z + 12) * s, y * s];
    const loop = (points, z, colour, width) => line([...points, points[0]].map(([x, y]) => at(x, y, z)), colour, width, 8);
    const ring = (x, y, z, r, colour) => loop(Array.from({length: 20}, (_, i) => [x + Math.cos(i / 20 * 6.2832) * r, y + Math.sin(i / 20 * 6.2832) * r]), z, colour, 1);
    for (let v = -150; v <= 150; v += 30) { line([at(v, -150, -b.floor), at(v, 150, -b.floor)], "#12506444", 1); line([at(-150, v, -b.floor), at(150, v, -b.floor)], "#12506444", 1); }
    const lit = step >= 0 ? b.steps[step].ids : [];
    const box_ = item => { const picked = lit.includes(item.id), colour = picked ? "#ffd166" : item.under ? "#c58bff" : "#4dff9e";
      solid(at(item.x, item.y, item.z), item.w * s, item.h * s, item.d * s, colour, 1);
      if (step < 0 || picked) label(at(item.x, item.y, item.z + (item.under ? -4 : item.h + 6)), item.name, colour, picked ? 14 : 11); };
    b.items.filter(i => i.under).forEach(box_);
    for (const [x, y] of b.wheels) for (const side of [-b.wheel[1] / 2, b.wheel[1] / 2])
      line(Array.from({length: 33}, (_, i) => at(x + Math.cos(i / 32 * 6.2832) * b.wheel[0] / 2, y + side, -10 + Math.sin(i / 32 * 6.2832) * b.wheel[0] / 2)), "#c9d6df", 1.6, 6);
    const rise = (1 - ease((now - began) / 900)) * 40;
    for (let level = 0; level < b.layers; level++) {
      const z = level * (b.gap + b.thick);
      loop(b.outlines[level], z, "#2bd8ff", 1.2); loop(b.outlines[level], z + b.thick, "#2bd8ff", 2);
      for (const [x, y, k] of b.holes) if (k === level) ring(x, y, z + b.thick, 1.7, "#fff");
      for (const [x, y, w, d, k] of b.slots) if (k === level) loop([[x - w / 2, y - d / 2], [x + w / 2, y - d / 2], [x + w / 2, y + d / 2], [x - w / 2, y + d / 2]], z + b.thick, "#9ac", 1);
      b.items.filter(i => !i.under && i.deck === level).forEach(item => box_({...item, z: item.z + rise}));
    }
    stages.forEach(x => x.className = "bpstage");
    say.textContent = "Body: " + b.length + " × " + b.width + " mm, " + b.shape + ". About " + b.budget.grams + " g built"
      + (b.budget.minutes ? ", " + b.budget.minutes + " min on the battery" : "") + " (estimates)." + (b.warnings.length ? "\n" + b.warnings[0] : "");
  }
  function panel(note) {
    const b = shell, press = (words, run) => Object.assign(document.createElement("button"), {textContent: words, onclick: run});
    const row = (...items) => { const r = document.createElement("div"); r.append(...items); return r; };
    const turn = n => { step = Math.max(-1, Math.min(b.steps.length - 1, step + n)); panel(note); };
    const words = Object.assign(document.createElement("div"), {className: "step",
      textContent: step < 0 ? "Press Next to assemble it step by step." : "Step " + (step + 1) + " of " + b.steps.length + ": " + b.steps[step].text});
    build.replaceChildren(
      row(...["rounded", "rectangle", "round", "octagon"].map(n => press(n, () => showBody("body_" + n)))),
      row(press("Longer", () => showBody("body_longer")), press("Shorter", () => showBody("body_shorter")), press("Wider", () => showBody("body_wider")), press("Narrower", () => showBody("body_narrower"))),
      row(press("1 layer", () => showBody("body_one")), press("2 layers", () => showBody("body_two"))),
      row(press("Back", () => turn(-1)), press("Next", () => turn(1))), words,
      row(press("Open print files", () => showBody("body_folder")), press("Print time", () => { words.textContent = "Slicing…"; showBody("body_slice"); })),
      Object.assign(document.createElement("div"), {textContent: note || "At most " + b.plastic + " g of plastic. Files are in shop/print."}));
    build.hidden = false;
  }
  async function showBody(order = "body") {
    if (data.busy) { say.textContent = "Wait until the design is finished."; return; }
    if (!design) { say.textContent = "Make a design first."; return; }
    cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true; leaveCase();
    let made;
    try { made = await call("engineer", {do: order}); } catch { return; }
    if (made.install) {
      if (await dialog("The body needs manifold3d, a small free 3D tool. Put the install command in the terminal? You press Enter, then press Body again.")) { close(); suggest(made.install); }
      return;
    }
    if (!shell) began = performance.now();
    shell = made; if (order !== "body_slice") step = -1;
    panel(made.slice);
  }
  box.querySelector("#bpbody").onclick = () => { if (shell) leaveBody(); else showBody(); };
  // A board that plugs onto the Uno, and where the current goes.
  const plate = box.querySelector("#bpboard");
  async function showBoard(order = "pcb") {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    const mine = project;
    say.textContent = "Laying out the board…";
    let made;
    try { made = await call("engineer", {do: order}); } catch { return; }
    if (mine !== project) return;
    leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
    const side = make("div", {className: "side"});
    const add = (words, kind) => side.append(make("div", {textContent: words, className: kind || ""}));
    add("POWER CHECK (calculated)");
    made.power.forEach(([level, words]) => add((level === "ok" ? "✓ " : "! ") + words, level === "ok" ? "" : "warn"));
    if (made.svg) {
      add("\nCIRCUIT BOARD " + made.width + " × " + made.height + " mm, plugs onto the Uno.\nRed copper is on top, blue underneath.");
      if (made.direct.length) add("\nWire these directly, not through the board:\n• " + made.direct.join("\n• "), "warn");
      add("\nOpen the folder, read order.md, and upload gerbers.zip to a board maker. Check their preview before paying.");
      side.append(make("button", {textContent: "Open board files", onclick: () => call("engineer", {do: "pcb_folder"})}));
      plate.replaceChildren(make("img", {alt: "The circuit board", src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(made.svg)}), side);
    } else { add("\nNo circuit board: " + made.why, "warn"); plate.replaceChildren(side); }
    plate.hidden = false; plate.style.top = below() + "px";
  }
  // The technical drawing: views, labels, sizes and title box on one sheet.
  const paper = box.querySelector("#bpdraw");
  async function showSheet() {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    const mine = project;
    say.textContent = "Drawing the sheet…";
    let made;
    try { made = await call("engineer", {do: "sheet"}); } catch { return; }
    if (mine !== project) return;
    leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
    if (!made.svg) { say.textContent = "The sheet needs the free 3D tool: " + made.install; return; }
    const picture = make("img", {alt: "The blueprint sheet", src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(made.svg)});
    const bar = make("div", {className: "bar"});
    bar.append(make("button", {textContent: "Zoom", onclick: () => picture.classList.toggle("big")}),
      make("button", {textContent: "Print / Save PDF", onclick: () => call("engineer", {do: "sheet_print"})}),
      make("button", {textContent: "Open folder", onclick: () => call("engineer", {do: "sheet_folder"})}));
    paper.replaceChildren(bar, picture);
    paper.hidden = false; paper.style.top = below() + "px";
    say.textContent = "Sheet saved in shop/blueprint.";
  }
  box.querySelector("#bpsheet").onclick = () => { if (paper.hidden) showSheet(); else paper.hidden = true; };
  // The same drawing in 3D, to turn, zoom and pull apart.
  function leaveModel() { if (window.Sheet3D) Sheet3D.close(); }
  async function showModel() {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    const mine = project;
    say.textContent = "Building the 3D sheet…";
    let made;
    try { made = await call("engineer", {do: "sheet3d"}); } catch { return; }
    if (!made.parts) { say.textContent = "The 3D sheet needs the free 3D tool: " + made.install; return; }
    try {
      if (!window.Sheet3D) await new Promise((done, fail) => document.head.append(Object.assign(document.createElement("script"), {src: "/sheet3d.js", onload: done, onerror: fail})));
      if (mine !== project || box.hidden) return;
      leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
      Sheet3D.open(box, made);
      box.querySelector("#sheet3d").style.top = below() + "px";
      say.textContent = "";
    } catch (error) { leaveModel(); say.textContent = "The 3D view could not start: " + (error?.message || "sheet3d.js did not load"); }
  }
  box.querySelector("#bpsheet3d").onclick = () => { if (box.querySelector("#sheet3d")) leaveModel(); else showModel(); };
  // Every wire from pin to pin. A click lights one up.
  const loom = box.querySelector("#bpwiring");
  async function showWires() {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    const mine = project;
    let made;
    try { made = await call("engineer", {do: "wiring"}); } catch { return; }
    if (mine !== project) return;
    leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
    // The server escapes every name in the drawing, and an XML parse runs no scripts.
    const picture = document.importNode(new DOMParser().parseFromString(made.svg, "image/svg+xml").documentElement, true);
    let at = 0;  // The wire being followed; 0 shows all of them.
    const now = make("span", {});
    function follow(number) {
      at = number;
      picture.classList.toggle("picking", !!at);
      picture.querySelectorAll(".wire").forEach(w => w.classList.toggle("on", +w.dataset.w === at));
      now.textContent = at ? made.wires[at - 1] : "Click a wire, or press Next to wire it one by one.";
    }
    picture.addEventListener("click", e => { const wire = e.target.closest(".wire"); follow(wire && +wire.dataset.w !== at ? +wire.dataset.w : 0); });
    const bar = make("div", {className: "bar"});
    bar.append(make("button", {textContent: "Back", onclick: () => follow(Math.max(at - 1, 0))}),
      make("button", {textContent: "Next", onclick: () => follow(Math.min(at + 1, made.wires.length))}),
      make("button", {textContent: "Print / Save PDF", onclick: () => call("engineer", {do: "wiring_print"})}),
      make("button", {textContent: "Open folder", onclick: () => call("engineer", {do: "wiring_folder"})}), now);
    follow(0);
    loom.replaceChildren(bar, picture);
    loom.hidden = false; loom.style.top = below() + "px";
    say.textContent = "";
  }
  box.querySelector("#bpwires").onclick = () => { if (loom.hidden) showWires(); else loom.hidden = true; };
  // The top row of buttons wraps in a narrow window, so views start under however tall it is.
  const below = () => box.querySelector("#bptop").offsetTop + box.querySelector("#bptop").offsetHeight + 8;
  box.querySelector("#bppcb").onclick = () => { if (plate.hidden) showBoard(); else plate.hidden = true; };
  // Tuning a real board over USB. Its code lists its own settings, so any tunable sketch works.
  const usb = box.querySelector("#bpusb");
  let linked = 0;  // A number for the current connection; 0 when there is none.
  const tune = order => call("engineer", {do: "tune", ...order});
  async function writeValues(values) {
    try {
      const made = await call("engineer", {do: "tune_write", values});
      return made.changed ? made.changed + " value(s) written into your code. Press Compile, then Upload to put them on the board." : "Your code already has these values.";
    } catch { return "I could not write them. Wait until I finish, then try again."; }
  }
  function unplug() {
    if (linked) tune({action: "close"}).catch(() => {});
    linked = 0; usb.hidden = true;
  }
  async function plugIn() {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    if (((data.files || {})["src/main.cpp"] || "").includes("@p ") && !await dialog("Tuning talks to your Uno over USB and restarts it. Lift the wheels off the ground first. Connect?")) return;
    let made;
    try { made = await tune({action: "open"}); } catch { return; }
    if (made.needs === "line") {
      if (await dialog("This code has no tuning yet. Replace it with the tunable line follower code? Your old code is kept as a saved version.")) {
        try { await call("engineer", {do: "tune_add"}); await dialog("Added. Press Compile, then Upload, then Tune."); } catch { /* Shown in the caption. */ }
      }
      return;
    }
    if (made.needs) { await dialog('This code has no tuning settings. Ask me: "upgrade this project so I can tune it over USB".'); return; }
    leaveBench(); leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
    const mine = linked = Date.now(), values = {}, rows = make("div", {}), live = make("div", {textContent: "Waiting for the board…"}), note = make("div", {});
    const order = line => tune({action: "send", line}).catch(() => {});
    const press = (words, run) => make("button", {textContent: words, onclick: run});
        const bar = make("div", {className: "row"});
    bar.append(press("Stop motors", () => order("set run 0")), press("Run motors", () => order("set run 1")),
        press("Save on board", () => order("save")), press("Write into my code", async () => { note.textContent = await writeValues(values); }),
        press("Defaults", async () => { await order("reset"); unplug(); say.textContent = "Saved values cleared. Press Tune again."; }), press("Disconnect", unplug));
    usb.replaceChildren(make("b", {textContent: "TUNE · " + made.port}), live, rows, bar,
      note, make("small", {textContent: "Save on board keeps the values after you unplug. Then test it on the floor."}));
    usb.hidden = false; usb.style.top = below() + "px";
    const sliders = {};
    let asked = 0, quiet = 0;
    while (linked === mine) {
      await new Promise(go => setTimeout(go, 400));
      if (linked !== mine) break;
      let got;
      try { got = (await tune({action: "poll"})).lines || []; } catch { note.textContent = "Disconnected."; linked = 0; break; }
      for (const text of got) {
        const [word, name, value, low, high] = text.split(" ");
        if (word === "@p") {
          if (name === "run") continue;
          values[name] = +value;
          if (!sliders[name]) {
            const words = make("span", {}), slide = make("input", {type: "range", min: low, max: high});
            slide.oninput = () => { words.textContent = name + ": " + slide.value; };
            slide.onchange = () => order("set " + name + " " + slide.value);
            rows.append(words, slide); sliders[name] = {words, slide};
          }
          sliders[name].slide.value = value; sliders[name].words.textContent = name + ": " + value;
        } else if (word === "@v") live.textContent = "Sensors: " + text.slice(3).replace("left", "left =").replace("right", "right =") + "   (1 = sees black)";
        else if (word === "@saved") note.textContent = "Saved on the board.";
      }
      // The board takes a moment to restart, so ask until it answers.
      if (!Object.keys(sliders).length && Date.now() - asked > 1500) { asked = Date.now(); order("list"); if (++quiet === 6) note.textContent = "No answer. Compile and Upload this code first, then press Tune again."; }
    }
  }
  box.querySelector("#bptune").onclick = () => { if (linked) unplug(); else plugIn(); };
  // The 3D bench is a large library, so it is loaded only when asked for.
  function leaveBench() { if (window.Bench) Bench.close(); }
  async function showBench() {
    if (data.busy || !design) { say.textContent = data.busy ? "Wait until the design is finished." : "Make a design first."; return; }
    const mine = project;
    let made;
    try { made = await call("engineer", {do: "bench_data"}); } catch { say.textContent = "Press Compile first, then 3D test. (Uno only.)"; return; }
    try {
      if (!window.Bench) await new Promise((done, fail) => document.head.append(Object.assign(document.createElement("script"), {src: "/bench.js", onload: done, onerror: fail})));
      if (mine !== project || box.hidden) return;
      leaveBody(); leaveCase(); cost.hidden = true; sim.hidden = true; tests.hidden = true; info.hidden = true;
      made.write = writeValues;
      Bench.open(box, made);
      box.querySelector("#bench").style.top = below() + "px";
    } catch (error) { leaveBench(); say.textContent = "The 3D view could not start: " + (error?.message || "bench.js did not load"); }
  }
  box.querySelector("#bpbench").onclick = () => { if (box.querySelector("#bench")) leaveBench(); else showBench(); };
  // Another button on the top row leaves the bench.
  box.querySelector("#bptop").addEventListener("click", e => { if (e.target.tagName !== "BUTTON") return; if (e.target.id !== "bpbench") leaveBench(); if (e.target.id !== "bppcb") plate.hidden = true; if (e.target.id !== "bpsheet") paper.hidden = true; if (e.target.id !== "bpwires") loom.hidden = true; if (e.target.id !== "bpsheet3d") leaveModel(); if (e.target.id !== "bptune") unplug(); }, true);
  let retest = "", tested = "";
  box.querySelector("#bptest").onclick = () => { if (tests.hidden) test(); else tests.hidden = true; };
  box.querySelector("#bpserial").onclick = async () => {
    try { await call("engineer", {do: "serial"}); close(); showView("log"); log = "Listening…"; watchRun(); } catch { /* Shown in the caption. */ }
  };
  box.querySelector("#bpbackup").onclick = async () => {
    try {
      let made = await call("engineer", {do: "backup"});
      if (made.needs_remote) {
        if (await dialog(made.message + "\n\nTo back up to GitHub: make an empty PRIVATE repository on github.com, then I put a command in the terminal. Type your name and repository in it, press Enter, and press Back up again.")) { close(); suggest(made.needs_remote); }
        return;
      }
      if (await dialog(made.message + "\n\nSend this project to " + made.remote + "?")) { say.textContent = "Sending to GitHub…"; made = await call("engineer", {do: "backup", confirmed: true}); }
      await dialog(made.message);
    } catch { /* Shown in the caption. */ }
  };
  // The simulator is a website: open it, then paste the wiring and the code.
  const sim = box.querySelector("#bpwokwi");
  async function copy(button, words) {
    try { await navigator.clipboard.writeText(words); button.textContent = "Copied ✓"; }
    catch { const area = document.createElement("textarea"); area.value = words; sim.append(area); area.select(); button.textContent = "Press Ctrl+C"; }
  }
  box.querySelector("#bpsim").onclick = async () => {
    if (!design || !sim.hidden) { sim.hidden = true; return; }
    let made;
    try { if (data.busy) throw 0; made = await call("engineer", {do: "wokwi"}); } catch { say.textContent = "Wait until the design is finished."; return; }
    const note = words => Object.assign(document.createElement("div"), {textContent: words});
    const press = (label, act) => { const b = document.createElement("button"); b.textContent = label; b.onclick = () => act(b); return b; };
    sim.replaceChildren(note(made.errors.length ? "This design failed the safety check. Simulate only; do not build it." : "Try it in Wokwi (free projects are public)."),
      press("1. Open Wokwi", () => call("engineer", {do: "wokwi_open"})),
      press("2. Copy code → paste in sketch.ino", b => copy(b, made.code)),
      press("3. Copy wiring → paste in diagram.json", b => copy(b, made.diagram)),
      ...(made.libraries ? [press("4. Copy library → new file libraries.txt", b => copy(b, made.libraries))] : []),
      note("Then press Wokwi's green ▶ button." + (made.skipped.length ? "\n\nNot in the simulation:\n• " + made.skipped.join("\n• ") : "")));
    sim.hidden = false;
  };
  box.querySelector("#bpreplay").onclick = () => { began = performance.now(); info.hidden = true; };
  box.querySelector("#bpclose").onclick = close;
  addEventListener("keydown", e => { if (e.key === "Escape" && !box.hidden) { e.stopImmediatePropagation(); close(); } }, true);
  return {open, close, update, showBody: () => { open(); setTimeout(showBody, 300); }, order: what => { open(); setTimeout(() => box.querySelector("#bp" + what).click(), 400); }, showPrices: () => { open(); setTimeout(openPrices, 300); }, showCase: () => { open(); setTimeout(() => showCase("case"), 300); }};
})();
