const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";

const FRAGMENT = `
precision highp float;
uniform vec2 u_res;
uniform float u_time;
uniform float u_scroll;
uniform vec4 u_rip[4];
uniform vec3 u_bg, u_a, u_b;
uniform float u_strength;
vec2 hash2(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return fract(sin(p) * 43758.5453);
}
// Distance to the nearest cell edge of moving Worley cells: zero along the bright caustic lines.
float edge(vec2 p, float t) {
  vec2 i = floor(p), f = fract(p);
  float d1 = 8.0, d2 = 8.0;
  for (int y = -1; y <= 1; y++) {
    for (int x = -1; x <= 1; x++) {
      vec2 g = vec2(float(x), float(y));
      vec2 o = 0.5 + 0.42 * sin(t + 6.2831853 * hash2(i + g));
      vec2 r = g + o - f;
      float d = dot(r, r);
      if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) { d2 = d; }
    }
  }
  return sqrt(d2) - sqrt(d1);
}
// Slow currents bend the cells so the lines curve like light through moving water.
vec2 warp(vec2 p, float t, float a) {
  p += a * vec2(sin(p.y * 1.9 + t * 0.31), cos(p.x * 1.7 - t * 0.27));
  p += a * 0.5 * vec2(sin(p.y * 3.3 - t * 0.23 + 1.7), cos(p.x * 3.1 + t * 0.29 + 0.4));
  return p;
}
void main() {
  vec2 frag = gl_FragCoord.xy;
  float t = u_time;
  vec2 disp = vec2(0.0);
  float ring = 0.0;
  for (int k = 0; k < 4; k++) {
    vec4 r = u_rip[k];
    float age = t - r.z;
    if (r.w > 0.0 && age > 0.0 && age < 4.0) {
      vec2 v = (frag - r.xy) / u_res.y;
      float dist = length(v);
      float front = age * 0.32;
      float env = exp(-abs(dist - front) * 12.0) * exp(-age * 0.9) * r.w;
      float w = sin((dist - front) * 60.0);
      disp += v / max(dist, 0.001) * w * env * 0.05;
      ring += env * (0.55 + 0.45 * w);
    }
  }
  vec2 p = warp(frag / u_res.y * 4.2 - vec2(0.0, u_scroll) + disp * 4.2, t, 0.3);
  float a = edge(p, t * 0.5);
  float b = edge(warp(p * 1.35 + vec2(2.3, 7.1), t * 1.2, 0.18), t * 0.65);
  float la = pow(smoothstep(0.17, 0.0, a), 1.6), lb = pow(smoothstep(0.13, 0.0, b), 1.6);
  // Two layers of lines, brightest where they cross: the glints of a pool floor.
  float c = pow(la * 0.55 + lb * 0.35 + la * lb * 1.3, 1.35) * 1.15;
  vec2 s = frag / u_res;
  float light = smoothstep(1.25, 0.05, length((s - vec2(0.5, 1.08)) * vec2(0.9, 1.25)));
  float breathe = 0.85 + 0.15 * sin(t * 0.25);
  vec3 tint = mix(u_a, u_b, smoothstep(0.38, 0.62, s.x));
  float glow = c / (1.0 + 0.9 * c);  // soft shoulder, so crossings glow and never fill in flat
  float depth = u_strength * (glow * mix(0.45, 1.0, light) * breathe + 0.14 * light + clamp(ring, 0.0, 1.0) * 0.4);
  vec3 col = mix(u_bg, tint, clamp(depth, 0.0, 0.6));
  col += (fract(sin(dot(frag, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) * 0.01;
  gl_FragColor = vec4(col, 1.0);
}
`;

/** Rendering at half resolution, about 30 frames a second, is plenty for light this soft and slow. */
const RESOLUTION = 0.5;
const FRAME_MS = 31;
const RIPPLES = 4;
/** The moment shown when the visitor prefers reduced motion. */
const STILL_SECONDS = 14;

function buildProgram(gl: WebGLRenderingContext): WebGLProgram | null {
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type);
    if (!shader) return null;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  return gl.getProgramParameter(program, gl.LINK_STATUS) ? program : null;
}

/** Reads a CSS colour variable as RGB from 0 to 1, so the palette lives only in globals.css. */
function readColour(name: string): [number, number, number] {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 1;
  const context = canvas.getContext("2d");
  if (!context) return [0, 0, 0];
  context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  context.fillRect(0, 0, 1, 1);
  const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
  return [r / 255, g / 255, b / 255];
}

/**
 * Draws slow water light behind the page: --a on the left, --b on the right, at strength --water.
 * Returns a function that stops it. Does nothing where WebGL is missing.
 */
export function startWater(canvas: HTMLCanvasElement): () => void {
  const gl = canvas.getContext("webgl", {
    alpha: false,
    antialias: false,
    depth: false,
    stencil: false,
    powerPreference: "low-power",
  });
  const program = gl && buildProgram(gl);
  if (!gl || !program) return () => {};

  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);

  const uniform = (name: string) => gl.getUniformLocation(program, name);
  const strength = getComputedStyle(document.documentElement).getPropertyValue("--water");
  gl.uniform3fv(uniform("u_bg"), readColour("--bg"));
  gl.uniform3fv(uniform("u_a"), readColour("--a"));
  gl.uniform3fv(uniform("u_b"), readColour("--b"));
  gl.uniform1f(uniform("u_strength"), parseFloat(strength) || 0);
  const resolution = uniform("u_res");
  const time = uniform("u_time");
  const scroll = uniform("u_scroll");
  const ripple = uniform("u_rip");

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const ripples = new Float32Array(RIPPLES * 4);
  const startedAt = performance.now();
  let nextRipple = 0;
  let lastFrame = 0;
  let frameId = 0;

  const draw = (seconds: number) => {
    const scale = Math.min(window.devicePixelRatio || 1, 1.5) * RESOLUTION;
    const width = Math.max(1, Math.round(window.innerWidth * scale));
    const height = Math.max(1, Math.round(window.innerHeight * scale));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      gl.viewport(0, 0, width, height);
    }
    gl.uniform2f(resolution, width, height);
    gl.uniform1f(time, seconds);
    gl.uniform1f(scroll, (window.scrollY / Math.max(window.innerHeight, 1)) * 1.2);
    gl.uniform4fv(ripple, ripples);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  const onFrame = (now: number) => {
    frameId = requestAnimationFrame(onFrame);
    if (now - lastFrame < FRAME_MS) return;
    lastFrame = now;
    draw((now - startedAt) / 1000);
  };

  const restart = () => {
    cancelAnimationFrame(frameId);
    if (document.hidden) return;
    if (reduced.matches) draw(STILL_SECONDS);
    else frameId = requestAnimationFrame(onFrame);
  };

  const onResize = () => {
    if (reduced.matches) draw(STILL_SECONDS);
  };

  // A click sends a ripple through the water, and a click on a control sends a stronger one.
  const onPointerDown = (event: PointerEvent) => {
    if (reduced.matches) return;
    const scale = canvas.width / window.innerWidth;
    const onControl =
      event.target instanceof Element && event.target.closest("button, a, summary, input, select");
    ripples.set(
      [
        event.clientX * scale,
        (window.innerHeight - event.clientY) * scale,
        (performance.now() - startedAt) / 1000,
        onControl ? 1 : 0.6,
      ],
      (nextRipple++ % RIPPLES) * 4,
    );
  };

  const listeners = new AbortController();
  const { signal } = listeners;
  document.addEventListener("visibilitychange", restart, { signal });
  reduced.addEventListener("change", restart, { signal });
  window.addEventListener("resize", onResize, { passive: true, signal });
  window.addEventListener("pointerdown", onPointerDown, { passive: true, signal });
  restart();

  return () => {
    cancelAnimationFrame(frameId);
    listeners.abort();
  };
}
