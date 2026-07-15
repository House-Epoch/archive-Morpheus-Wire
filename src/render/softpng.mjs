/**
 * Deterministic soft preview renderer for Scene IR + compiled K shots.
 * Produces low-RAM representative PNGs without WebGL (server / CI safe).
 */
import { encodePngRgba, pngSha256 } from './png.mjs';
import {
  buildEnvelopeWallCutaway,
  primitiveHiddenForShotPolicy,
} from '../../public/cutaway-policy.js';
import {
  primitiveBounds,
  primitiveLocalSize,
  rotationMatrix,
  summarizePrimitiveBounds,
  summarizeSceneMeasurements,
} from '../spatial/measurement.mjs';

export const SOFTPNG_TIME_PALETTES = Object.freeze({
  dawn: Object.freeze({
    skyTop: Object.freeze([54, 62, 94]),
    skyBottom: Object.freeze([218, 148, 112]),
    tint: Object.freeze([255, 224, 205]),
    ambient: 0.48,
    diffuse: 0.5,
    accent: Object.freeze([255, 193, 118]),
    ground: Object.freeze([159, 111, 82]),
  }),
  day: Object.freeze({
    skyTop: Object.freeze([92, 157, 218]),
    skyBottom: Object.freeze([210, 229, 238]),
    tint: Object.freeze([255, 255, 248]),
    ambient: 0.6,
    diffuse: 0.5,
    accent: Object.freeze([246, 183, 74]),
    ground: Object.freeze([157, 173, 133]),
  }),
  dusk: Object.freeze({
    skyTop: Object.freeze([42, 42, 78]),
    skyBottom: Object.freeze([187, 102, 79]),
    tint: Object.freeze([255, 198, 165]),
    ambient: 0.42,
    diffuse: 0.46,
    accent: Object.freeze([255, 166, 91]),
    ground: Object.freeze([123, 82, 72]),
  }),
  night: Object.freeze({
    skyTop: Object.freeze([14, 23, 43]),
    skyBottom: Object.freeze([39, 54, 79]),
    tint: Object.freeze([225, 235, 255]),
    // Static previews cannot reproduce the interactive renderer's practical
    // lights.  Use photographic moon/fill exposure so materials and roads
    // remain reviewable without turning night into day.
    ambient: 0.62,
    diffuse: 0.44,
    accent: Object.freeze([235, 188, 91]),
    ground: Object.freeze([57, 69, 78]),
  }),
});

function parseColor(hex, fallback = [120, 130, 140]) {
  if (typeof hex !== 'string') return fallback;
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return fallback;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function resolvedPalette(timeOfDay) {
  return SOFTPNG_TIME_PALETTES[timeOfDay] ?? SOFTPNG_TIME_PALETTES.day;
}

function clampByte(value) {
  return Math.max(0, Math.min(255, Math.round(value)));
}

function fillBackground(rgba, w, h, palette) {
  const denominator = Math.max(1, h - 1);
  for (let y = 0; y < h; y += 1) {
    const t = y / denominator;
    const eased = t * t * (3 - 2 * t);
    const color = palette.skyTop.map((component, index) =>
      clampByte(component + (palette.skyBottom[index] - component) * eased),
    );
    for (let x = 0; x < w; x += 1) {
      const offset = (y * w + x) * 4;
      rgba[offset] = color[0];
      rgba[offset + 1] = color[1];
      rgba[offset + 2] = color[2];
      rgba[offset + 3] = 255;
    }
  }
}

function lookAtBasis(eye, look) {
  const zx = eye[0] - look[0];
  const zy = eye[1] - look[1];
  const zz = eye[2] - look[2];
  const zl = Math.hypot(zx, zy, zz) || 1;
  const z = [zx / zl, zy / zl, zz / zl];
  // up
  const up = [0, 1, 0];
  let xx = up[1] * z[2] - up[2] * z[1];
  let xy = up[2] * z[0] - up[0] * z[2];
  let xz = up[0] * z[1] - up[1] * z[0];
  let xl = Math.hypot(xx, xy, xz);
  if (xl < 1e-6) {
    xx = 1;
    xy = 0;
    xz = 0;
    xl = 1;
  }
  const x = [xx / xl, xy / xl, xz / xl];
  const y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]];
  return { x, y, z };
}

function cameraSpacePoint(p, eye, basis) {
  const dx = p[0] - eye[0];
  const dy = p[1] - eye[1];
  const dz = p[2] - eye[2];
  const cx = dx * basis.x[0] + dy * basis.x[1] + dz * basis.x[2];
  const cy = dx * basis.y[0] + dy * basis.y[1] + dz * basis.y[2];
  const cz = dx * basis.z[0] + dy * basis.z[1] + dz * basis.z[2]; // camera forward is -z in lookAt; we used eye-look so +cz is behind look direction from eye toward -look... 
  // With z = normalize(eye-look), points in front of camera have negative view-space z if standard.
  // We want depth positive in front: use -cz as depth.
  return { cx, cy, depth: -cz };
}

function projectCameraPoint({ cx, cy, depth }, fovDeg, aspect, w, h) {
  if (depth <= 0.05) return null;
  const f = 1 / Math.tan(((fovDeg || 48) * Math.PI) / 360);
  const ndcX = (cx * f) / (aspect * depth);
  const ndcY = (cy * f) / depth;
  const sx = (ndcX * 0.5 + 0.5) * w;
  const sy = (-ndcY * 0.5 + 0.5) * h;
  return { x: sx, y: sy, depth };
}

function projectPoint(p, eye, basis, fovDeg, aspect, w, h) {
  return projectCameraPoint(cameraSpacePoint(p, eye, basis), fovDeg, aspect, w, h);
}

/** Clip a face against the camera near plane before perspective projection. */
function clipPolygonNear(vertices, near = 0.05) {
  if (!vertices.length) return [];
  const clipped = [];
  let previous = vertices.at(-1);
  let previousInside = previous.depth > near;
  for (const current of vertices) {
    const currentInside = current.depth > near;
    if (currentInside !== previousInside) {
      const denominator = current.depth - previous.depth;
      const t = Math.abs(denominator) < 1e-9 ? 0 : (near - previous.depth) / denominator;
      clipped.push({
        cx: previous.cx + (current.cx - previous.cx) * t,
        cy: previous.cy + (current.cy - previous.cy) * t,
        // Keep the generated vertex just inside the accepted projection range.
        depth: near + 1e-6,
      });
    }
    if (currentInside) clipped.push(current);
    previous = current;
    previousInside = currentInside;
  }
  return clipped;
}

function clampSegments(value, fallback = 10, minimum = 6) {
  const numeric = Number(value);
  return Math.max(minimum, Math.min(16, Number.isFinite(numeric) ? Math.round(numeric) : fallback));
}

function primitiveHalfSize(primitive) {
  const size = primitiveLocalSize(primitive);
  const authoritative = Array.isArray(primitive.size)
    && primitive.size.length === 3
    && primitive.size.every((component) => Number.isFinite(component) && component > 0);
  const scale = !authoritative && Array.isArray(primitive.scale) && primitive.scale.length === 3
    ? primitive.scale.map((component) => Math.abs(Number(component)) || 1)
    : [1, 1, 1];
  return size.map((component, index) => (component * scale[index]) / 2);
}

function boxMesh([hx, hy, hz]) {
  return {
    vertices: [
      [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
      [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz],
    ],
    faces: [
      [0, 3, 2, 1], [4, 5, 6, 7], [0, 4, 7, 3],
      [1, 2, 6, 5], [0, 1, 5, 4], [3, 7, 6, 2],
    ],
  };
}

function sphereMesh([hx, hy, hz], segments) {
  const latitudeBands = Math.max(4, Math.floor(segments / 2));
  const vertices = [[0, -hy, 0]];
  for (let latitude = 1; latitude < latitudeBands; latitude += 1) {
    const angle = -Math.PI / 2 + (latitude * Math.PI) / latitudeBands;
    const ring = Math.cos(angle);
    for (let longitude = 0; longitude < segments; longitude += 1) {
      const theta = (longitude * Math.PI * 2) / segments;
      vertices.push([Math.cos(theta) * hx * ring, Math.sin(angle) * hy, Math.sin(theta) * hz * ring]);
    }
  }
  const top = vertices.length;
  vertices.push([0, hy, 0]);
  const faces = [];
  for (let longitude = 0; longitude < segments; longitude += 1) {
    faces.push([0, 1 + longitude, 1 + ((longitude + 1) % segments)]);
  }
  for (let latitude = 0; latitude < latitudeBands - 2; latitude += 1) {
    const row = 1 + latitude * segments;
    const next = row + segments;
    for (let longitude = 0; longitude < segments; longitude += 1) {
      const right = (longitude + 1) % segments;
      faces.push([row + longitude, next + longitude, next + right, row + right]);
    }
  }
  const lastRow = 1 + (latitudeBands - 2) * segments;
  for (let longitude = 0; longitude < segments; longitude += 1) {
    faces.push([lastRow + longitude, top, lastRow + ((longitude + 1) % segments)]);
  }
  return { vertices, faces };
}

function cylinderMesh([hx, hy, hz], segments, cone = false) {
  const vertices = [];
  for (let index = 0; index < segments; index += 1) {
    const angle = (index * Math.PI * 2) / segments;
    vertices.push([Math.cos(angle) * hx, -hy, Math.sin(angle) * hz]);
  }
  const bottomCenter = vertices.length;
  vertices.push([0, -hy, 0]);
  const topStart = vertices.length;
  if (cone) {
    vertices.push([0, hy, 0]);
  } else {
    for (let index = 0; index < segments; index += 1) {
      const angle = (index * Math.PI * 2) / segments;
      vertices.push([Math.cos(angle) * hx, hy, Math.sin(angle) * hz]);
    }
    vertices.push([0, hy, 0]);
  }
  const faces = [];
  for (let index = 0; index < segments; index += 1) {
    const next = (index + 1) % segments;
    faces.push([bottomCenter, next, index]);
    if (cone) faces.push([index, next, topStart]);
    else faces.push([index, next, topStart + next, topStart + index]);
  }
  if (!cone) {
    const topCenter = topStart + segments;
    for (let index = 0; index < segments; index += 1) {
      const next = (index + 1) % segments;
      faces.push([topCenter, topStart + index, topStart + next]);
    }
  }
  return { vertices, faces };
}

// The preview ground deliberately has no thickness. A shallow box exposes
// its near vertical side in low exterior views, which can visually swallow a
// close subject even though the actual site is flat.
function planeMesh([hx, , hz]) {
  return {
    vertices: [
      [-hx, 0, -hz], [hx, 0, -hz], [hx, 0, hz], [-hx, 0, hz],
    ],
    faces: [[0, 1, 2, 3]],
  };
}

function primitiveMesh(primitive) {
  const half = primitiveHalfSize(primitive);
  const segments = clampSegments(
    primitive.segments,
    primitive.shape === 'sphere' ? 12 : 10,
    primitive.shape === 'sphere' ? 6 : 3,
  );
  if (primitive.shape === 'sphere') return sphereMesh(half, segments);
  if (primitive.shape === 'cylinder') return cylinderMesh(half, segments, false);
  if (primitive.shape === 'cone') return cylinderMesh(half, segments, true);
  if (primitive.shape === 'plane') return planeMesh(half);
  return boxMesh(half);
}

function transformPoint(local, position, matrix) {
  return [
    position[0] + matrix[0][0] * local[0] + matrix[0][1] * local[1] + matrix[0][2] * local[2],
    position[1] + matrix[1][0] * local[0] + matrix[1][1] * local[1] + matrix[1][2] * local[2],
    position[2] + matrix[2][0] * local[0] + matrix[2][1] * local[1] + matrix[2][2] * local[2],
  ];
}

function faceNormal(a, b, c) {
  const ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const ac = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
  const normal = [
    ab[1] * ac[2] - ab[2] * ac[1],
    ab[2] * ac[0] - ab[0] * ac[2],
    ab[0] * ac[1] - ab[1] * ac[0],
  ];
  const length = Math.hypot(...normal) || 1;
  return normal.map((component) => component / length);
}

const LIGHT_DIRECTION = Object.freeze([-0.431, 0.862, 0.274]);

function shadedColor(base, palette, normal, depth) {
  const diffuse = Math.abs(
    normal[0] * LIGHT_DIRECTION[0]
      + normal[1] * LIGHT_DIRECTION[1]
      + normal[2] * LIGHT_DIRECTION[2],
  );
  const distanceFade = Math.max(0.58, Math.min(1, 1.08 - depth * 0.006));
  const light = Math.min(1.16, (palette.ambient + palette.diffuse * diffuse) * distanceFade);
  return base.map((component, index) =>
    clampByte(component * (palette.tint[index] / 255) * light),
  );
}

function blendPixel(rgba, zbuf, w, h, x, y, depth, color, alpha, stats) {
  if (x < 0 || x >= w || y < 0 || y >= h || !Number.isFinite(depth) || depth <= 0.05) return;
  const pixel = y * w + x;
  if (depth >= zbuf[pixel]) return;
  zbuf[pixel] = depth;
  const offset = pixel * 4;
  rgba[offset] = clampByte(rgba[offset] * (1 - alpha) + color[0] * alpha);
  rgba[offset + 1] = clampByte(rgba[offset + 1] * (1 - alpha) + color[1] * alpha);
  rgba[offset + 2] = clampByte(rgba[offset + 2] * (1 - alpha) + color[2] * alpha);
  rgba[offset + 3] = 255;
  stats.pixelWrites += 1;
}

function edge(a, b, x, y) {
  return (x - a.x) * (b.y - a.y) - (y - a.y) * (b.x - a.x);
}

function rasterizeTriangle(rgba, zbuf, w, h, triangle, color, alpha, stats) {
  const [a, b, c] = triangle;
  if (!a || !b || !c) return;
  const area = edge(a, b, c.x, c.y);
  if (!Number.isFinite(area) || Math.abs(area) < 1e-6) return;
  const minX = Math.max(0, Math.floor(Math.min(a.x, b.x, c.x)));
  const maxX = Math.min(w - 1, Math.ceil(Math.max(a.x, b.x, c.x)));
  const minY = Math.max(0, Math.floor(Math.min(a.y, b.y, c.y)));
  const maxY = Math.min(h - 1, Math.ceil(Math.max(a.y, b.y, c.y)));
  if (minX > maxX || minY > maxY) return;
  for (let y = minY; y <= maxY; y += 1) {
    for (let x = minX; x <= maxX; x += 1) {
      const px = x + 0.5;
      const py = y + 0.5;
      const wa = edge(b, c, px, py) / area;
      const wb = edge(c, a, px, py) / area;
      const wc = 1 - wa - wb;
      if (wa < -1e-7 || wb < -1e-7 || wc < -1e-7) continue;
      const depth = wa * a.depth + wb * b.depth + wc * c.depth;
      blendPixel(rgba, zbuf, w, h, x, y, depth, color, alpha, stats);
    }
  }
  stats.triangles += 1;
}

function rasterizeLine(rgba, zbuf, w, h, a, b, color, alpha, stats) {
  if (!a || !b) return;
  const steps = Math.max(1, Math.ceil(Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y))));
  for (let step = 0; step <= steps; step += 1) {
    const t = step / steps;
    const x = Math.round(a.x + (b.x - a.x) * t);
    const y = Math.round(a.y + (b.y - a.y) * t);
    const depth = a.depth + (b.depth - a.depth) * t;
    blendPixel(rgba, zbuf, w, h, x, y, depth, color, alpha, stats);
  }
  stats.wireEdges += 1;
}

function drawPrimitive(rgba, zbuf, w, h, primitive, eye, basis, fov, palette, stats) {
  const mesh = primitiveMesh(primitive);
  const position = Array.isArray(primitive.position) ? primitive.position : [0, 0, 0];
  const matrix = rotationMatrix(primitive.rotation);
  const world = mesh.vertices.map((vertex) => transformPoint(vertex, position, matrix));
  const viewSpace = world.map((point) => cameraSpacePoint(point, eye, basis));
  const base = parseColor(primitive.color);
  const alpha = Math.max(0, Math.min(1, Number(primitive.opacity ?? 1)));
  const shape = ['sphere', 'cylinder', 'cone', 'plane'].includes(primitive.shape) ? primitive.shape : 'box';
  stats.shapes[shape] = (stats.shapes[shape] ?? 0) + 1;
  if (alpha <= 0) return;

  for (const face of mesh.faces) {
    if (face.length < 3) continue;
    const clippedView = clipPolygonNear(face.map((index) => viewSpace[index]));
    if (clippedView.length < 3) continue;
    const projected = clippedView.map((point) => projectCameraPoint(point, fov, w / h, w, h));
    if (projected.some((point) => !point)) continue;
    const normal = faceNormal(world[face[0]], world[face[1]], world[face[2]]);
    const averageDepth = projected.reduce((sum, point) => sum + point.depth, 0) / projected.length;
    const color = shadedColor(base, palette, normal, averageDepth);
    if (primitive.wireframe) {
      for (let index = 0; index < projected.length; index += 1) {
        rasterizeLine(
          rgba,
          zbuf,
          w,
          h,
          projected[index],
          projected[(index + 1) % projected.length],
          color,
          Math.max(0.35, alpha),
          stats,
        );
      }
      continue;
    }
    for (let index = 1; index < projected.length - 1; index += 1) {
      rasterizeTriangle(
        rgba,
        zbuf,
        w,
        h,
        [projected[0], projected[index], projected[index + 1]],
        color,
        alpha,
        stats,
      );
    }
  }
}

function previewGround(bounds, palette, eye) {
  if (bounds.empty || !bounds.center || !bounds.min) return null;
  const cameraOffsetM = Math.hypot(
    eye[0] - bounds.center[0],
    eye[1] - bounds.center[1],
    eye[2] - bounds.center[2],
  );
  // Cover the camera's ground-facing frustum as well as the scene. This
  // avoids a horizon seam for regional framing without adding box side walls.
  const span = Math.max(32, bounds.horizontalDiagonalM * 3, bounds.size[1] * 4, cameraOffsetM * 4);
  const hex = '#' + palette.ground.map((component) => component.toString(16).padStart(2, '0')).join('');
  return {
    id: '__soft_preview_ground__',
    shape: 'plane',
    size: [span, 0.01, span],
    position: [bounds.center[0], bounds.min[1] - 0.01, bounds.center[2]],
    rotation: [0, 0, 0],
    color: hex,
    opacity: 1,
    wireframe: false,
  };
}

function snapshotAudit(rasterization, visiblePrimitiveCount, hiddenPrimitiveCount, width, height) {
  const totalPixels = Math.max(1, width * height);
  const objectPixelWriteRatio = Math.min(1, rasterization.pixelWrites / totalPixels);
  const groundPixelWriteRatio = Math.min(1, (rasterization.ground?.pixelWrites ?? 0) / totalPixels);
  const notices = [];
  if (!visiblePrimitiveCount) notices.push('no-visible-primitives');
  if (visiblePrimitiveCount && !rasterization.pixelWrites) notices.push('visible-geometry-did-not-rasterize');
  if (visiblePrimitiveCount && objectPixelWriteRatio > 0 && objectPixelWriteRatio < 0.002) {
    notices.push('very-low-object-raster-activity');
  }
  return {
    status: notices.length ? 'attention' : 'rendered',
    notices,
    visiblePrimitiveCount,
    hiddenPrimitiveCount,
    objectPixelWriteRatio,
    groundPixelWriteRatio,
  };
}

/**
 * Render one camera shot to PNG buffer.
 */
export function renderShotPng(scene, shot, options = {}) {
  const w = Math.max(64, Math.min(1280, options.width ?? 640));
  const h = Math.max(48, Math.min(720, options.height ?? 360));
  const rgba = new Uint8ClampedArray(w * h * 4);
  const zbuf = new Float32Array(w * h);
  zbuf.fill(Infinity);
  const timeOfDay = Object.hasOwn(SOFTPNG_TIME_PALETTES, scene.timeOfDay) ? scene.timeOfDay : 'day';
  const palette = resolvedPalette(timeOfDay);
  fillBackground(rgba, w, h, palette);
  const eye = shot.eye || [20, 15, 20];
  const look = shot.look || [0, 0, 0];
  const fov = shot.fov || 48;
  const basis = lookAtBasis(eye, look);
  const sceneBounds = summarizePrimitiveBounds(scene.primitives);
  const wallCutaway = buildEnvelopeWallCutaway(shot, scene.anchorPositions);
  let hiddenPrimitiveCount = 0;
  const primitives = [...(scene.primitives || [])].filter((primitive) => {
    if (primitive.visible === false) return false;
    const hidden = primitiveHiddenForShotPolicy(primitive, shot, {
      cutaway: wallCutaway,
      bounds: primitive.role === 'wall' ? primitiveBounds(primitive) : null,
    });
    if (hidden) hiddenPrimitiveCount += 1;
    return !hidden;
  });
  // Painter-ish: sort by distance of center
  primitives.sort((a, b) => {
    const ac = a.position;
    const bc = b.position;
    const da = Math.hypot(ac[0] - eye[0], ac[1] - eye[1], ac[2] - eye[2]);
    const db = Math.hypot(bc[0] - eye[0], bc[1] - eye[1], bc[2] - eye[2]);
    return db - da;
  });
  const rasterization = {
    triangles: 0,
    wireEdges: 0,
    pixelWrites: 0,
    shapes: {},
  };
  const ground = previewGround(sceneBounds, palette, eye);
  if (ground) {
    const groundRasterization = { triangles: 0, wireEdges: 0, pixelWrites: 0, shapes: {} };
    drawPrimitive(rgba, zbuf, w, h, ground, eye, basis, fov, palette, groundRasterization);
    rasterization.ground = groundRasterization;
  }
  for (const p of primitives) {
    drawPrimitive(rgba, zbuf, w, h, p, eye, basis, fov, palette, rasterization);
  }
  // Title strip
  const label = `${shot.operation || 'shot'}${shot.target ? '(' + shot.target + ')' : ''}`;
  // simple hash bar so different shots differ even if projected tiny
  let hsh = 0;
  for (let i = 0; i < label.length; i += 1) hsh = (hsh * 33 + label.charCodeAt(i)) >>> 0;
  for (let x = 0; x < Math.min(w, 8 + (hsh % 40)); x += 1) {
    const o = (4 * w + x) * 4;
    rgba[o] = palette.accent[0];
    rgba[o + 1] = palette.accent[1];
    rgba[o + 2] = palette.accent[2];
  }
  const png = encodePngRgba(w, h, rgba);
  const audit = snapshotAudit(rasterization, primitives.length, hiddenPrimitiveCount, w, h);
  return {
    width: w,
    height: h,
    bytes: png.length,
    sha256: pngSha256(png),
    png,
    operation: shot.operation,
    target: shot.target,
    time: shot.time ?? 0,
    macro: shot.macro ?? null,
    eye,
    look,
    fov,
    timeOfDay,
    backgroundPalette: {
      skyTop: [...palette.skyTop],
      skyBottom: [...palette.skyBottom],
    },
    rasterization: {
      ...rasterization,
      shapes: { ...rasterization.shapes },
    },
    hiddenPrimitiveCount,
    visiblePrimitiveCount: primitives.length,
    measurement: summarizeSceneMeasurements(scene),
    snapshotAudit: audit,
  };
}

/**
 * Build a storyboard from scene cameras (or a single fit shot).
 */
export function buildStoryboard(scene, options = {}) {
  const maxShots = options.maxShots ?? 12;
  const bounds = summarizePrimitiveBounds(scene.primitives);
  let shots = Array.isArray(scene.cameras) ? scene.cameras.filter((s) => s?.eye && s?.look) : [];
  if (!shots.length) {
    // Bounds-scaled default orbit; retain the legacy anchor centroid for empty scenes.
    const anchors = Object.values(scene.anchorPositions || {});
    let [cx, cy, cz] = bounds.center ?? [0, 1, 0];
    if (bounds.empty && anchors.length) {
      cx = anchors.reduce((sum, position) => sum + position[0], 0) / anchors.length;
      cy = anchors.reduce((sum, position) => sum + position[1], 0) / anchors.length;
      cz = anchors.reduce((sum, position) => sum + position[2], 0) / anchors.length;
    }
    const spanM = bounds.empty ? 12 : Math.max(1, bounds.horizontalDiagonalM, bounds.size[1]);
    const orbitM = Math.max(6, spanM * 1.2);
    const riseM = Math.max(4, bounds.empty ? 8 : bounds.size[1] * 0.75, orbitM * 0.45);
    shots = [
      {
        operation: 'wide',
        target: 'scene',
        time: 0,
        eye: [cx + orbitM * 0.72, cy + riseM, cz + orbitM * 0.72],
        look: [cx, cy, cz],
        fov: 50,
      },
    ];
  }
  shots = shots.slice(0, maxShots);
  const frames = shots.map((shot, index) => {
    const rendered = renderShotPng(scene, shot, options);
    return {
      index,
      operation: rendered.operation,
      target: rendered.target,
      time: rendered.time,
      macro: rendered.macro,
      width: rendered.width,
      height: rendered.height,
      bytes: rendered.bytes,
      sha256: rendered.sha256,
      eye: rendered.eye,
      look: rendered.look,
      fov: rendered.fov,
      timeOfDay: rendered.timeOfDay,
      rasterization: rendered.rasterization,
      visiblePrimitiveCount: rendered.visiblePrimitiveCount,
      hiddenPrimitiveCount: rendered.hiddenPrimitiveCount,
      measurement: rendered.measurement,
      snapshotAudit: rendered.snapshotAudit,
      // base64 for API transport (bounded by maxShots * resolution)
      pngBase64: rendered.png.toString('base64'),
    };
  });
  return {
    format: 'spatiallang-storyboard',
    formatVersion: '0.1.1',
    frameCount: frames.length,
    frames,
    hashes: frames.map((f) => f.sha256),
    measurement: summarizeSceneMeasurements(scene),
  };
}
