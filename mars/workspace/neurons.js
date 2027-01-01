// A cloud of up to a million neurons, drawn by the graphics card.
// White while resting; when agents work, the cloud is shared out between their colours.
"use strict";
function neurons(canvas, {count = 1000000, radius = 0.8, inner = 0.34} = {}) {
  const gl = canvas.getContext("webgl2", {alpha: true, antialias: false, powerPreference: "high-performance"});
  if (!gl) return {set() {}, count() {}};
  const vertex = `#version 300 es
    precision highp float;
    uniform float time, inner, radius, size, strength; uniform vec2 scale; uniform int lit; uniform vec3 colors[8];
    out vec4 shade;
    float rand(uint n) { n = (n << 13u) ^ n; n = n * (n * n * 15731u + 789221u) + 1376312589u; return float(n & 0x7fffffffu) / 2147483647.0; }
    void main() {
      uint i = uint(gl_VertexID) * 3u + 1u;
      float a = rand(i) * 6.2831853, z = rand(i + 1u) * 2.0 - 1.0, k = inner + (1.0 - inner) * pow(rand(i + 2u), 0.7);
      float turn = time * (0.05 + 0.08 * (1.0 - k)) * (lit > 0 ? 3.0 : 1.0);
      float wave = 1.0 + 0.025 * sin(time * 1.3 + a * 3.0 + k * 9.0);
      vec3 p = vec3(cos(a) * sqrt(1.0 - z * z), z, sin(a) * sqrt(1.0 - z * z)) * k * wave;
      p.xz = mat2(cos(turn), -sin(turn), sin(turn), cos(turn)) * p.xz;
      gl_Position = vec4(p.xy * radius * scale, 0.0, 1.0);
      gl_PointSize = size;
      vec3 color = vec3(1.0);
      if (lit > 0) {
        float around = fract(atan(p.y, p.x) / 6.2831853 + time * 0.03);
        color = colors[min(int(around * float(lit)), lit - 1)];
      }
      float spark = step(0.996, fract(rand(i + 7u) + time * (lit > 0 ? 0.6 : 0.15)));
      shade = vec4(color, strength * (0.35 + 0.65 * (p.z * 0.5 + 0.5)) + spark * 0.6);
    }`;
  const fragment = `#version 300 es
    precision mediump float; in vec4 shade; out vec4 color;
    void main() { color = vec4(shade.rgb * shade.a, shade.a); }`;
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
    const shader = gl.createShader(type); gl.shaderSource(shader, source); gl.compileShader(shader); gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) console.error("Neurons could not be drawn: " + gl.getProgramInfoLog(program));
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return {set() {}, count() {}};
  gl.useProgram(program);
  const at = name => gl.getUniformLocation(program, name);
  const u = {time: at("time"), inner: at("inner"), radius: at("radius"), size: at("size"), strength: at("strength"), scale: at("scale"), lit: at("lit"), colors: at("colors")};
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let colors = [], last = 0;
  function draw(now) {
    requestAnimationFrame(draw);
    if (now - last < (still ? 1000 : 42) || document.hidden || !canvas.clientWidth || !canvas.clientHeight) return;
    last = now;
    const ratio = Math.min(devicePixelRatio || 1, 1.5), w = Math.round(canvas.clientWidth * ratio), h = Math.round(canvas.clientHeight * ratio);
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const small = Math.min(w, h);
    gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform1f(u.time, still ? 0 : now / 1000); gl.uniform1f(u.inner, inner); gl.uniform1f(u.radius, radius); gl.uniform1f(u.size, ratio);
    // The same brightness overall whether there are many neurons or few.
    const drawn = Math.min(count, small * small * 3);  // More than can be seen only uses battery.
    gl.uniform1f(u.strength, Math.min(0.85, Math.max(0.22, small * small / drawn * 0.6)));
    gl.uniform2f(u.scale, small / w, small / h); gl.uniform1i(u.lit, colors.length);
    if (colors.length) gl.uniform3fv(u.colors, Array.from({length: 8}, (_, i) => rgb(colors[i % colors.length])).flat());
    gl.drawArrays(gl.POINTS, 0, drawn);
  }
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
  requestAnimationFrame(draw);
  return {set(list) { colors = list.slice(0, 8); }, count(n) { count = n; }};
}
const AGENT_COLOURS = ["#b57cff", "#ff6b7a", "#ff9b45", "#ffd93d", "#c6f23c", "#5fe08a", "#3fd0d0", "#5aa2ff"];
const working = agents => (agents || []).flatMap((a, i) => a.state === "working" ? [AGENT_COLOURS[i]] : []);
