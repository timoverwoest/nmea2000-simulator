// Draws the 3D view with WebGL2, without a library: the page stays small, and nothing has to
// come from another website.
import { CIRCLE, multiply } from "./scene-math.js";
import { LONG_WAVES, WAVES } from "./scene-sea.js";

const FAR = 4000;
// Each drop: its place, its size, its color, its motion, and its look. The look is 0 for a
// light, -1 for a drop, and from 1 to 2 for mist, which is different for each piece.
export const DROP_SIZE = 12;
export const MAX_DROPS = 700;
const HEADER = `#version 300 es
precision highp float;
precision highp int;
`;

const LIGHT = `
uniform vec3 uSun, uSunColor, uZenith, uHorizon, uEye;
uniform float uDay;
const vec3 DEEP = vec3(0.008, 0.06, 0.085);
vec3 sky(vec3 d) {
  float up = max(d.y, 0.0);
  vec3 color = mix(uHorizon, uZenith, 1.0 - exp(-up * 3.2));
  float toSun = max(dot(d, uSun), 0.0);
  return color + uSunColor * (0.1 * pow(toSun, 6.0) + 0.25 * pow(toSun, 90.0));
}
vec3 deep() { return DEEP * (0.12 + 0.88 * uDay); }
vec3 mist(vec3 color, vec3 place) {
  vec3 to = place - uEye;
  float far = length(to);
  if (uEye.y < 0.0) {
    return mix(deep() * 2.4, color, exp(-far * 0.045));
  }
  vec3 level = normalize(vec3(to.x, 0.02 * far, to.z));
  return mix(sky(level), color, exp(-far * far * 0.0000011));
}
vec3 film(vec3 color) {
  color = color * (2.51 * color + 0.03) / (color * (2.43 * color + 0.59) + 0.14);
  return pow(clamp(color, 0.0, 1.0), vec3(0.4545));
}
`;

// Noise which repeats, so that the pattern stays exact when the boat has sailed far.
const NOISE = `
float random(vec2 cell, float size) {
  cell = mod(cell, size);
  vec3 p = fract(vec3(cell.xyx) * 0.1031);
  p += dot(p, p.yzx + 33.33);
  return fract((p.x + p.y) * p.z);
}
float noise(vec2 place, float size) {
  vec2 cell = floor(place), part = fract(place);
  part = part * part * (3.0 - 2.0 * part);
  return mix(
    mix(random(cell, size), random(cell + vec2(1, 0), size), part.x),
    mix(random(cell + vec2(0, 1), size), random(cell + vec2(1, 1), size), part.x),
    part.y);
}
`;

const SKY_VERTEX = `${HEADER}
out vec2 vAt;
void main() {
  vAt = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
  gl_Position = vec4(vAt, 1.0, 1.0);
}`;

const SKY_FRAGMENT = `${HEADER}${LIGHT}${NOISE}
in vec2 vAt;
uniform vec3 uRight, uUp, uBack;
uniform vec2 uView, uCloudsAt;
out vec4 color;
void main() {
  vec3 d = normalize(uRight * vAt.x * uView.x + uUp * vAt.y * uView.y - uBack);
  if (uEye.y < 0.0) {
    color = vec4(film(deep() * (2.4 + 2.5 * max(d.y, 0.0))), 1.0);
    return;
  }
  vec3 light = sky(d);
  float disk = smoothstep(0.99985, 0.99995, dot(d, uSun));
  if (d.y > 0.01) {
    vec2 at = d.xz / (d.y + 0.12) * 2.2 - uCloudsAt;
    float cloud = 0.0, size = 0.5;
    for (int i = 0; i < 5; i++) {
      cloud += size * noise(at, 256.0);
      at = at * 2.0;
      size *= 0.5;
    }
    cloud = smoothstep(0.47, 0.8, cloud) * smoothstep(0.01, 0.2, d.y);
    vec3 white = uHorizon * 0.75 + uSunColor * 0.3;
    light = mix(light, white, cloud * 0.8);
    disk *= 1.0 - cloud;
  }
  color = vec4(film(light + uSunColor * disk * 12.0), 1.0);
}`;

const WAVE_LINES = `
uniform vec4 uWaves[${WAVES}];
uniform float uPhases[${WAVES}];
uniform vec4 uBoat;
uniform vec4 uHull;
// The place as the boat sees it: to starboard, and aft from the middle of the boat. The
// wake lies on the track, which bends when the boat turns.
vec2 aboard(vec2 p) {
  vec2 q = vec2(p.x * uBoat.y + p.y * uBoat.x, -p.x * uBoat.x + p.y * uBoat.y);
  float aft = max(q.y, 0.0);
  q.x -= clamp(0.5 * uBoat.z * aft * aft, -aft, aft);
  return q;
}
`;

const SEA_VERTEX = `${HEADER}${WAVE_LINES}
in vec2 aPlace;
uniform mat4 uCamera;
uniform float uSpacing;
out vec2 vFrom;
out vec3 vPlace;
void main() {
  vFrom = aPlace;
  float away = length(aPlace);
  vec3 place = vec3(aPlace.x, 0.0, aPlace.y);
  for (int i = 0; i < ${WAVES}; i++) {
    vec4 wave = uWaves[i];
    float number = length(wave.xy);
    // Waves which are too short for the triangles here would only flicker.
    float fade = 1.0 - smoothstep(0.7, 1.6, away * uSpacing * number);
    float angle = dot(wave.xy, aPlace) + uPhases[i];
    place.xz += wave.xy / number * (wave.w * wave.z * cos(angle) * fade);
    place.y += wave.z * sin(angle) * fade;
  }
  // The waves of the boat itself: as long as a wave which is as fast as the boat.
  vec2 q = aboard(aPlace);
  float size = uHull.z * uHull.z / 9.81;
  float aft = q.y + uHull.x;
  float aside = max(abs(q.x) - uHull.y, 0.0);
  float end = max(q.y - uHull.x, 0.0);
  place.y += 0.11 * size * cos(aft / max(size, 0.05)) * smoothstep(-1.2, 0.3, aft)
    * exp(-aside * 0.55 - end * 0.07);
  vPlace = place;
  gl_Position = uCamera * vec4(place, 1.0);
}`;

const SEA_FRAGMENT = `${HEADER}${LIGHT}${NOISE}${WAVE_LINES}
in vec2 vFrom;
in vec3 vPlace;
uniform vec2 uOffset;
uniform float uTime, uWind;
out vec4 color;
void main() {
  float pixel = length(fwidth(vFrom));
  vec2 slope = vec2(0);
  float crest = 0.0, highest = 0.02;
  vec2 sea = vFrom + uOffset;
  // Short waves do not run on in straight lines.
  float bend = 3.0 * noise(sea * 0.125, 64.0) + 0.8 * noise(sea * 0.5, 256.0);
  for (int i = 0; i < ${WAVES}; i++) {
    vec4 wave = uWaves[i];
    float number = length(wave.xy);
    float fade = 1.0 - smoothstep(0.5, 2.0, pixel * number);
    float angle = dot(wave.xy, vFrom) + uPhases[i] + (i < ${LONG_WAVES} ? 0.0 : bend);
    slope += wave.xy * wave.z * cos(angle) * fade;
    crest += wave.z * sin(angle);
    highest += wave.z;
  }
  // Waves come in groups, which also hides how regular they are from afar.
  slope *= 0.5 + noise(sea * 0.03125, 16.0) + 0.3 * noise(sea * 0.125, 64.0);
  // The ripples of the wind.
  float fine = 1.0 - smoothstep(0.02, 0.3, pixel);
  float ripple = (0.12 + 0.03 * min(uWind, 14.0)) * fine;
  vec2 drift = vec2(uTime * 0.5, uTime * 0.25);
  float a = noise(sea * 2.0 + drift, 1024.0), b = noise(sea * 4.0 - drift.yx, 2048.0);
  float c = noise(sea * 2.0 + drift + vec2(0.35, 0), 1024.0);
  float d = noise(sea * 4.0 - drift.yx + vec2(0, 0.35), 2048.0);
  slope += ripple * vec2(c - a + 0.5 * (b - 0.5), d - b + 0.5 * (a - 0.5));
  vec3 normal = normalize(vec3(-slope.x, 1.0, -slope.y));
  vec3 eye = normalize(uEye - vPlace);
  bool below = uEye.y < 0.0;
  if (below) normal = -normal;

  float facing = clamp(dot(normal, eye), 0.0, 1.0);
  float mirror = 0.02 + 0.98 * pow(1.0 - facing, 5.0);
  vec3 back = reflect(-eye, normal);
  back.y = abs(back.y);
  vec3 body = deep();
  float through = pow(max(dot(eye, -uSun), 0.0), 3.0);
  body += vec3(0.01, 0.1, 0.09) * (0.15 + 0.85 * uDay)
    * clamp(0.3 + crest * 0.5 + through, 0.0, 1.3) * 0.7;
  vec3 light = mix(body, sky(normalize(back)), mirror);
  vec3 halfway = normalize(eye + uSun);
  float rough = mix(900.0, 120.0, smoothstep(0.0, 1.5, pixel));
  if (!below) light += uSunColor * pow(max(dot(normal, halfway), 0.0), rough) * 2.2
    * smoothstep(-0.02, 0.1, uSun.y);

  // Foam: where waves break, along the boat, and in its wake.
  float grain = 0.55 * noise(sea * 1.0, 512.0) + 0.3 * noise(sea * 4.0, 2048.0)
    + 0.15 * noise(sea * 8.0, 4096.0);
  float foam = smoothstep(0.38, 0.8, crest / highest) * smoothstep(5.0, 14.0, uWind)
    * smoothstep(0.46, 0.7, grain + 0.1);
  vec2 q = aboard(vFrom);
  float speed = uHull.z;
  float aft = q.y + uHull.x, end = q.y - uHull.x;
  float strong = smoothstep(0.4, 2.8, speed);
  float along = clamp(aft / (2.0 * uHull.x), 0.0, 1.0);
  float side = uHull.y * pow(sin(min(along, 0.58) / 0.58 * 1.5708), 0.8)
    * (1.0 - 0.3 * smoothstep(0.6, 1.0, along));
  float away = abs(q.x) - side;
  // How much the boat has stirred up the water.
  float stirred = 0.0;
  if (aft > -0.6) {
    float width = 0.12 + 0.05 * aft;
    float from = (away - 0.13 * max(aft, 0.0)) / width;
    float line = exp(-from * from) * exp(-max(aft, 0.0) * 0.09);
    float skin = exp(-max(away, 0.0) * 5.0) * (1.0 - smoothstep(-0.5, 0.5, end));
    stirred = (line + 0.8 * skin) * smoothstep(-0.6, 0.5, aft);
  }
  if (end > -1.5) {
    // The wake: its edges are never straight, and it fades until the sea is as it was.
    float wide = (uHull.y * 0.6 + 0.05 * end)
      * (0.6 + 0.5 * noise(sea * 0.5, 256.0) + 0.5 * noise(sea * 2.0, 1024.0));
    float wake = (1.0 - smoothstep(wide * 0.35, wide * 1.15, abs(q.x)))
      * smoothstep(-1.5, 0.3, end) * exp(-max(end, 0.0) / (3.0 + 6.0 * speed));
    stirred = max(stirred, wake);
  }
  stirred = clamp(stirred * strong, 0.0, 1.0);
  // Foam tears into threads with holes between them, and the less there is, the more it is
  // torn. From afar the finest grains would only flicker.
  float froth = grain;
  if (stirred > 0.01) {
    float thread = 1.0 - abs(2.0 * noise(sea * 3.0 + 2.0 * grain, 1536.0) - 1.0);
    float finest = mix(noise(sea * 20.0, 10240.0), 0.5, smoothstep(0.02, 0.1, pixel));
    float torn = 0.4 * grain + 0.35 * thread + 0.25 * finest;
    float hole = mix(0.82, 0.2, stirred);
    foam += smoothstep(hole, hole + 0.24, torn);
    froth = mix(grain, torn, smoothstep(0.01, 0.1, stirred));
    // The air in the water makes it lighter around the foam.
    light += vec3(0.02, 0.1, 0.1) * (0.1 + 0.9 * uDay) * stirred * (1.0 - mirror);
  }
  foam = clamp(foam, 0.0, 1.0);
  vec3 white = (uHorizon * 1.05 + uSunColor * (0.25 + 0.3 * max(uSun.y, 0.0)));
  light = mix(light, white * (0.72 + 0.45 * froth), foam * 0.9);
  float solid = mix(0.86, 1.0, clamp(mirror * 1.5 + foam, 0.0, 1.0));
  if (below) {
    light = mix(deep() * 4.0, light, 0.35);
    solid = 0.8;
  }
  color = vec4(film(mist(light, vPlace)), solid);
}`;

const BOAT_VERTEX = `${HEADER}
in vec3 aPlace, aNormal, aColor;
in float aLook;
uniform mat4 uCamera, uModel;
out vec3 vPlace, vNormal, vColor, vAboard;
flat out float vLook;
void main() {
  vec4 place = uModel * vec4(aPlace, 1.0);
  vPlace = place.xyz;
  vAboard = aPlace;
  vNormal = mat3(uModel) * aNormal;
  vColor = aColor;
  vLook = aLook;
  gl_Position = uCamera * place;
}`;

// The numbers of the looks are those of LOOK in scene-yacht.js.
const BOAT_FRAGMENT = `${HEADER}${LIGHT}
in vec3 vPlace, vNormal, vColor, vAboard;
flat in float vLook;
out vec4 color;
void main() {
  vec3 eye = normalize(uEye - vPlace);
  vec3 normal = normalize(vNormal);
  if (vLook > 4.5) normal = normalize(cross(dFdx(vPlace), dFdy(vPlace)));
  if (dot(normal, eye) < 0.0) normal = -normal;
  vec3 base = vColor;
  float shine = 0.25;
  if (vLook > 0.5 && vLook < 1.5) {
    // The antifouling, with the boot top above it.
    float line = vAboard.y;
    float soft = max(fwidth(line), 0.002);
    vec3 under = vec3(0.07, 0.13, 0.26);
    base = mix(under, base, smoothstep(0.1, 0.1 + soft, line));
    base = mix(base, under * 1.3,
      smoothstep(0.15, 0.15 + soft, line) * (1.0 - smoothstep(0.24, 0.24 + soft, line)));
    shine = 0.6;
  } else if (vLook > 2.5 && vLook < 3.5) {
    shine = 1.5;
  } else if (vLook > 3.5 && vLook < 4.5) {
    base *= 0.86 + 0.14 * smoothstep(0.08, 0.16, abs(fract(vAboard.x * 18.0) - 0.5));
  }
  float sun = dot(normal, uSun);
  float direct = max(sun, 0.0);
  vec3 around = mix(deep() * 2.0 + uHorizon * 0.12, mix(uHorizon, uZenith, 0.35),
    0.5 + 0.5 * normal.y);
  vec3 light = base * (around * 0.75 + uSunColor * direct * 0.75);
  if (vLook > 1.5 && vLook < 2.5) {
    // Light shines through the cloth; the seams run across it.
    light += base * uSunColor * max(-sun, 0.0) * 0.42;
    float seam = abs(fract((vAboard.y + vAboard.z * 0.12) / 1.3) - 0.5);
    light *= 1.0 - 0.1 * (1.0 - smoothstep(0.0, 0.012 + fwidth(vAboard.y), seam));
  }
  vec3 halfway = normalize(eye + uSun);
  float mirror = 0.03 + 0.5 * pow(1.0 - clamp(dot(normal, eye), 0.0, 1.0), 5.0);
  vec3 back = reflect(-eye, normal);
  light += shine * mirror * (back.y > 0.0 ? sky(back) : deep() * 2.0);
  light += shine * uSunColor * pow(direct > 0.0 ? max(dot(normal, halfway), 0.0) : 0.0, 90.0);
  if (uEye.y < 0.0) {
    // Below the water the light comes from the surface, and a little from everywhere.
    float above = 0.5 + 0.5 * normal.y;
    light = (base + 0.02) * vec3(0.55, 1.0, 1.05) * (0.15 + 0.85 * uDay)
      * (0.45 + 0.9 * above + 0.35 * abs(dot(normal, eye)));
  } else if (vPlace.y < 0.0) {
    light = mix(deep() * 2.0, light, exp(vPlace.y * 0.35));
  }
  color = vec4(film(mist(light, vPlace)), 1.0);
}`;

const DROP_VERTEX = `${HEADER}
in vec3 aPlace;
in float aSize;
in vec4 aColor;
in vec3 aMotion;
in float aLook;
uniform mat4 uCamera;
uniform vec3 uRight, uUp;
uniform float uPixels;
out vec2 vAt;
out vec4 vColor;
flat out float vLook;
void main() {
  vec2 corner = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0 - 1.0;
  float pixel = (uCamera * vec4(aPlace, 1.0)).w / uPixels;
  float size = max(aSize, 0.6 * pixel);
  vec2 across = vec2(1, 0);
  float longer = 0.0;
  vAt = corner;
  vColor = aColor;
  vLook = aLook;
  if (aLook < 0.0) {
    // A drop is a line along its way; one which is smaller than a pixel is fainter.
    vec2 way = vec2(dot(aMotion, uRight), dot(aMotion, uUp));
    longer = 0.5 * length(way);
    if (longer > 0.0001) across = normalize(way);
    vColor.a *= clamp(aSize / size, 0.0, 1.0);
  } else if (aLook < 0.5) {
    // A light does not fill the picture when it is near.
    size = min(size, 32.0 * pixel);
  } else {
    // Every piece of mist lies in another way.
    float angle = aLook * ${CIRCLE};
    across = vec2(cos(angle), sin(angle));
  }
  vec2 offset = across * corner.x * (size + longer)
    + vec2(-across.y, across.x) * corner.y * size;
  gl_Position = uCamera * vec4(aPlace + uRight * offset.x + uUp * offset.y, 1.0);
}`;

const DROP_FRAGMENT = `${HEADER}${LIGHT}${NOISE}
in vec2 vAt;
in vec4 vColor;
flat in float vLook;
out vec4 color;
void main() {
  float away = length(vAt);
  if (away > 1.0) discard;
  float soft = 1.0 - smoothstep(0.1, 1.0, away);
  if (vLook > -0.5 && vLook < 0.5) {
    color = vec4(vColor.rgb, vColor.a * soft);
    return;
  }
  // About the white of the foam.
  vec3 white = uHorizon * 1.05 + uSunColor * (0.25 + 0.3 * max(uSun.y, 0.0));
  if (vLook > 0.5) {
    // Torn mist: holes which grow while it gets older, and fine grains.
    vec2 at = vAt * 2.2 + vLook * 97.0;
    float torn = 0.6 * noise(at, 512.0) + 0.4 * noise(at * 2.7, 512.0);
    float grain = noise(at * 9.0, 2048.0);
    float hole = mix(0.28, 0.5, vColor.z);
    soft *= smoothstep(hole, hole + 0.3, torn) * (0.45 + 0.9 * grain);
  }
  color = vec4(film(white), clamp(vColor.a * soft, 0.0, 1.0));
}`;

const PROGRAMS = {
  sky: [SKY_VERTEX, SKY_FRAGMENT],
  sea: [SEA_VERTEX, SEA_FRAGMENT],
  boat: [BOAT_VERTEX, BOAT_FRAGMENT],
  drops: [DROP_VERTEX, DROP_FRAGMENT],
};

const createProgram = (gl, sources) => {
  const program = gl.createProgram();
  const shaders = sources.map((source, index) => {
    const shader = gl.createShader(
      index === 0 ? gl.VERTEX_SHADER : gl.FRAGMENT_SHADER
    );
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    return shader;
  });
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    const reasons = shaders.map((shader) => gl.getShaderInfoLog(shader));
    throw new Error([gl.getProgramInfoLog(program), ...reasons].join("\n"));
  }
  for (const shader of shaders) gl.deleteShader(shader);
  const places = {};
  const count = gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS);
  for (let index = 0; index < count; index++) {
    const { name, type } = gl.getActiveUniform(program, index);
    places[name.replace("[0]", "")] = [
      gl.getUniformLocation(program, name),
      type,
    ];
  }
  const set = (values) => {
    for (const [name, value] of Object.entries(values)) {
      if (!places[name]) continue;
      const [place, type] = places[name];
      if (type === gl.FLOAT_MAT4) gl.uniformMatrix4fv(place, false, value);
      else if (type === gl.FLOAT_VEC4) gl.uniform4fv(place, value);
      else if (type === gl.FLOAT_VEC3) gl.uniform3fv(place, value);
      else if (type === gl.FLOAT_VEC2) gl.uniform2fv(place, value);
      else gl.uniform1fv(place, value.length === undefined ? [value] : value);
    }
  };
  const use = (values) => {
    gl.useProgram(program);
    set(values);
  };
  return { program, use, set };
};

// The sea is a round net around the boat, with small triangles nearby.
const createNet = (rings, sectors) => {
  const growth = (FAR / 0.5) ** (1 / rings);
  const places = [0, 0];
  const indices = [];
  for (let ring = 0; ring <= rings; ring++) {
    const away = 0.5 * growth ** ring;
    for (let sector = 0; sector < sectors; sector++) {
      const angle = ((sector + (ring % 2) / 2) / sectors) * CIRCLE;
      places.push(Math.cos(angle) * away, Math.sin(angle) * away);
      const next = (sector + 1) % sectors;
      const a = 1 + ring * sectors + sector;
      const b = 1 + ring * sectors + next;
      if (ring === 0) indices.push(0, a, b);
      if (ring < rings) {
        indices.push(a, a + sectors, b, b, a + sectors, b + sectors);
      }
    }
  }
  return {
    places: new Float32Array(places),
    indices: new Uint32Array(indices),
    spacing: Math.max(growth - 1, CIRCLE / sectors),
  };
};

export const createRenderer = (canvas, parts, sails) => {
  const gl = canvas.getContext("webgl2", {
    alpha: false,
    antialias: true,
    powerPreference: "low-power",
  });
  if (!gl) return null;
  // The browser gives the memory back at once, and not when it happens to clean up.
  const remove = () => gl.getExtension("WEBGL_lose_context")?.loseContext();
  let programs = null;
  try {
    programs = Object.fromEntries(
      Object.entries(PROGRAMS).map(([name, sources]) => [
        name,
        createProgram(gl, sources),
      ])
    );
  } catch {
    // A driver which cannot handle the shaders.
    remove();
    return null;
  }

  const createArray = (program, data, layout, indices, usage, each = 0) => {
    const array = gl.createVertexArray();
    gl.bindVertexArray(array);
    const buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, usage ?? gl.STATIC_DRAW);
    const width = layout.reduce((sum, [, size]) => sum + size, 0);
    let start = 0;
    for (const [name, size] of layout) {
      const place = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(place);
      gl.vertexAttribPointer(
        place,
        size,
        gl.FLOAT,
        false,
        width * 4,
        start * 4
      );
      // With "each", the values are for a whole shape and not for one corner.
      gl.vertexAttribDivisor(place, each);
      start += size;
    }
    let order = null;
    if (indices) {
      order = gl.createBuffer();
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, order);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    }
    gl.bindVertexArray(null);
    const remove = () => {
      gl.deleteVertexArray(array);
      gl.deleteBuffer(buffer);
      gl.deleteBuffer(order);
    };
    return { array, buffer, count: indices?.length ?? 0, remove };
  };

  const BOAT_LAYOUT = [
    ["aPlace", 3],
    ["aNormal", 3],
    ["aColor", 3],
    ["aLook", 1],
  ];
  const solids = Object.fromEntries(
    Object.entries(parts)
      .filter(([, part]) => part.vertices)
      .map(([name, { vertices, indices }]) => [
        name,
        createArray(programs.boat.program, vertices, BOAT_LAYOUT, indices),
      ])
  );
  const cloth = createArray(
    programs.boat.program,
    sails.vertices,
    BOAT_LAYOUT,
    sails.indices,
    gl.DYNAMIC_DRAW
  );
  const drops = createArray(
    programs.drops.program,
    new Float32Array(MAX_DROPS * DROP_SIZE),
    [
      ["aPlace", 3],
      ["aSize", 1],
      ["aColor", 4],
      ["aMotion", 3],
      ["aLook", 1],
    ],
    null,
    gl.DYNAMIC_DRAW,
    1
  );
  // A triangle which covers the picture needs no data.
  const nothing = gl.createVertexArray();
  let net = null;
  let spacing = 1;

  const setDetail = ([rings, sectors]) => {
    net?.remove();
    const shape = createNet(rings, sectors);
    ({ spacing } = shape);
    net = createArray(
      programs.sea.program,
      shape.places,
      [["aPlace", 2]],
      shape.indices
    );
  };

  const fill = (target, data) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, target.buffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
  };
  const drawArray = ({ array, count }) => {
    gl.bindVertexArray(array);
    gl.drawElements(gl.TRIANGLES, count, gl.UNSIGNED_INT, 0);
  };

  // Everything in the picture: the values for the shaders, and what there is to draw.
  const draw = ({
    values,
    model,
    movable,
    sailVertices,
    dropData,
    dropCount,
  }) => {
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    gl.disable(gl.DEPTH_TEST);
    programs.sky.use(values);
    gl.bindVertexArray(nothing);
    gl.drawArrays(gl.TRIANGLES, 0, 3);

    gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    programs.boat.use({ ...values, uModel: model });
    drawArray(solids.fixed);
    for (const [name, move] of movable) {
      programs.boat.set({ uModel: move ? multiply(model, move) : model });
      drawArray(solids[name]);
    }
    if (sailVertices) {
      programs.boat.set({ uModel: model });
      fill(cloth, sailVertices);
      drawArray(cloth);
    }

    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    programs.sea.use({ ...values, uSpacing: spacing });
    drawArray(net);
    if (dropCount > 0) {
      gl.depthMask(false);
      fill(drops, dropData.subarray(0, dropCount * DROP_SIZE));
      programs.drops.use(values);
      gl.bindVertexArray(drops.array);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, dropCount);
      gl.depthMask(true);
    }
    gl.bindVertexArray(null);
  };

  return { draw, setDetail, remove };
};
