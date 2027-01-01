// The blueprint in 3D: the same part models as the flat sheet, to rotate, zoom and pull apart.
import * as THREE from "three";
import {OrbitControls} from "three/examples/jsm/controls/OrbitControls.js";

const PAPER = 0x0c2340, INK = 0xeaf7ff, PICK = 0xffd45a, FAINT = 0x4d6f94;
const CSS = `#sheet3d{position:absolute;left:14px;right:14px;bottom:14px;top:52px;background:#0c2340;border:1px solid #1f6f8b;border-radius:10px;overflow:hidden;z-index:4}
#sheet3d canvas{display:block;position:absolute;inset:0;width:100%;height:100%}#sheet3d .bar{position:absolute;left:10px;top:10px;right:290px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;z-index:2}
#sheet3d button{padding:3px 10px}#sheet3d button.on{border-color:#4ff;box-shadow:0 0 8px #4ff8}#sheet3d label{display:flex;gap:6px;align-items:center}#sheet3d input[type=range]{width:180px;margin:0}
#sheet3d .side{position:absolute;right:10px;top:10px;bottom:10px;width:260px;overflow:auto;box-sizing:border-box;background:#04131ce8;border:1px solid #1f6f8b;border-radius:10px;padding:10px;z-index:2}
#sheet3d .side button{display:block;width:100%;text-align:left;margin:0 0 4px}#sheet3d .info{white-space:pre-wrap;border-bottom:1px solid #1f6f8b;padding-bottom:8px;margin-bottom:8px}
#sheet3d .tag{position:absolute;transform:translate(-50%,-50%);width:22px;height:22px;line-height:20px;text-align:center;border:1px solid #7fe3ff;border-radius:50%;background:#0c2340;color:#7fe3ff;font-size:12px;cursor:pointer;z-index:1}
#sheet3d .tag.on{border-color:#ffd45a;color:#ffd45a}#sheet3d .now{position:absolute;left:12px;right:290px;bottom:30px;color:#eaf7ff;pointer-events:none;z-index:1}
#sheet3d .num{position:absolute;transform:translate(-50%,-50%);min-width:16px;height:16px;line-height:15px;text-align:center;border:1px solid;border-radius:50%;background:#0c2340;font-size:10px;cursor:pointer;z-index:1}
#sheet3d .foot{position:absolute;left:12px;right:290px;bottom:8px;color:#9cc8e8;pointer-events:none}`;

const make = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
let live = null;

// One part: paper-coloured faces that hide what is behind them, and ink lines on top.
function build(part) {
  const points = part.points, corner = i => new THREE.Vector3(points[i * 3], points[i * 3 + 1], points[i * 3 + 2]);
  const same = new Map(), weld = [];
  for (let i = 0; i < points.length / 3; i++) { const key = points.slice(i * 3, i * 3 + 3).map(v => v.toFixed(2)).join(); if (!same.has(key)) same.set(key, i); weld.push(same.get(key)); }
  const triangles = [], edges = new Map();
  for (const face of part.faces) {
    const [a, b, c] = face.slice(0, 3).map(corner), normal = b.clone().sub(a).cross(c.clone().sub(a));
    if (normal.lengthSq() < 1e-12) continue;
    normal.normalize();
    for (let i = 1; i < face.length - 1; i++) for (const k of [0, i, i + 1]) triangles.push(...points.slice(face[k] * 3, face[k] * 3 + 3));
    face.forEach((p, i) => {
      const u = weld[p], v = weld[face[(i + 1) % face.length]];
      if (u === v) return;
      const key = u < v ? u + " " + v : v + " " + u;
      if (!edges.has(key)) edges.set(key, {u, v, sides: []});
      edges.get(key).sides.push({normal, at: a});
    });
  }
  const sharp = [], soft = [];
  for (const edge of edges.values()) {
    const [one, two] = edge.sides;
    if (!two || one.normal.dot(two.normal) < .9) sharp.push(edge);
    else if (one.normal.dot(two.normal) < .9999) soft.push(edge);  // Drawn only when it is the outline.
  }
  const fill = new THREE.BufferGeometry(); fill.setAttribute("position", new THREE.Float32BufferAttribute(triangles, 3));
  const ink = new THREE.LineBasicMaterial({color: INK}), group = new THREE.Group();
  const mesh = new THREE.Mesh(fill, new THREE.MeshBasicMaterial({color: PAPER, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1}));
  const flat = list => list.flatMap(e => [...points.slice(e.u * 3, e.u * 3 + 3), ...points.slice(e.v * 3, e.v * 3 + 3)]);
  const hard = new THREE.BufferGeometry(); hard.setAttribute("position", new THREE.Float32BufferAttribute(flat(sharp), 3));
  const outline = new THREE.BufferGeometry(); outline.setAttribute("position", new THREE.BufferAttribute(new Float32Array(soft.length * 6), 3));
  const curve = new THREE.LineSegments(outline, ink); curve.frustumCulled = false;
  group.add(mesh, new THREE.LineSegments(hard, ink), curve);
  const bounds = new THREE.Box3().setFromArray(points);
  return {...part, group, mesh, ink, soft, curve, centre: bounds.getCenter(new THREE.Vector3())};
}

// The sides of round things: the lines where the surface turns away from the eye.
function outlines(item, camera) {
  const out = item.curve.geometry.attributes.position, points = item.points, eye = camera.position.clone().sub(item.group.position), way = new THREE.Vector3();
  const flat = camera.isOrthographicCamera ? camera.getWorldDirection(new THREE.Vector3()).negate() : null;
  const faces = side => way.copy(flat || eye).sub(flat ? new THREE.Vector3() : side.at).dot(side.normal) > 0;
  let n = 0;
  for (const edge of item.soft) {
    if (faces(edge.sides[0]) === faces(edge.sides[1])) continue;
    for (const i of [edge.u, edge.v]) out.setXYZ(n++, points[i * 3], points[i * 3 + 1], points[i * 3 + 2]);
  }
  item.curve.geometry.setDrawRange(0, n); out.needsUpdate = true;
}

export function open(box, data) {
  close();
  const style = make("style", {textContent: CSS}), root = make("div", {id: "sheet3d"});
  const renderer = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true});  // Kept so a picture can be saved.
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setClearColor(PAPER);
  root.append(renderer.domElement); document.head.append(style); box.append(root);
  const scene = new THREE.Scene(), items = data.parts.map(build);
  items.forEach(i => scene.add(i.group));
  const grid = new THREE.GridHelper(600, 30, 0x2a5a8a, 0x173b66); grid.rotation.x = Math.PI / 2; grid.position.z = data.floor; scene.add(grid);
  const size = Math.max(...data.size), middle = new THREE.Vector3(0, 0, data.floor + data.size[2] / 2);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, -4000, 4000); camera.up.set(0, 0, 1);
  const controls = new OrbitControls(camera, renderer.domElement); controls.target.copy(middle);
  const state = {renderer, style, root, scene, apart: 0, picked: null, tour: false, frame: 0, items};
  live = state;

  const views = {"3D": [.9, 1, .82], "Top": [-.001, 0, 1], "Side": [0, 1, 0]}, buttons = {};
  function look(name) {
    controls.target.copy(middle); camera.position.set(...views[name]).normalize().multiplyScalar(1000).add(middle); camera.zoom = 1; camera.updateProjectionMatrix(); controls.update();
    for (const [key, button] of Object.entries(buttons)) button.classList.toggle("on", key === name);
  }
  const bar = make("div", {className: "bar"});
  for (const name of Object.keys(views)) { buttons[name] = make("button", {textContent: name, onclick: () => look(name)}); bar.append(buttons[name]); }
  const slide = make("input", {type: "range", min: 0, max: 100, value: 0, oninput: () => { state.apart = slide.value / 100; }});
  const tags = make("button", {textContent: "Numbers", className: "on", onclick: () => tags.classList.toggle("on")});
  const tour = make("button", {textContent: "Tour", onclick: () => { state.tour = !state.tour; tour.classList.toggle("on", state.tour); state.clock = 0; }});
  bar.append(make("label", {}, "Pull apart", slide), tags, tour, make("button", {textContent: "Save picture", onclick: () => {
    renderer.render(scene, camera);
    make("a", {href: renderer.domElement.toDataURL("image/png"), download: "blueprint 3d.png"}).click();
  }}));

  // The wires: the same numbers and colours as the wiring sheet, redrawn as the parts move.
  const wires = (data.wires || []).map(w => ({...w, mesh: new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({color: w.colour, transparent: true})), tag: make("div", {className: "num", textContent: w.number, title: w.text}), middle: new THREE.Vector3()}));
  const loom = new THREE.Group(); loom.visible = false; scene.add(loom);
  function route(wire, amount) {
    const [a, b] = wire.ends.map(e => new THREE.Vector3(...e.at).addScaledVector(new THREE.Vector3(...e.shift), amount));
    const up = new THREE.Vector3(0, 0, 8 + (wire.number % 7) * 3);
    let path = [a, a.clone().add(up), a.clone().lerp(b, .5).setZ(Math.max(a.z, b.z) + up.z + 4), b.clone().add(up), b];
    const under = wire.ends.map(e => e.at[2] < 0);
    if (under[0] !== under[1]) {  // One end is under the plate: the wire goes round its side edge.
      const [low, high] = under[0] ? [a, b] : [b, a], side = (low.y + high.y >= 0 ? 1 : -1) * (data.width / 2 + 3 + wire.number % 5);
      path = [low, new THREE.Vector3(low.x, side, low.z + 4), new THREE.Vector3((low.x + high.x) / 2, side, (low.z + high.z) / 2), new THREE.Vector3(high.x, side * .9, high.z + 8), high];
    }
    const curve = new THREE.CatmullRomCurve3(path, false, "centripetal");
    wire.mesh.geometry.dispose(); wire.mesh.geometry = new THREE.TubeGeometry(curve, 40, .7, 6);
    wire.middle.copy(curve.getPoint(.5));
  }
  let drawnAt = -1, followed = 0;
  const now = make("div", {className: "now"}), choices = [];
  const lit = wire => followed ? wire.number === followed : !state.picked || wire.names.includes(state.picked);
  function relight() {
    for (const wire of wires) { wire.mesh.material.opacity = lit(wire) ? 1 : .1; wire.tag.style.opacity = lit(wire) ? 1 : .15; }
    const wire = wires.find(w => w.number === followed);
    now.textContent = !loom.visible ? "" : wire ? wire.text : data.problem ? "Wires are hidden until this is fixed: " + data.problem :
      "Click a wire, or press Next." + (data.missing ? "  " + data.missing + " wire(s) to parts that are not on the body are only on the wiring sheet." : "");
  }
  function follow(number) { followed = number; relight(); }
  function step(way) {
    if (!wires.length) return;
    if (!loom.visible) withWires(true);
    const at = wires.findIndex(w => w.number === followed);
    follow(wires[at < 0 ? (way > 0 ? 0 : wires.length - 1) : (at + way + wires.length) % wires.length].number);
  }
  const back = make("button", {textContent: "Back", onclick: () => step(-1)}), next = make("button", {textContent: "Next", onclick: () => step(1)});
  function withWires(on) {
    loom.visible = on; followed = 0;
    choices.forEach((c, i) => c.classList.toggle("on", i === (on ? 1 : 0)));
    back.hidden = next.hidden = !on;
    for (const wire of wires) wire.tag.hidden = !on;
    relight();
  }
  choices.push(make("button", {textContent: "Without wires", onclick: () => withWires(false)}), make("button", {textContent: "With wires", onclick: () => withWires(true)}));
  bar.append(...choices, back, next);
  for (const wire of wires) { loom.add(wire.mesh); wire.tag.style.color = wire.tag.style.borderColor = wire.colour; wire.tag.onclick = () => follow(followed === wire.number ? 0 : wire.number); root.append(wire.tag); }
  root.append(now);

  const info = make("div", {className: "info", textContent: "Click a part to see its details."}), list = make("div"), rows = new Map();
  function pick(name) {
    state.picked = state.picked === name ? null : name;
    const first = items.find(i => i.name === state.picked);
    info.textContent = first ? first.name + (first.qty > 1 ? "  x" + first.qty : "") + "\nSize: " + first.about.size +
      (first.about.wires.length ? "\n\nWires:\n" + first.about.wires.join("\n") : "") + "\n\n" + first.about.price : "Click a part to see its details.";
    for (const item of items) item.ink.color.set(!state.picked ? INK : item.name === state.picked ? PICK : FAINT);
    followed = 0; relight();
    for (const [key, row] of rows) { row.button.classList.toggle("on", key === state.picked); row.tag.classList.toggle("on", key === state.picked); }
  }
  for (const item of items) {
    if (rows.has(item.name)) continue;
    const number = rows.size + 1, button = make("button", {textContent: number + ".  " + item.name + (item.qty > 1 ? "  x" + item.qty : ""), onclick: () => pick(item.name)});
    const tag = make("div", {className: "tag", textContent: number, title: item.name, onclick: () => pick(item.name)});
    rows.set(item.name, {button, tag, item}); list.append(button); root.append(tag);
  }
  root.append(bar, make("div", {className: "side"}, info, list), make("div", {className: "foot", textContent: data.foot}));

  // A click without a drag picks the part under the pointer.
  let down = null;
  const ray = new THREE.Raycaster();
  renderer.domElement.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener("pointerup", e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
    const at = renderer.domElement.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((e.clientX - at.left) / at.width * 2 - 1, 1 - (e.clientY - at.top) / at.height * 2), camera);
    if (loom.visible) {
      const on = ray.intersectObjects(wires.map(w => w.mesh))[0];
      if (on) { const number = wires.find(w => w.mesh === on.object).number; follow(followed === number ? 0 : number); return; }
    }
    const hit = ray.intersectObjects(items.map(i => i.mesh))[0];
    if (hit) pick(items.find(i => i.mesh === hit.object).name); else if (state.picked) pick(state.picked);
  });

  function fit() {
    const w = root.clientWidth || 800, h = root.clientHeight || 500;
    renderer.setSize(w, h, false);
    const half = size * .7, wide = Math.max(w / h, .5);
    camera.left = -half * wide; camera.right = half * wide; camera.top = half; camera.bottom = -half;
    camera.setViewOffset(w, h, w > 700 ? 130 : 0, 0, w, h);  // Centre the model in the space left of the list.
    camera.updateProjectionMatrix();
  }
  withWires(false);
  state.watch = new ResizeObserver(fit); state.watch.observe(root); fit(); look("3D");

  let last = performance.now(), shown = 0, count = 0;
  function draw(now) {
    state.frame = requestAnimationFrame(draw);
    const passed = Math.min((now - last) / 1000, .1); last = now;
    if (state.tour) {  // Turns slowly while it opens and closes.
      state.clock += passed;
      state.apart = (1 - Math.cos(state.clock * .7)) / 2; slide.value = state.apart * 100;
      camera.position.sub(controls.target).applyAxisAngle(camera.up, passed * .35).add(controls.target);
      for (const button of Object.values(buttons)) button.classList.remove("on");
    }
    shown += (state.apart - shown) * Math.min(passed * 10, 1);
    for (const item of items) item.group.position.set(...item.shift).multiplyScalar(shown);
    controls.update();
    if (loom.visible && Math.abs(shown - drawnAt) > .002) { drawnAt = shown; wires.forEach(w => route(w, shown)); }
    for (const item of items) outlines(item, camera);
    renderer.render(scene, camera);
    const w = root.clientWidth, h = root.clientHeight;
    scene.updateMatrixWorld(); count++;
    if (loom.visible) for (const wire of wires) {
      const p = wire.middle.clone().project(camera);
      wire.tag.style.left = (p.x + 1) / 2 * w + "px"; wire.tag.style.top = (1 - p.y) / 2 * h + "px";
    }
    for (const {tag, item} of rows.values()) {
      const p = item.centre.clone().add(item.group.position).project(camera);
      if (count % 8 === 0) {  // A number whose part is behind another one is faded.
        ray.setFromCamera(new THREE.Vector2(p.x, p.y), camera);
        const hit = ray.intersectObjects(items.map(i => i.mesh))[0];
        tag.style.opacity = hit && items.find(i => i.mesh === hit.object).name !== item.name ? .35 : 1;
      }
      tag.hidden = !tags.classList.contains("on"); tag.style.left = (p.x + 1) / 2 * w + "px"; tag.style.top = (1 - p.y) / 2 * h + "px";
    }
  }
  state.frame = requestAnimationFrame(draw);
}

export function close() {
  if (!live) return;
  cancelAnimationFrame(live.frame); live.watch.disconnect();
  for (const item of live.items) item.group.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); });
  live.renderer.dispose(); live.scene.traverse(o => { o.geometry?.dispose(); o.material?.dispose(); }); live.renderer.forceContextLoss(); live.root.remove(); live.style.remove(); live = null;
}
