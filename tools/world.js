// The floor the robot drives on. Millimetres, x right, y away, heading anticlockwise.
const STEP = 5;
function sampled(points) {
  const out = [];
  points.forEach(([x, y], i) => {
    const [nx, ny] = points[(i + 1) % points.length], n = Math.max(1, Math.round(Math.hypot(nx - x, ny - y) / STEP));
    for (let k = 0; k < n; k++) out.push([x + (nx - x) * k / n, y + (ny - y) * k / n]);
  });
  return out;
}
const round = (n, at) => Array.from({length: n}, (_, i) => at(i / n * Math.PI * 2));
export const TRACKS = {
  oval: () => sampled([[0, -300], [350, -300], ...round(48, a => [350 + 300 * Math.sin(a / 2), -300 * Math.cos(a / 2)]).slice(1), [350, 300], [-350, 300],
                       ...round(48, a => [-350 - 300 * Math.sin(a / 2), 300 * Math.cos(a / 2)]).slice(1), [-350, -300]]),
  eight: () => sampled(round(180, a => [700 * Math.sin(a + 0.6), 330 * Math.sin(2 * (a + 0.6))])),
  sharp: () => sampled([[0, -320], [550, -320], [550, 320], [0, 0], [-550, 320], [-550, -320]]),
};
export const LINE = 19;  // Width of black insulation tape.
export const ROOM = {w: 2400, h: 1600, blocks: [[500, 250, 200, 200], [-550, -200, 160, 360], [150, -450, 320, 140]]};  // centre x, y, width, depth

export class World {
  constructor(desc, track = "oval") {
    this.robot = desc.robot; this.kind = desc.kind; this.track = track; this.speed = 600; this.reset();
  }
  reset() {
    this.line = TRACKS[this.track]();
    const [ax, ay] = this.line[0], [bx, by] = this.line[4];
    this.heading = this.kind === "track" ? Math.atan2(by - ay, bx - ax) : 0;
    const ahead = this.kind === "track" ? this.eyeMiddle() : 0;
    this.x = this.kind === "track" ? ax - Math.cos(this.heading) * ahead : -900;
    this.y = this.kind === "track" ? ay - Math.sin(this.heading) * ahead : 0;  // x, y is the middle of the wheel axle.
    this.wheels = [0, 0]; this.time = 0; this.index = 0; this.travelled = 0; this.lapStart = 0; this.lap = 0; this.laps = 0;
    this.off = false; this.offCount = 0; this.gone = false; this.bumps = 0; this.touching = false; this.stopped = 0;
  }
  eyeMiddle() { return this.robot.eyes[0][0] - this.robot.axle; }
  point(lx, ly) {  // A place on the robot (body coordinates) on the floor.
    const c = Math.cos(this.heading), s = Math.sin(this.heading), u = lx - this.robot.axle;
    return [this.x + u * c - ly * s, this.y + u * s + ly * c];
  }
  near(px, py, from = null, span = 60) {
    let best = 1e9, at = 0;
    const n = this.line.length;
    for (let k = from === null ? 0 : -span; k < (from === null ? n : span); k++) {
      const i = from === null ? k : (from + k + n) % n, d = Math.hypot(this.line[i][0] - px, this.line[i][1] - py);
      if (d < best) { best = d; at = i; }
    }
    return [best, at];
  }
  onLine(eye) { const [px, py] = this.point(...this.robot.eyes[eye]); return this.near(px, py)[0] <= LINE / 2; }
  blocked(px, py, r = 0) {
    if (Math.abs(px) > ROOM.w / 2 - r || Math.abs(py) > ROOM.h / 2 - r) return true;
    return ROOM.blocks.some(([x, y, w, d]) => Math.abs(px - x) < w / 2 + r && Math.abs(py - y) < d / 2 + r);
  }
  distance() {  // Centimetres to the nearest thing in the ultrasonic sensor's cone, about 15 degrees each way.
    let best = 4000;
    for (const angle of [-0.26, -0.13, 0, 0.13, 0.26])
      for (let d = 0; d < best; d += 10)
        if (this.blocked(...this.point(this.robot.front + d * Math.cos(angle), d * Math.sin(angle)))) { best = d; break; }
    return Math.max(2, best / 10);
  }
  // power: left and right, -1 to 1.
  step(dt, power) {
    if (this.gone) return;
    this.time += dt;
    this.wheels = this.wheels.map((v, i) => v + (power[i] * this.speed - v) * Math.min(1, dt / 0.06));  // Motors take a moment.
    const [l, r] = this.wheels, forward = (l + r) / 2, turn = (r - l) / this.robot.track;
    const heading = this.heading + turn * dt, x = this.x + forward * Math.cos(this.heading) * dt, y = this.y + forward * Math.sin(this.heading) * dt;
    this.stopped = Math.abs(l) + Math.abs(r) < 5 ? this.stopped + dt : 0;
    if (this.kind === "room") {
      const old = [this.x, this.y, this.heading]; this.x = x; this.y = y; this.heading = heading;
      const hit = [[this.robot.front, 0], [this.robot.front - 20, 45], [this.robot.front - 20, -45], [this.robot.axle - 30, 0]].some(p => this.blocked(...this.point(...p)));
      if (hit) { [this.x, this.y, this.heading] = old; if (!this.touching) this.bumps++; }
      this.touching = hit; return;
    }
    this.x = x; this.y = y; this.heading = heading;
    const [px, py] = this.point(this.robot.eyes[0][0], 0), [away, at] = this.near(px, py, this.off ? null : this.index);
    const n = this.line.length; let moved = at - this.index;
    if (moved > n / 2) moved -= n; if (moved < -n / 2) moved += n;
    if (!this.off) this.travelled += moved;
    this.index = at;
    if (!this.off && away > 45) { this.off = true; this.offCount++; } else if (this.off && away < 15) this.off = false;
    if (away > 300) this.gone = true;
    if (this.travelled >= n * (this.laps + 1)) { this.laps++; this.lap = this.time - this.lapStart; this.lapStart = this.time; }
  }
}
