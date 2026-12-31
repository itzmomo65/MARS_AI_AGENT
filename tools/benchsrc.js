// The 3D test bench: the compiled code runs on a simulated Uno and moves virtual parts.
import * as THREE from "three";
import {OrbitControls} from "three/examples/jsm/controls/OrbitControls.js";
import {Machine} from "./machine.js";
import {World, LINE, ROOM} from "./world.js";

const STEP = 4;  // milliseconds of board time per step
const CSS = `#bench{position:absolute;inset:44px 0 0 0;background:#02070b;z-index:5}#bench canvas{display:block;width:100%;height:100%}
#benchside{position:absolute;right:12px;top:8px;width:270px;max-height:calc(100% - 24px);overflow-x:hidden;overflow-y:auto;box-sizing:border-box;background:#04131cf2;border:1px solid #1f6f8b;border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px}
#benchside .row{display:flex;gap:6px;flex-wrap:wrap;align-items:center}#benchside button{padding:3px 9px}#benchside button.on{border-color:#4ff;box-shadow:0 0 8px #4ff8}
#benchside input[type=range]{width:100%;margin:0;flex:none}#benchside .tuning{display:flex;flex-direction:column;gap:4px}#benchside>*{flex:none}#benchside .out{white-space:pre-wrap}#benchsay{position:absolute;left:14px;right:300px;bottom:10px;text-align:center;font-size:15px;text-shadow:0 0 8px #000;pointer-events:none}`;

const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const mat = (colour, extra = {}) => new THREE.MeshStandardMaterial({color: colour, roughness: .6, ...extra});
const box = (w, h, d, material) => new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material);
const tube = (r, h, material, sides = 32) => new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, sides), material);
function label(text, size = 26) {
  const c = document.createElement("canvas"), pen = c.getContext("2d"); c.width = 512; c.height = 64;
  pen.font = "34px system-ui,sans-serif"; pen.textAlign = "center"; pen.fillStyle = "#cdf6ff"; pen.shadowColor = "#000"; pen.shadowBlur = 6; pen.fillText(text, 256, 42);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({map: new THREE.CanvasTexture(c), depthTest: false}));
  sprite.scale.set(size * 8, size, 1); return sprite;
}

let live = null;
const TRIES = [[170, 0, 0, 1], [210, 0, 0, 1], [130, 0, 0, 1], [130, -170, 350, 1], [170, -170, 300, 1], [210, -120, 150, 1], [150, -150, 300, 1], [170, -120, 150, 1], [110, -150, 350, 1]];
const TRACK_NAMES = {oval: "Oval", eight: "Figure 8", sharp: "Sharp turns"};

// Runs the real code with several settings on every track, as fast as the computer can.
async function find(hex, desc, wheels, say, stop) {
  const motors = desc.parts.filter(p => p.kind === "motor"), eyes = desc.parts.filter(p => p.kind === "ir");
  const pins = motors.flatMap(m => [m.en, m.a, m.b]).filter(Boolean);
  let best = null;
  for (const [n, [speed, turn, hold, cross]] of TRIES.entries()) {
    const values = {speed, turn, hold, cross}, results = [];
    let score = 0;
    for (const track of Object.keys(TRACK_NAMES)) {
      say("Trying " + (n + 1) + " of " + TRIES.length + ": " + TRACK_NAMES[track] + "…" + (best ? "\nBest so far:\n" + best.words : ""));
      const board = new Machine(hex), world = new World(desc, track); world.speed = wheels;
      board.run(5, []); board.send(Object.entries(values).map(([k, v]) => "set " + k + " " + v + "\n").join("")); board.run(20, []);
      let far = 0, count = 0;
      while (world.time < 24 && !world.gone && !world.laps && world.stopped < 1.5) {
        eyes.forEach(e => board.set(e.pin, world.onLine(e.index) ? 1 : 0));
        const duty = board.run(STEP, pins);
        world.step(STEP / 1000, motors.map(m => (m.en ? duty[m.en] : 1) * ((duty[m.a] ?? 0) - (duty[m.b] ?? 0)) * m.sign));
        far = Math.max(far, world.travelled);
        if (++count % 100 === 0) { await new Promise(go => setTimeout(go)); if (stop()) return null; }
      }
      const share = Math.min(99, Math.round(far / world.line.length * 100));
      score += world.laps ? 130 - world.lap - 5 * world.offCount : share;
      results.push(TRACK_NAMES[track] + ": " + (world.laps ? "lap in " + world.lap.toFixed(1) + " s" : "reached " + share + "%"));
    }
    if (!best || score > best.score) best = {score, values, words: "speed " + speed + ", turn " + turn + ", hold " + hold + ", cross " + cross + "\n" + results.join("\n")};
  }
  return best;
}

export function close() {
  if (!live) return;
  cancelAnimationFrame(live.frame); live.watch.disconnect(); live.controls.dispose(); live.renderer.dispose(); live.root.remove(); live = null;
}

export function open(parent, data) {
  close();
  if (!document.getElementById("benchcss")) document.head.append(make("style", {id: "benchcss", textContent: CSS}));
  const desc = data.bench, root = make("div", {id: "bench"}), side = make("div", {id: "benchside"}), say = make("div", {id: "benchsay"});
  const renderer = new THREE.WebGLRenderer({antialias: true});  // Throws when the window has no 3D support.
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  root.append(renderer.domElement, side, say); parent.append(root);
  const scene = new THREE.Scene(); scene.background = new THREE.Color("#04121b");
  const camera = new THREE.PerspectiveCamera(45, 1, 5, 20000), controls = new OrbitControls(camera, renderer.domElement);
  scene.add(new THREE.HemisphereLight("#dff6ff", "#203040", 2.2));
  const sun = new THREE.DirectionalLight("#ffffff", 1.4); sun.position.set(400, 900, 300); scene.add(sun);
  const state = live = {root, renderer, controls, frame: 0, running: true, view: "3d", angles: {}, rates: {}, duty: {}, inputs: {}, last: 0, behind: 0, speed: 1, clock: 0};

  // Floor co-ordinates: the world's x, y become x, -z.
  const at = (x, y, h = 0) => new THREE.Vector3(x, h, -y);
  const floor = new THREE.Group(); scene.add(floor);
  const rig = new THREE.Group(); scene.add(rig);  // The robot, or the bench with its parts.
  const moving = [];  // Things that change with the pins.
  const world = desc.robot ? new World(desc, "oval") : null, drives = desc.kind !== "table";
  const motors = desc.parts.filter(p => p.kind === "motor"), eyes = desc.parts.filter(p => p.kind === "ir");

  function ribbon(points) {
    const flat = [], n = points.length;
    for (let i = 0; i <= n; i++) {
      const [x, y] = points[i % n], [ax, ay] = points[(i + n - 1) % n], [bx, by] = points[(i + 1) % n];
      const dx = bx - ax, dy = by - ay, len = Math.hypot(dx, dy) || 1, ox = -dy / len * LINE / 2, oy = dx / len * LINE / 2;
      flat.push(x + ox, 1, -(y + oy), x - ox, 1, -(y - oy));
    }
    const index = [];
    for (let i = 0; i < n; i++) index.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2);
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(flat, 3)); g.setIndex(index);
    return new THREE.Mesh(g, new THREE.MeshBasicMaterial({color: "#05070a", side: THREE.DoubleSide}));
  }
  function ground() {
    floor.clear();
    if (desc.kind === "track") {
      const paper = box(1900, 4, 1200, mat("#e8edf0")); paper.position.y = -2.5; floor.add(paper, ribbon(world.line));
    } else if (desc.kind === "room") {
      const base = box(ROOM.w, 4, ROOM.h, mat("#31424d")); base.position.y = -2.5; floor.add(base);
      for (const [x, y, w, d] of [...ROOM.blocks, [0, ROOM.h / 2, ROOM.w, 20], [0, -ROOM.h / 2, ROOM.w, 20], [ROOM.w / 2, 0, 20, ROOM.h], [-ROOM.w / 2, 0, 20, ROOM.h]]) {
        const wall = box(w, 140, d, mat("#4b7f9a")); wall.position.copy(at(x, y, 70)); floor.add(wall);
      }
    } else {
      const table = box(900, 8, 600, mat("#14303d")); table.position.y = -5; floor.add(table, new THREE.GridHelper(900, 18, "#1f6f8b", "#123848"));
    }
  }

  // One 3D object for a virtual part, and how it follows the pins.
  function partShape(p) {
    const g = new THREE.Group();
    if (p.kind === "led" || p.kind === "relay") {
      const glass = mat(p.kind === "led" ? "#7a1020" : "#1c4a8a", {emissive: p.kind === "led" ? "#ff1f45" : "#35a0ff", emissiveIntensity: 0});
      const body = p.kind === "led" ? new THREE.Mesh(new THREE.SphereGeometry(16, 24, 16), glass) : box(46, 30, 30, glass);
      body.position.y = 30; const lamp = new THREE.PointLight(p.kind === "led" ? "#ff1f45" : "#35a0ff", 0, 260, 1.5); lamp.position.y = 34; g.add(body, lamp);
      moving.push(() => { const d = p.on === 0 ? 1 - (state.duty[p.pin] ?? 0) : state.duty[p.pin] ?? 0; glass.emissiveIntensity = d * 2.5; lamp.intensity = d * 300; });
    } else if (p.kind === "buzzer") {
      const can = tube(18, 22, mat("#15191d")), wave = new THREE.Mesh(new THREE.TorusGeometry(26, 1.5, 8, 40), mat("#ffd166", {emissive: "#ffd166"}));
      can.position.y = 14; wave.rotation.x = Math.PI / 2; wave.position.y = 30; g.add(can, wave);
      moving.push(() => { wave.visible = (state.duty[p.pin] ?? 0) > .02; wave.scale.setScalar(1 + (state.clock * 4 % 1) * .8); });
    } else if (p.kind === "servo") {
      const body = box(46, 44, 24, mat("#2251c9")), arm = new THREE.Group(), blade = box(56, 6, 10, mat("#f4f6f8"));
      body.position.y = 24; blade.position.x = 24; arm.position.y = 50; arm.add(blade); g.add(body, arm);
      moving.push(() => arm.rotation.y = -(state.angles[p.pin] ?? 90) * Math.PI / 180);
    } else if (p.kind === "motor") {
      const can = box(70, 26, 24, mat("#e0b020")), wheel = tube(30, 14, mat("#20262c"), 12), mark = box(48, 6, 16, mat("#f4f6f8"));
      can.position.y = 16; wheel.rotation.x = Math.PI / 2; wheel.position.set(0, 30, 24); mark.position.set(0, 30, 24); g.add(can, wheel, mark);
      moving.push(dt => { const v = power(p) * dt * 8; mark.rotation.z -= v; });
    } else {
      const tone = {button: "#c0392b", pot: "#6c7a89", ir: "#159957", sonar: "#1f6fb2", pir: "#e8e8e8"}[p.kind] || "#555";
      const base = box(50, 14, 34, mat("#0c3b2e")), head = p.kind === "pir" ? new THREE.Mesh(new THREE.SphereGeometry(16, 20, 12), mat(tone))
        : p.kind === "pot" ? tube(12, 22, mat(tone)) : box(22, 14, 22, mat(tone));
      base.position.y = 8; head.position.y = 24; g.add(base, head);
      if (p.kind === "button") moving.push(() => head.position.y = state.inputs[p.id] ? 17 : 24);
      if (p.kind === "pot") moving.push(() => head.rotation.y = -(state.inputs[p.id] || 0) / 1023 * 4.7);
      if (p.kind === "sonar") for (const z of [-9, 9]) { const eye = tube(7, 10, mat("#c9d6df")); eye.rotation.z = Math.PI / 2; eye.position.set(16, 24, z); g.add(eye); }
    }
    return g;
  }
  const power = m => (m.en ? state.duty[m.en] ?? 0 : 1) * ((state.duty[m.a] ?? 0) - (state.duty[m.b] ?? 0)) * m.sign;

  function robot() {
    const r = desc.robot, lift = r.wheel[0] / 2, plate = 3, deck = r.floor;  // plate height above the floor
    const shape = new THREE.Shape(r.outline.map(([x, y]) => new THREE.Vector2(x - r.axle, y)));
    const top = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, {depth: plate, bevelEnabled: false}), mat("#2bd8ff", {transparent: true, opacity: .75}));
    top.rotation.x = -Math.PI / 2; top.position.y = deck; rig.add(top);
    for (const i of r.items) {
      if (i.lib === "caster") { const ball = new THREE.Mesh(new THREE.SphereGeometry(11, 16, 12), mat("#c9d6df", {metalness: .7})); ball.position.set(i.x - r.axle, 11, -i.y); rig.add(ball); continue; }
      const colour = i.lib.startsWith("battery") ? "#222a33" : i.lib === "uno" ? "#10807a" : i.lib === "l298n" ? "#a3262f" : i.lib.includes("motor") ? "#e0b020" : "#1d8f55";
      const block = box(i.w, i.h, i.d, mat(colour)); block.position.set(i.x - r.axle, deck + i.z + i.h / 2, -i.y); rig.add(block);
    }
    [1, -1].forEach((s, n) => {
      const wheel = new THREE.Group(), tyre = tube(lift, r.wheel[1], mat("#171b1f")), hub = box(lift * 1.3, r.wheel[1] + 2, 8, mat("#f0c419"));
      wheel.add(tyre, hub); wheel.rotation.x = Math.PI / 2;
      const holder = new THREE.Group(); holder.position.set(0, lift, -s * r.track / 2); holder.add(wheel); rig.add(holder);
      moving.push(dt => wheel.rotation.y -= (world.wheels[n] / lift) * dt);
    });
    r.eyes.forEach(([x, y], n) => {
      const glow = mat("#203030", {emissive: "#39ff9e", emissiveIntensity: 0}), dot = new THREE.Mesh(new THREE.SphereGeometry(6, 16, 10), glow);
      dot.position.set(x - r.axle, deck + plate + 8, -y); rig.add(dot);
      moving.push(() => glow.emissiveIntensity = world.onLine(n) && desc.kind === "track" ? 2 : 0);
    });
    const name = label("front →", 22); name.position.set(r.front - r.axle + 40, deck + 40, 0); rig.add(name);
  }
  function table() {
    const uno = box(137, 14, 107, mat("#10807a")); uno.position.set(0, 9, 150); rig.add(uno);
    const tag = label("Arduino Uno"); tag.position.set(0, 46, 150); rig.add(tag);
    const across = Math.max(1, Math.min(4, desc.parts.length));
    desc.parts.forEach((p, i) => {
      const x = (i % across - (across - 1) / 2) * 200, z = -150 + Math.floor(i / across) * 130, g = partShape(p), name = label(p.name + " · " + (p.pin || p.trig || p.a || ""), 22);
      g.position.set(x, 0, z); name.position.set(x, 82, z); rig.add(g, name);
      const wire = new THREE.QuadraticBezierCurve3(new THREE.Vector3(x, 8, z), new THREE.Vector3(x / 2, 110, (z + 150) / 2), new THREE.Vector3(x * .15, 16, 120));
      rig.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(wire.getPoints(24)), new THREE.LineBasicMaterial({color: "#39f0d0"})));
    });
  }

  let board;
  function start() {
    board = new Machine(data.hex); board.hear = heard;
    for (const p of desc.parts) {
      if (p.kind === "button") board.set(p.pin, state.inputs[p.id] ? p.press : 1 - p.press);
      if (p.kind === "pir") board.set(p.pin, state.inputs[p.id] ? 1 : 0);
      if (p.kind === "pot") board.set(p.pin, state.inputs[p.id] ?? 512);
      if (p.kind === "ir" && desc.kind !== "track") board.set(p.pin, state.inputs[p.id] ? 1 : 0);
      if (p.kind === "servo") board.servo(p.pin, a => state.angles[p.pin] = a);
      if (p.kind === "sonar") board.sonar(p.trig, p.echo, () => desc.kind === "room" ? world.distance() : state.inputs[p.id] ?? 100);
    }
    state.duty = {}; state.angles = {}; state.behind = 0; state.clock = 0; world?.reset();
    board.run(5, []); board.send(Object.entries(state.values).map(([n, v]) => "set " + n + " " + v + "\n").join("") + "list\n");
  }
  const pins = [...new Set(desc.parts.flatMap(p => p.kind === "motor" ? [p.en, p.a, p.b] : ["led", "buzzer", "relay"].includes(p.kind) ? [p.pin] : []).filter(Boolean))];
  function step() {
    if (desc.kind === "track") eyes.forEach(e => board.set(e.pin, world.onLine(e.index) ? 1 : 0));
    state.duty = board.run(STEP, pins); state.clock += STEP / 1000;
    if (drives) world.step(STEP / 1000, [0, 1].map(n => motors[n] ? power(motors[n]) : 0));
  }

  // Controls
  const stats = make("div", {className: "out"}), play = make("button", {textContent: "Pause", onclick: () => { state.running = !state.running; play.textContent = state.running ? "Pause" : "Run"; }});
  const choose = (names, current, act) => { const row = make("div", {className: "row"});
    for (const [value, words] of names) row.append(make("button", {textContent: words, className: value === current ? "on" : "", onclick: e => { [...row.children].forEach(b => b.className = ""); e.target.className = "on"; act(value); }}));
    return row; };
  const look = view => {
    state.view = view;
    const far = (desc.kind === "table" ? 620 : desc.kind === "room" ? 2700 : 1300) * Math.max(1, 1.9 / camera.aspect);  // Back off in a narrow window.
    controls.target.set(0, 0, 0);
    if (view === "top") camera.position.set(0, far, 1); else camera.position.set(0, far * .7, far * .75);
    if (view === "follow") camera.position.set(-300, 260, 300);
  };
  side.append(make("b", {textContent: {track: "Line track", room: "Obstacle room", table: "Parts bench"}[desc.kind]}),
    make("div", {className: "row"}, play, make("button", {textContent: "Restart", onclick: () => start()})));
  if (desc.kind === "track") side.append(choose([["oval", "Oval"], ["eight", "Figure 8"], ["sharp", "Sharp turns"]], "oval", t => { world.track = t; start(); ground(); }));
  side.append(choose([["3d", "3D"], ["top", "Top"], ...(drives ? [["follow", "Follow"]] : [])], "3d", look));
  if (drives) {
    const words = make("span", {textContent: "Wheel speed at full power: 600 mm/s"});
    side.append(words, make("input", {type: "range", min: 150, max: 900, step: 50, value: 600, oninput: e => { world.speed = +e.target.value; words.textContent = "Wheel speed at full power: " + e.target.value + " mm/s"; }}));
  }
  for (const p of desc.parts) {
    const put = value => { state.inputs[p.id] = value; };
    if (p.kind === "button") { put(0); const b = make("button", {textContent: "Hold to press " + p.name});
      const press = on => { put(on ? 1 : 0); board.set(p.pin, on ? p.press : 1 - p.press); };
      b.onpointerdown = () => press(true); b.onpointerup = b.onpointerleave = () => press(false); side.append(b); }
    if (p.kind === "pir" || (p.kind === "ir" && desc.kind !== "track")) { put(0); side.append(make("label", {}, make("input", {type: "checkbox", onchange: e => { put(+e.target.checked); board.set(p.pin, +e.target.checked); }}), " " + p.name + " sees something")); }
    if (p.kind === "pot") { put(512); side.append(make("span", {textContent: p.name}), make("input", {type: "range", min: 0, max: 1023, value: 512, oninput: e => { put(+e.target.value); board.set(p.pin, +e.target.value); }})); }
    if (p.kind === "sonar" && desc.kind !== "room") { put(100); const words = make("span", {textContent: "Object at 100 cm"});
      side.append(words, make("input", {type: "range", min: 2, max: 300, value: 100, oninput: e => { put(+e.target.value); words.textContent = "Object at " + e.target.value + " cm"; }})); }
  }
  // Code that lists its settings can be tuned here, and the robot on screen obeys at once.
  state.values = {};
  const tuning = make("div", {className: "tuning"}), settings = {};
  let offered = false;
  function heard(text) {
    const [word, name, value, low, high] = text.split(" ");
    if (word === "@end" && !offered && Object.keys(settings).length) { offered = true; extras(); }  // After the last slider.
    if (word !== "@p" || name === "run" || settings[name]) return;
    const words = make("span", {textContent: name + ": " + value}), slide = make("input", {type: "range", min: low, max: high, value,
      oninput: () => { state.values[name] = +slide.value; words.textContent = name + ": " + slide.value; board.send("set " + name + " " + slide.value + "\n"); }});
    settings[name] = {slide, words};
    if (!tuning.children.length) tuning.append(make("b", {textContent: "Tuning (try it on the track)"}));
    tuning.append(words, slide);
  }
  const put = values => { for (const [name, v] of Object.entries(values)) if (settings[name]) { state.values[name] = v; settings[name].slide.value = v; settings[name].words.textContent = name + ": " + v; } };
  function extras() {
    const note = make("div", {className: "out"});
    const write = make("button", {textContent: "Write into my code", onclick: async () => { note.textContent = await data.write(state.values); }});
    const search = make("button", {textContent: "Find good settings", onclick: async () => {
      if (state.searching) { state.searching = false; return; }
      state.searching = true; search.textContent = "Stop searching";
      const best = await find(data.hex, desc, world.speed, words => note.textContent = words, () => !state.searching || live !== state);
      state.searching = false; search.textContent = "Find good settings";
      if (live !== state || !best) return;
      put(best.values); start();
      note.textContent = "Best found:\n" + best.words + "\nThe sliders are set to it. Press Write into my code to keep it.";
    }});
    tuning.append(make("div", {className: "row"}, ...(desc.kind === "track" ? [search] : []), write), note);
  }
  side.append(tuning, stats);
  if (desc.skipped.length) side.append(make("div", {className: "out", textContent: "Not imitated: " + desc.skipped.join(", ")}));
  side.append(make("small", {textContent: "Simple physics: no wheel slip, weak battery or room light. The real build is the final test."}));

  function report() {
    const lines = ["Board time: " + state.clock.toFixed(1) + " s" + (state.speed < .9 ? " (running at " + state.speed.toFixed(1) + "× real speed)" : "")];
    let note = "";
    if (desc.kind === "track") {
      lines.push("Laps: " + world.laps + (world.laps ? " · last lap " + world.lap.toFixed(2) + " s" : ""), "Left the line: " + world.offCount + " time(s)");
      if (world.gone) note = "The robot lost the track. Try a lower wheel speed or change the code, then Restart.";
      else if (world.stopped > 1) note = eyes.every(e => world.onLine(e.index)) ? "Stopped: both sensors see black. Your code stops on a crossing or sharp corner." : "The motors are stopped.";
    }
    if (desc.kind === "room" && world.touching) note = "The robot hit something and is pushing against it. Change the code, then Restart.";
    if (desc.kind === "room") lines.push("Bumps: " + world.bumps, "Free space ahead: " + Math.round(world.distance()) + " cm");
    for (const [n, m] of motors.entries()) lines.push((n ? "Right" : "Left") + " motor: " + Math.round(power(m) * 100) + "%");
    for (const p of desc.parts) {
      if (p.kind === "led" || p.kind === "buzzer" || p.kind === "relay") { const d = p.on === 0 ? 1 - (state.duty[p.pin] ?? 0) : state.duty[p.pin] ?? 0; lines.push(p.name + " (" + p.pin + "): " + (d < .02 ? "off" : d > .98 ? "on" : Math.round(d * 100) + "%")); }
      if (p.kind === "servo") lines.push(p.name + ": " + (state.angles[p.pin] === undefined ? "no signal" : Math.round(state.angles[p.pin]) + "°"));
    }
    const printed = board.serial.split("\n").map(x => x.trim()).filter(x => x && !x.startsWith("@")).slice(-3).join("\n");
    if (printed) lines.push("Serial: " + printed.slice(-160));
    stats.textContent = lines.join("\n"); say.textContent = note;
  }

  function frame(now) {
    state.frame = requestAnimationFrame(frame);
    if (state.searching) { state.last = now; renderer.render(scene, camera); return; }  // The search needs the processor.
    const dt = Math.min(.05, (now - state.last) / 1000 || 0); state.last = now;
    if (state.running && !root.parentElement.hidden) {
      state.behind = Math.min(.1, state.behind + dt);
      const began = performance.now(), from = state.clock;
      while (state.behind >= STEP / 1000 && performance.now() - began < 24) { step(); state.behind -= STEP / 1000; }
      if (dt) state.speed += ((state.clock - from) / dt - state.speed) * .05;
      moving.forEach(move => move(state.clock - from));
    }
    if (drives) {
      rig.position.copy(at(world.x, world.y)); rig.rotation.y = world.heading;
      if (state.view === "follow") { const shift = rig.position.clone().sub(controls.target); camera.position.add(shift); controls.target.copy(rig.position); }
    }
    report(); controls.update(); renderer.render(scene, camera);
  }
  const fit = () => { const w = root.clientWidth || 1, h = root.clientHeight || 1; renderer.setSize(w, h, false); camera.aspect = w / h;
    camera.setViewOffset(w, h, 140, 0, w, h); camera.updateProjectionMatrix(); };  // Leaves room for the side panel.
  state.watch = new ResizeObserver(fit); state.watch.observe(root);
  ground(); if (desc.robot && drives) robot(); else table(); start(); fit(); look("3d");
  state.frame = requestAnimationFrame(frame);
  window.benchDebug = () => ({kind: desc.kind, time: state.clock, speed: state.speed, laps: world?.laps, off: world?.offCount, x: world?.x, y: world?.y, duty: state.duty, angles: state.angles});
}
