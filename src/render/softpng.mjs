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
  summarizePrimitiveBounds,
  summarizeSceneMeasurements,
} from '../spatial/measurement.mjs';

function parseColor(hex, fallback = [120, 130, 140]) {
  if (typeof hex !== 'string') return fallback;
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return fallback;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function drawableBounds(primitive) {
  return {
    ...primitiveBounds(primitive),
    color: parseColor(primitive.color),
  };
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

function projectPoint(p, eye, basis, fovDeg, aspect, w, h) {
  const dx = p[0] - eye[0];
  const dy = p[1] - eye[1];
  const dz = p[2] - eye[2];
  const cx = dx * basis.x[0] + dy * basis.x[1] + dz * basis.x[2];
  const cy = dx * basis.y[0] + dy * basis.y[1] + dz * basis.y[2];
  const cz = dx * basis.z[0] + dy * basis.z[1] + dz * basis.z[2]; // camera forward is -z in lookAt; we used eye-look so +cz is behind look direction from eye toward -look... 
  // With z = normalize(eye-look), points in front of camera have negative view-space z if standard.
  // We want depth positive in front: use -cz as depth.
  const depth = -cz;
  if (depth <= 0.05) return null;
  const f = 1 / Math.tan(((fovDeg || 48) * Math.PI) / 360);
  const ndcX = (cx * f) / (aspect * depth);
  const ndcY = (cy * f) / depth;
  const sx = (ndcX * 0.5 + 0.5) * w;
  const sy = (-ndcY * 0.5 + 0.5) * h;
  return { x: sx, y: sy, depth };
}

function drawBox(rgba, zbuf, w, h, bounds, eye, basis, fov) {
  const aspect = w / h;
  const corners = [];
  const [x0, y0, z0] = bounds.min;
  const [x1, y1, z1] = bounds.max;
  const raw = [
    [x0, y0, z0],
    [x1, y0, z0],
    [x0, y1, z0],
    [x1, y1, z0],
    [x0, y0, z1],
    [x1, y0, z1],
    [x0, y1, z1],
    [x1, y1, z1],
  ];
  for (const c of raw) {
    const p = projectPoint(c, eye, basis, fov, aspect, w, h);
    if (p) corners.push(p);
  }
  if (corners.length < 2) return;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  let avgD = 0;
  for (const c of corners) {
    minX = Math.min(minX, c.x);
    maxX = Math.max(maxX, c.x);
    minY = Math.min(minY, c.y);
    maxY = Math.max(maxY, c.y);
    avgD += c.depth;
  }
  avgD /= corners.length;
  // Expand slightly for thin features
  minX = Math.floor(minX);
  maxX = Math.ceil(maxX);
  minY = Math.floor(minY);
  maxY = Math.ceil(maxY);
  const [cr, cg, cb] = bounds.color;
  const alpha = bounds.wireframe ? 0.35 : Math.min(1, bounds.opacity);
  const shade = Math.max(0.35, Math.min(1, 1.2 - avgD * 0.02));
  const r = Math.round(cr * shade);
  const g = Math.round(cg * shade);
  const b = Math.round(cb * shade);
  for (let y = Math.max(0, minY); y <= Math.min(h - 1, maxY); y += 1) {
    for (let x = Math.max(0, minX); x <= Math.min(w - 1, maxX); x += 1) {
      // Soft ellipse fill inside AABB for rounder look
      const u = (x - (minX + maxX) * 0.5) / Math.max(1, (maxX - minX) * 0.5);
      const v = (y - (minY + maxY) * 0.5) / Math.max(1, (maxY - minY) * 0.5);
      if (u * u + v * v > 1.05 && !bounds.wireframe) continue;
      if (bounds.wireframe) {
        const edge =
          x <= minX + 1 ||
          x >= maxX - 1 ||
          y <= minY + 1 ||
          y >= maxY - 1;
        if (!edge) continue;
      }
      const i = y * w + x;
      if (avgD >= zbuf[i]) continue;
      zbuf[i] = avgD;
      const o = i * 4;
      const a = alpha;
      rgba[o] = Math.round(rgba[o] * (1 - a) + r * a);
      rgba[o + 1] = Math.round(rgba[o + 1] * (1 - a) + g * a);
      rgba[o + 2] = Math.round(rgba[o + 2] * (1 - a) + b * a);
      rgba[o + 3] = 255;
    }
  }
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
  // Background gradient
  for (let y = 0; y < h; y += 1) {
    const t = y / (h - 1);
    const r = Math.round(11 + t * 8);
    const g = Math.round(16 + t * 10);
    const b = Math.round(22 + t * 14);
    for (let x = 0; x < w; x += 1) {
      const o = (y * w + x) * 4;
      rgba[o] = r;
      rgba[o + 1] = g;
      rgba[o + 2] = b;
      rgba[o + 3] = 255;
    }
  }
  const eye = shot.eye || [20, 15, 20];
  const look = shot.look || [0, 0, 0];
  const fov = shot.fov || 48;
  const basis = lookAtBasis(eye, look);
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
  for (const p of primitives) {
    drawBox(rgba, zbuf, w, h, drawableBounds(p), eye, basis, fov);
  }
  // Title strip
  const label = `${shot.operation || 'shot'}${shot.target ? '(' + shot.target + ')' : ''}`;
  // simple hash bar so different shots differ even if projected tiny
  let hsh = 0;
  for (let i = 0; i < label.length; i += 1) hsh = (hsh * 33 + label.charCodeAt(i)) >>> 0;
  for (let x = 0; x < Math.min(w, 8 + (hsh % 40)); x += 1) {
    const o = (4 * w + x) * 4;
    rgba[o] = 240;
    rgba[o + 1] = 179;
    rgba[o + 2] = 90;
  }
  const png = encodePngRgba(w, h, rgba);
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
    hiddenPrimitiveCount,
    visiblePrimitiveCount: primitives.length,
    measurement: summarizeSceneMeasurements(scene),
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
