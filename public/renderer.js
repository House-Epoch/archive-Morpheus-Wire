import * as THREE from '/vendor/three.module.js';
import { GLTFLoader } from '/vendor/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkinnedModel } from '/vendor/examples/jsm/utils/SkeletonUtils.js';
import {
  buildEnvelopeWallCutaway,
  primitiveHiddenForShotPolicy,
} from './cutaway-policy.js';
import { groupOverlayCandidates, prioritizeOverlayCandidates } from './label-policy.js';
import {
  NAMED_CAST_CONTACT_CALIBRATION,
  NAMED_CAST_SKELETON_PRESET,
  NAMED_CAST_SKELETON_PRESET_VERSION,
  namedCastSeatVerticalOffset,
  resolveNamedCastSkeletonPose,
  selectNamedCastSupportSurface,
} from './named-cast-skeleton-preset.js';
import {
  summarizeWorldGlbSelection,
  WORLD_GLB_FORMAT,
  WORLD_GLB_FORMAT_VERSION,
} from './world-glb-export.js';

/**
 * SpatialLang Spatial3D renderer.
 *
 * Ported from SpatialLang.ai-prefix-form (worldloom viewer + camera_labels policy):
 * - semantic mesh registry (entity-owned primitives)
 * - camera-visible only labels (frustum + raycast ownership)
 * - name + description panels
 * - adaptive layout: direct leaders, or numbered dense rail when crowded
 *
 * Keeps the low-RAM profile: InstancedMesh beauty pass + 2D label canvas.
 */

const DEG = Math.PI / 180;
const Y_AXIS = new THREE.Vector3(0, 1, 0);
const X_AXIS = new THREE.Vector3(1, 0, 0);
const Z_AXIS = new THREE.Vector3(0, 0, 1);

const LABEL_PAD = 6;
const VIEW_INSET = 10;
const OVERLAY_DEBOUNCE_MS = 90;
const MARKER_PALETTE = ['#f0b429', '#5ec8f0', '#e07070', '#7dcea0', '#c39bd3', '#f5b041'];
const DEFAULT_FOV = 48;
const PROFILE_MAX_DEVICE_PIXEL_RATIO = 1.5;
const PROFILE_MAX_RENDER_PIXELS = 1920 * 1080;
const PROFILE_MAX_TEXTURE_DIMENSION = 2048;
const MIN_GROUND_SPAN_M = 180;
const MIN_CAMERA_FAR_M = 400;
const MIN_ORBIT_MAX_RADIUS_M = 160;
const MAX_GRID_DIVISIONS = 2048;
const FIRST_PERSON_NEAR_M = 0.05;
const SHADOW_DEPTH_BIAS_M = 0.01;
const NAMED_CAST_SEMANTIC_ID = 'actor.person.key_cast';
const NAMED_CAST_ASSET_URL = '/assets/named-cast-mannequin.glb';
const NAMED_CAST_ASSET_BYTES = 101336;
const NAMED_CAST_ASSET_INTEGRITY = 'sha256-6xpglwwkNRmwr8IDpLdYu6BEnIgG1tQMk+CGlMgT4n8=';
const NAMED_CAST_WALK_SAMPLE_S = 0.258;
const NAMED_CAST_RUN_SAMPLE_S = 0.16;
const ENVIRONMENT_PRESETS = Object.freeze({
  dawn: Object.freeze({
    background: '#5b5264', fog: '#86747b', ground: '#34343a', sky: '#ffe0c2', earth: '#514238', hemi: 2.05,
    key: '#ffd0a0', keyIntensity: 2.8, exposure: 1.24,
  }),
  day: Object.freeze({
    background: '#7895a8', fog: '#aab8bc', ground: '#39433f', sky: '#f0f7ff', earth: '#5c5444', hemi: 2.25,
    key: '#fff0c9', keyIntensity: 3.15, exposure: 1.22,
  }),
  dusk: Object.freeze({
    background: '#30394b', fog: '#5a5966', ground: '#282d32', sky: '#d6c6e8', earth: '#493a35', hemi: 2.05,
    key: '#ffbd79', keyIntensity: 3, exposure: 1.28,
  }),
  night: Object.freeze({
    background: '#101722', fog: '#172331', ground: '#171d22', sky: '#a9c9ef', earth: '#302b28', hemi: 1.7,
    key: '#b9d7ff', keyIntensity: 2.35, exposure: 1.18,
  }),
});

const PLACE_OFFSETS = (() => {
  const out = [[0, -18]];
  for (let ring = 1; ring <= 14; ring += 1) {
    const step = Math.max(18, 14 + ring * 6);
    const n = Math.max(6, ring * 6);
    for (let i = 0; i < n; i += 1) {
      const ang = (i / n) * Math.PI * 2 - Math.PI / 2;
      out.push([Math.round(Math.cos(ang) * step * ring * 0.55), Math.round(Math.sin(ang) * step * ring * 0.4)]);
    }
  }
  return out;
})();

function formatBytes(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return Math.round(bytes / 1024) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

function roundedMeters(value, digits = 2) {
  const factor = 10 ** digits;
  return Math.round(Number(value || 0) * factor) / factor;
}

/** Largest nice scale (1/2/5×10^n m) whose bar length is ≤ maxPixels. */
function niceScaleLength(metersPerPixel, { targetPixels = 96, minPixels = 48, maxPixels = 150 } = {}) {
  const mpp = Math.max(1e-9, Number(metersPerPixel) || 1e-9);
  const candidates = [];
  const base = Math.max(0.01, mpp * targetPixels);
  for (let exp = -2; exp <= 6; exp += 1) {
    const magnitude = 10 ** exp;
    for (const step of [1, 2, 5]) candidates.push(step * magnitude);
  }
  // Prefer the largest nice value that still fits the pixel budget without clamping.
  let best = candidates[0];
  for (const scaleM of candidates) {
    const px = scaleM / mpp;
    if (px >= minPixels && px <= maxPixels) best = scaleM;
    if (px > maxPixels) break;
  }
  // Fallback: if even the smallest nice value is huge, shrink toward minPixels.
  if (best / mpp > maxPixels) {
    const safe = Math.max(0.01, mpp * minPixels);
    const magnitude = 10 ** Math.floor(Math.log10(safe));
    const normalized = safe / magnitude;
    const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
    best = step * magnitude;
  }
  return best;
}

function metricBoundsForPrimitive(primitive) {
  // Align with src/spatial/measurement.mjs::primitiveBounds:
  // explicit size is the final meter envelope; scale only applies to legacy
  // radius/height-only primitives that omit size.
  const hasAuthoritativeSize =
    Array.isArray(primitive.size) &&
    primitive.size.length === 3 &&
    primitive.size.every((component) => typeof component === 'number' && Number.isFinite(component) && component > 0);
  let width = hasAuthoritativeSize ? primitive.size[0] : (primitive.radius ? primitive.radius * 2 : 1);
  let height = hasAuthoritativeSize
    ? primitive.size[1]
    : (primitive.height ?? (primitive.radius ? primitive.radius * 2 : 1));
  let depth = hasAuthoritativeSize ? primitive.size[2] : (primitive.radius ? primitive.radius * 2 : 1);
  if (!hasAuthoritativeSize && Array.isArray(primitive.scale) && primitive.scale.length === 3) {
    width *= Math.abs(primitive.scale[0] ?? 1);
    height *= Math.abs(primitive.scale[1] ?? 1);
    depth *= Math.abs(primitive.scale[2] ?? 1);
  }
  const half = new THREE.Vector3(width / 2, height / 2, depth / 2);
  const center = new THREE.Vector3(...primitive.position);
  const yaw = new THREE.Quaternion().setFromAxisAngle(Y_AXIS, (primitive.rotation?.[0] ?? 0) * DEG);
  const pitch = new THREE.Quaternion().setFromAxisAngle(X_AXIS, (primitive.rotation?.[1] ?? 0) * DEG);
  const roll = new THREE.Quaternion().setFromAxisAngle(Z_AXIS, -(primitive.rotation?.[2] ?? 0) * DEG);
  const rotation = yaw.multiply(pitch).multiply(roll);
  const bounds = new THREE.Box3();
  for (const x of [-half.x, half.x]) {
    for (const y of [-half.y, half.y]) {
      for (const z of [-half.z, half.z]) {
        bounds.expandByPoint(new THREE.Vector3(x, y, z).applyQuaternion(rotation).add(center));
      }
    }
  }
  return bounds;
}

function namedCastPoseSupport(sceneIr, entityId, poseCode) {
  if (!['sit', 'lay', 'kne'].includes(poseCode)) return null;
  const relation = [...(sceneIr.relations ?? [])].reverse()
    .find((candidate) => candidate.source === entityId && candidate.code === poseCode);
  if (!relation) return null;
  const candidates = (sceneIr.primitives ?? []).filter(
    (primitive) => primitive.visible !== false && primitive.entityId === relation.target,
  );
  if (!candidates.length) return null;
  const entityBounds = new THREE.Box3();
  const surfaces = candidates.map((primitive) => {
    const bounds = metricBoundsForPrimitive(primitive);
    entityBounds.union(bounds);
    return { primitive, bounds, size: bounds.getSize(new THREE.Vector3()) };
  });
  const selected = selectNamedCastSupportSurface(poseCode, surfaces);
  return selected ? { relation, entityBounds, ...selected } : null;
}

function geometryKey(primitive) {
  const shape = primitive.shape || 'box';
  if (shape === 'sphere') {
    const widthSegments = primitive.segments ?? 16;
    const heightSegments = primitive.segments == null ? 12 : Math.max(8, Math.round(widthSegments * 0.75));
    return `sphere:${widthSegments}:${heightSegments}`;
  }
  if (shape === 'cylinder' || shape === 'cone') return `${shape}:${primitive.segments ?? 12}`;
  return 'box';
}

function materialKey(primitive) {
  const materialClass = String(primitive.semanticId || '').includes('vehicle') ? 'vehicle' : 'standard';
  return [primitive.color, primitive.opacity, primitive.wireframe, materialClass].join('|');
}

/** Final meter dimensions applied to a shared unit prototype instance. */
function primitiveDimensions(primitive) {
  if (
    Array.isArray(primitive.size) &&
    primitive.size.length === 3 &&
    primitive.size.every((component) => Number.isFinite(component) && component > 0)
  ) {
    return primitive.size;
  }
  const scale = Array.isArray(primitive.scale) && primitive.scale.length === 3
    ? primitive.scale.map((component) => Math.abs(Number(component) || 0))
    : [1, 1, 1];
  if (primitive.shape === 'sphere') {
    const diameter = Math.max(1e-6, Number(primitive.radius || 0.5) * 2);
    return [diameter * scale[0], diameter * scale[1], diameter * scale[2]];
  }
  if (primitive.shape === 'cylinder' || primitive.shape === 'cone') {
    const diameter = Math.max(1e-6, Number(primitive.radius || 0.5) * 2);
    const height = Math.max(1e-6, Number(primitive.height || 1));
    return [diameter * scale[0], height * scale[1], diameter * scale[2]];
  }
  return scale.map((component) => Math.max(1e-6, component));
}

function constrainedGraphicsDevice() {
  const memory = Number(globalThis.navigator?.deviceMemory ?? 8);
  const cores = Number(globalThis.navigator?.hardwareConcurrency ?? 8);
  return memory <= 4 || cores <= 4;
}

/** Keep buffers within the profile's 1080p pixel budget while improving capable displays. */
function adaptivePixelRatio(width, height) {
  const cssPixels = Math.max(1, Number(width) || 1) * Math.max(1, Number(height) || 1);
  const pixelBudgetRatio = Math.sqrt(PROFILE_MAX_RENDER_PIXELS / cssPixels);
  const deviceCap = constrainedGraphicsDevice()
    ? Math.min(1.25, PROFILE_MAX_DEVICE_PIXEL_RATIO)
    : PROFILE_MAX_DEVICE_PIXEL_RATIO;
  return Math.min(
    globalThis.devicePixelRatio || 1,
    deviceCap,
    pixelBudgetRatio,
    PROFILE_MAX_DEVICE_PIXEL_RATIO,
  );
}

function niceGridStep(spanM) {
  const raw = Math.max(1, spanM / MAX_GRID_DIVISIONS);
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return step * magnitude;
}

function adaptiveCameraNear(cameraDistanceM, sceneRadiusM, navigationMode) {
  if (navigationMode === 'first-person') return FIRST_PERSON_NEAR_M;
  const nearestSceneM = Math.max(0, cameraDistanceM - sceneRadiusM);
  return Math.max(FIRST_PERSON_NEAR_M, nearestSceneM * 0.5);
}

/** Fit an authored world AABB in a shadow camera's current light-space basis. */
function projectedShadowBounds(bounds, camera, marginM = 0) {
  const min = bounds?.min ?? [0, 0, 0];
  const max = bounds?.max ?? [0, 0, 0];
  let left = Infinity;
  let right = -Infinity;
  let bottom = Infinity;
  let top = -Infinity;
  let near = Infinity;
  let far = -Infinity;
  const point = new THREE.Vector3();
  for (const x of [min[0], max[0]]) {
    for (const y of [min[1], max[1]]) {
      for (const z of [min[2], max[2]]) {
        point.set(x, y, z).applyMatrix4(camera.matrixWorldInverse);
        const depth = -point.z;
        left = Math.min(left, point.x);
        right = Math.max(right, point.x);
        bottom = Math.min(bottom, point.y);
        top = Math.max(top, point.y);
        near = Math.min(near, depth);
        far = Math.max(far, depth);
      }
    }
  }
  const margin = Math.max(0, Number(marginM) || 0);
  const nearPlane = Math.max(0.1, near - margin);
  return {
    left: left - margin,
    right: right + margin,
    bottom: bottom - margin,
    top: top + margin,
    near: nearPlane,
    far: Math.max(nearPlane + 1, far + margin),
  };
}

// ---------- layout geometry (aligned with SpatialLang viewer_label_layout_harness) ----------

function rectsOverlap(a, b) {
  return !(
    a.x + a.w + LABEL_PAD <= b.x ||
    b.x + b.w + LABEL_PAD <= a.x ||
    a.y + a.h + LABEL_PAD <= b.y ||
    b.y + b.h + LABEL_PAD <= a.y
  );
}

function rectsOverlapStrict(a, b) {
  return !(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y);
}

function rectHitsReserved(rect, reserved) {
  for (let i = 0; i < (reserved || []).length; i += 1) {
    if (rectsOverlapStrict(rect, reserved[i])) return reserved[i];
  }
  return null;
}

function orient2(px, py, qx, qy, rx, ry) {
  const v = (qy - py) * (rx - qx) - (qx - px) * (ry - qy);
  if (Math.abs(v) < 1e-6) return 0;
  return v > 0 ? 1 : 2;
}

function onSeg2(px, py, qx, qy, rx, ry) {
  return (
    qx <= Math.max(px, rx) + 1e-6 &&
    qx + 1e-6 >= Math.min(px, rx) &&
    qy <= Math.max(py, ry) + 1e-6 &&
    qy + 1e-6 >= Math.min(py, ry)
  );
}

function pointOnSegmentInterior(px, py, ax, ay, bx, by) {
  if (orient2(ax, ay, bx, by, px, py) !== 0) return false;
  if (!onSeg2(ax, ay, px, py, bx, by)) return false;
  const eps = 1.0;
  if (Math.hypot(px - ax, py - ay) < eps || Math.hypot(px - bx, py - by) < eps) return false;
  return true;
}

function segmentsProperCross(ax, ay, bx, by, cx, cy, dx, dy) {
  const o1 = orient2(ax, ay, bx, by, cx, cy);
  const o2 = orient2(ax, ay, bx, by, dx, dy);
  const o3 = orient2(cx, cy, dx, dy, ax, ay);
  const o4 = orient2(cx, cy, dx, dy, bx, by);
  if (o1 !== o2 && o3 !== o4) {
    const den = (ax - bx) * (cy - dy) - (ay - by) * (cx - dx);
    if (Math.abs(den) < 1e-9) return false;
    const t = ((ax - cx) * (cy - dy) - (ay - cy) * (cx - dx)) / den;
    if (t <= 1e-6 || t >= 1 - 1e-6) return false;
    const u = ((ax - cx) * (ay - by) - (ay - cy) * (ax - bx)) / den;
    if (u <= 1e-6 || u >= 1 - 1e-6) return false;
    return true;
  }
  return false;
}

function segmentsCollinearOverlap(ax, ay, bx, by, cx, cy, dx, dy) {
  if (orient2(ax, ay, bx, by, cx, cy) !== 0 || orient2(ax, ay, bx, by, dx, dy) !== 0) return false;
  const abx = bx - ax;
  const aby = by - ay;
  const useX = Math.abs(abx) >= Math.abs(aby);
  function param(x, y) {
    if (useX) return abx === 0 ? 0 : (x - ax) / abx;
    return aby === 0 ? 0 : (y - ay) / aby;
  }
  let t0 = param(cx, cy);
  let t1 = param(dx, dy);
  if (t0 > t1) {
    const tmp = t0;
    t0 = t1;
    t1 = tmp;
  }
  return Math.min(1, t1) - Math.max(0, t0) > 1e-3;
}

function segmentsTJunction(ax, ay, bx, by, cx, cy, dx, dy) {
  return (
    pointOnSegmentInterior(ax, ay, cx, cy, dx, dy) ||
    pointOnSegmentInterior(bx, by, cx, cy, dx, dy) ||
    pointOnSegmentInterior(cx, cy, ax, ay, bx, by) ||
    pointOnSegmentInterior(dx, dy, ax, ay, bx, by)
  );
}

function segmentsForbiddenIntersect(ax, ay, bx, by, cx, cy, dx, dy) {
  if (Math.hypot(bx - ax, by - ay) < 1e-6 || Math.hypot(dx - cx, dy - cy) < 1e-6) return false;
  if (segmentsProperCross(ax, ay, bx, by, cx, cy, dx, dy)) return true;
  if (segmentsCollinearOverlap(ax, ay, bx, by, cx, cy, dx, dy)) return true;
  if (segmentsTJunction(ax, ay, bx, by, cx, cy, dx, dy)) return true;
  return false;
}

function measureLabel(name, desc, opts = {}) {
  const maxW = opts.maxW != null ? opts.maxW : opts.rail ? 160 : 168;
  const charW = opts.rail ? 5.6 : 6.4;
  const nameLines = Math.max(1, Math.ceil((String(name).length * charW) / Math.max(48, maxW - 10)));
  let descLines = Math.max(1, Math.ceil((String(desc || '').length * charW) / Math.max(48, maxW - 10)));
  if (!opts.rail) descLines = Math.min(descLines, 3);
  if (opts.rail) descLines = Math.min(descLines, 6);
  const lhName = opts.rail ? 12 : 13;
  const lhDesc = opts.rail ? 11 : 12;
  const badgeExtra = opts.rail ? 4 : 0;
  const h = 6 + badgeExtra + nameLines * lhName + 2 + descLines * lhDesc;
  const nw = Math.min(
    maxW,
    Math.max(72, Math.max(String(name).length, Math.min(String(desc || '').length, 28)) * charW + 10 + (opts.rail ? 18 : 0)),
  );
  return { w: nw, h: h + 4, nameLines, descLines, lhName, lhDesc };
}

function tryDirectLabelLayout(candidates, minX, maxX, minY, maxY, reserved) {
  reserved = reserved || [];
  const placed = [];
  const layouts = [];
  for (let ci = 0; ci < candidates.length; ci += 1) {
    const c = candidates[ci];
    const bw = c.size.w;
    const bh = c.size.h;
    if (bw > maxX - minX + 1 || bh > maxY - minY + 1) return null;
    let chosen = null;
    for (let i = 0; i < PLACE_OFFSETS.length; i += 1) {
      const ox = PLACE_OFFSETS[i][0];
      const oy = PLACE_OFFSETS[i][1];
      let left = c.proj.x + ox - bw / 2;
      let top = c.proj.y + oy - bh;
      const rawL = left;
      const rawT = top;
      left = Math.min(maxX - bw, Math.max(minX, left));
      top = Math.min(maxY - bh, Math.max(minY, top));
      if (Math.abs(left - rawL) > 8 || Math.abs(top - rawT) > 8) continue;
      const rect = { x: left, y: top, w: bw, h: bh };
      if (rectHitsReserved(rect, reserved)) continue;
      let hit = false;
      for (let j = 0; j < placed.length; j += 1) {
        if (rectsOverlap(rect, placed[j])) {
          hit = true;
          break;
        }
      }
      if (!hit) {
        chosen = {
          rect,
          ox,
          oy,
          displaced: ox !== 0 || oy !== -18,
          column: false,
          overflow: false,
          badgeOnly: false,
        };
        break;
      }
    }
    if (!chosen) return null;
    placed.push(chosen.rect);
    layouts.push({ c, chosen });
  }
  return layouts;
}

function sideTopClearance(side, reserved, baseMinY, viewW) {
  let top = baseMinY;
  (reserved || []).forEach((r) => {
    if (r.y > 160) return;
    const mid = r.x + r.w * 0.5;
    if (side === 'left' && mid < viewW * 0.55) top = Math.max(top, r.y + r.h + 8);
    if (side === 'right' && mid > viewW * 0.45) top = Math.max(top, r.y + r.h + 8);
  });
  return top;
}

function layoutRailLabels(candidates, minX, maxX, minY, maxY, reserved) {
  reserved = reserved || [];
  const viewW = Math.max(1, maxX - minX);
  const viewH = Math.max(1, maxY - minY);
  const midX = (minX + maxX) * 0.5;
  const sortY = (a, b) => {
    if (a.proj.y !== b.proj.y) return a.proj.y - b.proj.y;
    if (a.proj.x !== b.proj.x) return a.proj.x - b.proj.x;
    return String(a.id).localeCompare(String(b.id));
  };
  const sorted = candidates.slice().sort(sortY);
  const n = sorted.length;
  const narrow = viewW < 520;
  const probeW = Math.min(narrow ? Math.floor(viewW * 0.36) : 200, Math.max(88, Math.floor(viewW * (narrow ? 0.36 : 0.24))));
  let totalH = 0;
  sorted.forEach((c) => {
    totalH += measureLabel(c.label, c.desc, { rail: true, maxW: probeW }).h + LABEL_PAD;
  });
  let nCols = 1;
  if (totalH > viewH * 0.92 && n > 1) nCols = 2;
  nCols = Math.min(nCols, n);
  const colW =
    nCols === 1
      ? Math.min(probeW, Math.max(88, Math.floor(viewW * (narrow ? 0.36 : 0.24))))
      : Math.min(narrow ? Math.floor(viewW * 0.34) : 160, Math.max(80, Math.floor((viewW - 24) / 2) - 4));
  const markerOf = Object.create(null);
  sorted.forEach((c, i) => {
    markerOf[c.id] = i + 1;
  });
  let bands;
  if (nCols === 1) {
    const meanX = sorted.reduce((s, c) => s + c.proj.x, 0) / Math.max(1, n);
    const side = meanX > midX ? 'left' : 'right';
    bands = [{ side, items: sorted.slice() }];
  } else {
    const rightItems = [];
    const leftItems = [];
    sorted.forEach((c, i) => {
      (i % 2 === 0 ? rightItems : leftItems).push(c);
    });
    bands = [
      { side: 'right', items: rightItems },
      { side: 'left', items: leftItems },
    ];
  }
  const layouts = [];
  const placed = [];
  const fullW = maxX + minX;
  bands.forEach((band) => {
    if (!band.items.length) return;
    const measured = band.items.map((c) => ({
      c,
      size: measureLabel(c.label, c.desc, { rail: true, maxW: colW }),
      markerIndex: markerOf[c.id],
    }));
    const left = band.side === 'right' ? maxX - colW : minX;
    const bandMinY = sideTopClearance(band.side, reserved, minY, fullW || viewW);
    let y = bandMinY;
    measured.forEach((m) => {
      const bw = Math.min(m.size.w, colW);
      const bh = m.size.h;
      let top = Math.min(maxY - bh, Math.max(bandMinY, y));
      const leftClamped = Math.min(maxX - bw, Math.max(minX, left));
      let guard = 0;
      let rect = { x: leftClamped, y: top, w: bw, h: bh };
      while (guard++ < 64) {
        let hit = null;
        for (let j = 0; j < placed.length; j += 1) {
          if (rectsOverlap(rect, placed[j])) {
            hit = placed[j];
            break;
          }
        }
        const resHit = rectHitsReserved(rect, reserved);
        if (!hit && !resHit) break;
        if (hit) top = hit.y + hit.h + LABEL_PAD;
        else top = resHit.y + resHit.h + LABEL_PAD;
        rect = { x: leftClamped, y: Math.min(maxY - bh, Math.max(bandMinY, top)), w: bw, h: bh };
      }
      const overflow =
        rect.y + rect.h > maxY + 1 ||
        rect.x + rect.w > maxX + 1 ||
        rect.x < minX - 1 ||
        rect.y < minY - 1 ||
        !!rectHitsReserved(rect, reserved);
      let collides = false;
      for (let j = 0; j < placed.length; j += 1) {
        if (rectsOverlap(rect, placed[j])) collides = true;
      }
      const chosen = {
        rect,
        ox: 0,
        oy: 0,
        displaced: true,
        column: true,
        overflow: !!overflow || collides,
        markerIndex: m.markerIndex,
        markerColor: MARKER_PALETTE[(m.markerIndex - 1) % MARKER_PALETTE.length],
        side: band.side,
        badgeOnly: true,
        measure: m.size,
      };
      placed.push(rect);
      layouts.push({ c: m.c, chosen });
      y = rect.y + rect.h + LABEL_PAD;
    });
  });
  layouts.sort((a, b) => (a.chosen.markerIndex | 0) - (b.chosen.markerIndex | 0));
  return layouts;
}

function anchorsTightlyClustered(cands) {
  if (cands.length < 3) return false;
  let minD = Infinity;
  for (let i = 0; i < cands.length; i += 1) {
    for (let j = i + 1; j < cands.length; j += 1) {
      const d = Math.hypot(cands[i].proj.x - cands[j].proj.x, cands[i].proj.y - cands[j].proj.y);
      if (d < minD) minD = d;
    }
  }
  return minD < 56;
}

function wrapText(ctx, text, maxWidth, maxLines) {
  const words = String(text || '').split(/\s+/).filter(Boolean);
  if (!words.length) return [''];
  const lines = [];
  let line = words[0];
  for (let i = 1; i < words.length; i += 1) {
    const trial = line + ' ' + words[i];
    if (ctx.measureText(trial).width <= maxWidth) line = trial;
    else {
      lines.push(line);
      line = words[i];
      if (lines.length >= maxLines) break;
    }
  }
  if (lines.length < maxLines) lines.push(line);
  else if (lines.length) {
    const last = lines[lines.length - 1];
    lines[lines.length - 1] = last.length > 3 ? last.slice(0, Math.max(1, last.length - 1)) + '…' : last;
  }
  return lines.slice(0, maxLines);
}

export class SpatialLangRenderer {
  constructor(canvas, labelCanvas, callbacks = {}) {
    this.canvas = canvas;
    this.labelCanvas = labelCanvas;
    this.labelContext = labelCanvas.getContext('2d', { alpha: true, desynchronized: true });
    this.callbacks = callbacks;
    this.world = new THREE.Group();
    this.selectableMeshes = [];
    this.instancedMeshes = [];
    this.namedCastRoots = [];
    this.namedCastMixers = [];
    this.namedCastAsset = null;
    this.namedCastAssetPromise = null;
    this.namedCastMaterial = null;
    this.geometryCache = new Map();
    this.materialCache = new Map();
    this.target = new THREE.Vector3();
    this.spherical = { theta: 0.75, phi: 1.05, radius: 24 };
    this.drag = null;
    this.compiledGpuEstimate = 0;
    this.compiledEntityCount = 0;
    this.sceneMeasurement = { units: 'm', metersPerUnit: 1, bounds: null };
    this.sceneScaleM = 1;
    this.sceneFarM = MIN_CAMERA_FAR_M;
    this.farthestShotM = 0;
    this.maxOrbitRadiusM = MIN_ORBIT_MAX_RADIUS_M;
    this.currentTimeOfDay = 'day';
    this.renderPixelRatio = adaptivePixelRatio(canvas.clientWidth || 1, canvas.clientHeight || 1);
    this.renderQualityTier = constrainedGraphicsDevice() ? 'balanced' : 'high';
    this.labels = [];
    this.semanticEntries = new Map(); // entityId -> entry
    this.layoutState = { mode: 'direct', layouts: [], leaders: [], visibleIds: [] };
    this.shots = [];
    this.shotIndex = 0;
    this.shotLocked = false; // when true, orbit drag temporarily overrides until next shot apply
    this.shotHiddenEntityIds = new Set();
    this.activeWallCutaway = null;
    this.navigationMode = 'orbit';
    this.lastSceneIr = null;
    this.degradationLevel = 0;
    this.contextLost = false;
    this.pausedHidden = false;
    this.overlayDirty = true;
    this.overlayTimer = null;
    this.labelCanvas.dataset.labelCount = '0';
    this.labelCanvas.dataset.visibleLabelCount = '0';
    this.labelCanvas.dataset.legendEntryCount = '0';
    this.labelCanvas.dataset.cameraVisibleLabelCount = '0';
    this.labelCanvas.dataset.suppressedLabelCount = '0';
    this.labelCanvas.dataset.personLabelCount = '0';
    this.labelCanvas.dataset.layoutMode = 'direct';
    this.labelCanvas.dataset.scaleBarM = '1';
    this.canvas.dataset.namedCastAsset = 'unrequested';
    this.canvas.dataset.namedCastRendered = '0';
    this.canvas.dataset.namedCastPosePreset = NAMED_CAST_SKELETON_PRESET_VERSION;
    this.canvas.dataset.namedCastPoseCounts = '';
    this.canvas.dataset.renderQuality = this.renderQualityTier;
    this.canvas.dataset.renderPixelRatio = String(this.renderPixelRatio);
    this.canvas.dataset.worldGlbExportState = 'unavailable';
    this.canvas.dataset.worldGlbExportBytes = '0';
    this.canvas.dataset.worldGlbExportPrimitives = '0';
    this.canvas.dataset.worldGlbExportCastPrimitives = '0';

    // Scratch vectors (avoid per-frame alloc)
    this._v = new THREE.Vector3();
    this._ndc = new THREE.Vector3();
    this._box = new THREE.Box3();
    this._sphere = new THREE.Sphere();
    this._frustum = new THREE.Frustum();
    this._projMat = new THREE.Matrix4();
    this._mat4 = new THREE.Matrix4();
    this._size = new THREE.Vector3();
    this._center = new THREE.Vector3();
    this._hiddenMatrix = new THREE.Matrix4().makeScale(0, 0, 0);

    const context = canvas.getContext('webgl2', {
      alpha: false,
      antialias: true,
      depth: true,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: false,
    });
    if (!context) {
      this.available = false;
      callbacks.onCapability?.(false);
      return;
    }

    this.available = true;
    this.renderer = new THREE.WebGLRenderer({ canvas, context, antialias: true });
    this.renderer.setPixelRatio(this.renderPixelRatio);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    // Three.js 0.185 maps the old PCFSoft constant to PCF and warns on every
    // viewer load. Use the supported equivalent to keep the low-RAM preview
    // quiet while retaining its single inexpensive directional shadow.
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.canvas.dataset.powerPreference = 'high-performance';
    this.canvas.dataset.shadows = 'single-directional';

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#7895a8');
    this.scene.fog = new THREE.Fog('#aab8bc', 70, 220);
    this.scene.add(this.world);

    this.camera = new THREE.PerspectiveCamera(DEFAULT_FOV, 1, FIRST_PERSON_NEAR_M, MIN_CAMERA_FAR_M);
    this.hemisphereLight = new THREE.HemisphereLight('#f0f7ff', '#5c5444', 2.25);
    this.scene.add(this.hemisphereLight);
    this.keyLight = new THREE.DirectionalLight('#fff0c9', 3.15);
    this.keyLight.position.set(12, 22, 8);
    this.keyLight.castShadow = true;
    const shadowMapSize = this.renderQualityTier === 'high' ? PROFILE_MAX_TEXTURE_DIMENSION : 512;
    this.keyLight.shadow.mapSize.set(shadowMapSize, shadowMapSize);
    this.keyLight.shadow.bias = 0;
    this.keyLight.shadow.normalBias = 0.035;
    this.keyLight.shadow.radius = 2;
    this.scene.add(this.keyLight, this.keyLight.target);

    this.groundMaterial = new THREE.MeshStandardMaterial({
      color: '#39433f', roughness: 1, metalness: 0, depthWrite: true,
    });
    this.ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), this.groundMaterial);
    this.ground.rotation.x = -Math.PI / 2;
    this.ground.position.y = -0.025;
    this.ground.receiveShadow = true;
    this.ground.userData.semanticId = 'ground:plane';
    this.minorGrid = null;
    this.majorGrid = null;
    this.scene.add(this.ground);
    this.updateMetricGround(MIN_GROUND_SPAN_M, [0, 0, 0]);

    this.raycaster = new THREE.Raycaster();
    if (this.raycaster.params) {
      this.raycaster.params.Line = Object.assign({}, this.raycaster.params.Line || {}, { threshold: 0.75 });
      this.raycaster.params.Points = Object.assign({}, this.raycaster.params.Points || {}, { threshold: 0.75 });
    }
    this.pointer = new THREE.Vector2();
    this.bindInput();
    this.bindContextLoss();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    document.addEventListener('visibilitychange', () => {
      this.pausedHidden = document.hidden;
      if (!document.hidden && !this.contextLost) {
        this.markOverlayDirty();
        this.render();
      }
    });
    callbacks.onCapability?.(true);
  }

  updateMetricGround(requestedSpanM, center = [0, 0, 0]) {
    const desiredSpan = Math.max(MIN_GROUND_SPAN_M, Number(requestedSpanM) || MIN_GROUND_SPAN_M);
    const minorStep = niceGridStep(desiredSpan);
    const majorStep = minorStep * 5;
    const gridSpan = Math.max(
      MIN_GROUND_SPAN_M,
      Math.ceil(desiredSpan / majorStep) * majorStep,
    );
    const minorDivisions = Math.max(1, Math.round(gridSpan / minorStep));
    const majorDivisions = Math.max(1, Math.round(gridSpan / majorStep));

    for (const helper of [this.minorGrid, this.majorGrid]) {
      if (!helper) continue;
      this.scene.remove(helper);
      helper.geometry?.dispose?.();
      const materials = Array.isArray(helper.material) ? helper.material : [helper.material];
      for (const material of materials) material?.dispose?.();
    }

    this.ground.scale.set(gridSpan, gridSpan, 1);
    this.ground.position.x = Number(center[0]) || 0;
    this.ground.position.z = Number(center[2]) || 0;

    this.minorGrid = new THREE.GridHelper(gridSpan, minorDivisions, '#313b45', '#313b45');
    this.minorGrid.position.set(this.ground.position.x, 0.004, this.ground.position.z);
    this.minorGrid.material.transparent = true;
    this.minorGrid.material.opacity = 0.2;
    this.minorGrid.material.depthWrite = false;
    this.minorGrid.userData.semanticId = `ground:grid:${minorStep}m`;

    this.majorGrid = new THREE.GridHelper(gridSpan, majorDivisions, '#4c5964', '#4c5964');
    this.majorGrid.position.set(this.ground.position.x, 0.006, this.ground.position.z);
    this.majorGrid.material.transparent = true;
    this.majorGrid.material.opacity = 0.52;
    this.majorGrid.material.depthWrite = false;
    this.majorGrid.userData.semanticId = `ground:grid:${majorStep}m`;
    this.scene.add(this.minorGrid, this.majorGrid);

    this.canvas.dataset.groundSpanM = String(gridSpan);
    this.canvas.dataset.gridMinorM = String(minorStep);
    this.canvas.dataset.gridMajorM = String(majorStep);
  }

  configureWorldScale(measuredBounds, cameras = []) {
    const size = measuredBounds?.size ?? [0, 0, 0];
    const center = measuredBounds?.center ?? [0, 0, 0];
    const worldBounds = {
      min: measuredBounds?.min ?? center.map((value, index) => value - (Number(size[index]) || 0) / 2),
      max: measuredBounds?.max ?? center.map((value, index) => value + (Number(size[index]) || 0) / 2),
    };
    const horizontalSpan = Math.max(1, Number(size[0]) || 0, Number(size[2]) || 0);
    const diagonalM = Math.max(1, Number(measuredBounds?.diagonalM) || Math.hypot(...size));
    const radiusM = diagonalM / 2;
    this.sceneScaleM = diagonalM;
    this.updateMetricGround(horizontalSpan * 1.2, center);

    let farthestShotM = 0;
    for (const shot of cameras || []) {
      if (!Array.isArray(shot?.eye) || shot.eye.length !== 3) continue;
      farthestShotM = Math.max(
        farthestShotM,
        Math.hypot(
          shot.eye[0] - center[0],
          shot.eye[1] - center[1],
          shot.eye[2] - center[2],
        ) + radiusM,
      );
    }
    this.farthestShotM = farthestShotM;
    this.sceneFarM = Math.max(MIN_CAMERA_FAR_M, diagonalM * 4, farthestShotM * 1.2);
    this.maxOrbitRadiusM = Math.max(
      MIN_ORBIT_MAX_RADIUS_M,
      diagonalM * 2.5,
      farthestShotM * 1.25,
    );
    this.camera.far = this.sceneFarM;
    this.camera.updateProjectionMatrix();

    const lightRange = Math.max(45, horizontalSpan * 0.9, radiusM * 1.5);
    this.keyLight.position.set(
      center[0] + lightRange * 0.35,
      Math.max(24, center[1] + lightRange * 0.72),
      center[2] + lightRange * 0.25,
    );
    this.keyLight.target.position.set(center[0], center[1], center[2]);
    this.keyLight.updateMatrixWorld(true);
    this.keyLight.target.updateMatrixWorld(true);
    const shadowCamera = this.keyLight.shadow.camera;
    this.keyLight.shadow.updateMatrices(this.keyLight);
    const shadowMarginM = Math.max(5, diagonalM * 0.05);
    const shadowBounds = projectedShadowBounds(worldBounds, shadowCamera, shadowMarginM);
    shadowCamera.left = shadowBounds.left;
    shadowCamera.right = shadowBounds.right;
    shadowCamera.top = shadowBounds.top;
    shadowCamera.bottom = shadowBounds.bottom;
    shadowCamera.near = shadowBounds.near;
    shadowCamera.far = shadowBounds.far;
    shadowCamera.updateProjectionMatrix();
    const shadowDepthM = Math.max(1, shadowCamera.far - shadowCamera.near);
    this.keyLight.shadow.bias = -SHADOW_DEPTH_BIAS_M / shadowDepthM;
    this.renderer.shadowMap.needsUpdate = true;

    this.canvas.dataset.sceneDiagonalM = String(roundedMeters(diagonalM, 3));
    this.canvas.dataset.cameraFarM = String(roundedMeters(this.sceneFarM, 3));
    this.canvas.dataset.orbitMaxRadiusM = String(roundedMeters(this.maxOrbitRadiusM, 3));
    this.canvas.dataset.shadowSpanM = String(roundedMeters(Math.max(
      shadowCamera.right - shadowCamera.left,
      shadowCamera.top - shadowCamera.bottom,
    ), 3));
    this.canvas.dataset.shadowBiasM = String(SHADOW_DEPTH_BIAS_M);
  }

  updateCameraClipping() {
    const bounds = this.sceneMeasurement.bounds;
    if (!bounds || bounds.empty) return;
    const center = this._center.set(...bounds.center);
    const radiusM = Math.max(1, Number(bounds.diagonalM || 0) / 2);
    const cameraDistanceM = this.camera.position.distanceTo(center);
    const requiredFar = Math.max(
      this.sceneFarM,
      cameraDistanceM + radiusM * 1.35,
    );
    const requiredNear = adaptiveCameraNear(cameraDistanceM, radiusM, this.navigationMode);
    if (
      Math.abs(this.camera.far - requiredFar) > 0.5 ||
      Math.abs(this.camera.near - requiredNear) > 0.01
    ) {
      this.camera.far = requiredFar;
      this.camera.near = requiredNear;
      this.camera.updateProjectionMatrix();
    }
    this.updateFogRange();
    this.canvas.dataset.cameraNearM = String(roundedMeters(this.camera.near, 3));
    this.canvas.dataset.cameraFarM = String(roundedMeters(this.camera.far, 3));
  }

  updateFogRange(timeOfDay = this.currentTimeOfDay) {
    const resolved = Object.hasOwn(ENVIRONMENT_PRESETS, timeOfDay) ? timeOfDay : 'day';
    const baseNear = resolved === 'night' ? 60 : 70;
    const baseFar = resolved === 'night' ? 180 : 220;
    const bounds = this.sceneMeasurement.bounds;
    let currentCameraRangeM = 0;
    if (bounds && !bounds.empty) {
      const center = this._center.set(...bounds.center);
      const radiusM = Math.max(1, Number(bounds.diagonalM || 0) / 2);
      currentCameraRangeM = this.camera.position.distanceTo(center) + radiusM;
    }
    const fogFar = Math.max(
      baseFar,
      this.sceneScaleM * 3.2,
      this.farthestShotM * 1.35,
      currentCameraRangeM * 1.25,
    );
    this.scene.fog.near = Math.max(baseNear, fogFar * 0.35);
    this.scene.fog.far = fogFar;
    this.canvas.dataset.fogNearM = String(roundedMeters(this.scene.fog.near, 3));
    this.canvas.dataset.fogFarM = String(roundedMeters(this.scene.fog.far, 3));
  }

  applyEnvironment(timeOfDay = 'day') {
    const resolved = Object.hasOwn(ENVIRONMENT_PRESETS, timeOfDay) ? timeOfDay : 'day';
    const preset = ENVIRONMENT_PRESETS[resolved];
    this.currentTimeOfDay = resolved;
    this.scene.background.set(preset.background);
    this.scene.fog.color.set(preset.fog);
    this.updateFogRange(resolved);
    this.hemisphereLight.color.set(preset.sky);
    this.hemisphereLight.groundColor.set(preset.earth);
    this.hemisphereLight.intensity = preset.hemi;
    this.keyLight.color.set(preset.key);
    this.keyLight.intensity = preset.keyIntensity;
    this.groundMaterial.color.set(preset.ground);
    this.renderer.toneMappingExposure = preset.exposure;
    this.canvas.dataset.timeOfDay = resolved;
  }

  bindContextLoss() {
    this.canvas.addEventListener(
      'webglcontextlost',
      (event) => {
        event.preventDefault();
        this.contextLost = true;
        this.callbacks.onContext?.({ state: 'lost' });
      },
      false,
    );
    this.canvas.addEventListener(
      'webglcontextrestored',
      () => {
        this.contextLost = false;
        // Rebuild GPU resources from last Scene IR — exactly one copy (no duplicate caches).
        this.geometryCache.clear();
        this.materialCache.clear();
        if (this.lastSceneIr) {
          const scene = this.lastSceneIr;
          const deg = this.degradationLevel;
          this.loadScene(scene, { preserveDegradation: true, degradationLevel: deg });
        }
        this.callbacks.onContext?.({ state: 'restored', degradationLevel: this.degradationLevel });
      },
      false,
    );
  }

  /**
   * Complete disposal of GPU/CPU renderer resources (no retained duplicates).
   */
  dispose() {
    this.available = false;
    this.contextLost = true;
    this.resizeObserver?.disconnect();
    this.clearWorld();
    for (const geometry of this.geometryCache.values()) geometry.dispose();
    for (const material of this.materialCache.values()) material.dispose();
    this.geometryCache.clear();
    this.materialCache.clear();
    this.namedCastMaterial?.dispose();
    this.namedCastAsset?.scene?.traverse((object) => {
      object.geometry?.dispose?.();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) material?.dispose?.();
    });
    this.namedCastMaterial = null;
    this.namedCastAsset = null;
    // Clear the in-flight promise so a reused instance can reload the asset.
    this.namedCastAssetPromise = null;
    this.ground?.geometry?.dispose?.();
    this.groundMaterial?.dispose?.();
    for (const helper of [this.minorGrid, this.majorGrid]) {
      helper?.geometry?.dispose?.();
      const materials = Array.isArray(helper?.material) ? helper.material : [helper?.material];
      for (const material of materials) material?.dispose?.();
    }
    this.keyLight?.shadow?.dispose?.();
    this.renderer?.dispose();
    this.lastSceneIr = null;
    this.callbacks.onContext?.({ state: 'disposed' });
  }

  /**
   * Apply profile-aligned degradation: hide non-protected cosmetic instances.
   * Protected: people, doors, stairs, rooms, shells.
   */
  setDegradationLevel(level = 0) {
    this.degradationLevel = Math.max(0, Math.min(4, level | 0));
    const cosmetic = new Set(['window', 'furnishing', 'balcony', 'floor']);
    const secondary = new Set(['wall', 'hallway', 'road']);
    for (const mesh of this.selectableMeshes) {
      const prims = mesh.userData.primitives || [];
      // InstancedMesh has no per-instance visibility; rebuild groups by filtering primitives.
      void prims;
    }
    // Rebuild from last scene with filtered primitives
    if (this.lastSceneIr) {
      const filtered = {
        ...this.lastSceneIr,
        primitives: (this.lastSceneIr.primitives || []).filter((p) => {
          const role = p.role;
          const kind = p.kind;
          if (kind === 'person') return true;
          if (role === 'door' || role === 'stair' || role === 'room' || role === 'shell') return true;
          if (this.degradationLevel >= 1 && p.lod === 'far') return false;
          if (this.degradationLevel >= 1 && cosmetic.has(role)) return false;
          if (this.degradationLevel >= 2 && secondary.has(role)) return false;
          if (this.degradationLevel >= 3 && role === 'module' && String(p.semanticId || '').includes('plaza')) return false;
          if (this.degradationLevel >= 4 && role && role !== 'shell') return false;
          return p.visible !== false;
        }),
      };
      const shots = this.shots;
      const shotIndex = this.shotIndex;
      this.loadScene(filtered, {
        preserveDegradation: true,
        degradationLevel: this.degradationLevel,
        skipShotReset: true,
      });
      this.shots = shots;
      this.shotIndex = shotIndex;
      if (this.shots.length) this.applyShot(this.shotIndex);
    }
    this.callbacks.onDegradation?.({ level: this.degradationLevel });
    return this.degradationLevel;
  }

  bindInput() {
    this.canvas.tabIndex = 0;
    this.canvas.dataset.navigationMode = this.navigationMode;
    this.canvas.addEventListener('keydown', (event) => {
      if (this.navigationMode !== 'first-person') return;
      const key = event.key.toLowerCase();
      const moves = {
        w: [1, 0],
        s: [-1, 0],
        a: [0, -1],
        d: [0, 1],
        arrowup: [1, 0],
        arrowdown: [-1, 0],
        arrowleft: [0, -1],
        arrowright: [0, 1],
      };
      if (!moves[key]) return;
      event.preventDefault();
      this.moveFirstPerson(...moves[key]);
    });
    this.canvas.addEventListener('pointerdown', (event) => {
      this.canvas.setPointerCapture(event.pointerId);
      this.drag = {
        id: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        lastX: event.clientX,
        lastY: event.clientY,
        distance: 0,
      };
    });
    this.canvas.addEventListener('pointermove', (event) => {
      if (!this.drag || this.drag.id !== event.pointerId) return;
      const dx = event.clientX - this.drag.lastX;
      const dy = event.clientY - this.drag.lastY;
      this.drag.distance += Math.abs(dx) + Math.abs(dy);
      this.drag.lastX = event.clientX;
      this.drag.lastY = event.clientY;
      this.spherical.theta -= dx * 0.006;
      this.spherical.phi = THREE.MathUtils.clamp(this.spherical.phi + dy * 0.005, 0.18, Math.PI / 2 - 0.02);
      this.shotLocked = false;
      this.updateCamera();
      this.markOverlayDirty();
      this.render();
    });
    this.canvas.addEventListener('pointerup', (event) => {
      if (!this.drag || this.drag.id !== event.pointerId) return;
      if (this.drag.distance < 5) this.pick(event.clientX, event.clientY);
      this.drag = null;
      this.markOverlayDirty();
    });
    this.canvas.addEventListener(
      'wheel',
      (event) => {
        event.preventDefault();
        this.spherical.radius = THREE.MathUtils.clamp(
          this.spherical.radius * Math.exp(event.deltaY * 0.001),
          2.5,
          this.maxOrbitRadiusM,
        );
        this.shotLocked = false;
        this.updateCamera();
        this.markOverlayDirty();
        this.render();
      },
      { passive: false },
    );
  }

  moveFirstPerson(forwardAmount, rightAmount) {
    const forward = new THREE.Vector3();
    this.camera.getWorldDirection(forward);
    forward.y = 0;
    if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
    forward.normalize();
    const right = new THREE.Vector3(forward.z, 0, -forward.x);
    const delta = forward.multiplyScalar(forwardAmount * 0.8).add(right.multiplyScalar(rightAmount * 0.8));
    this.camera.position.add(delta);
    this.target.add(delta);
    this.camera.lookAt(this.target);
    this.camera.updateMatrixWorld(true);
    this.updateCameraClipping();
    this.markOverlayDirty();
    this.render();
  }

  enterFirstPerson() {
    const portal = (this.lastSceneIr?.primitives || []).find(
      (primitive) => primitive.entityCode === 'dr' || primitive.role === 'door' || String(primitive.semanticId || '').includes('door'),
    );
    const portalId = portal?.entityId ?? portal?.id;
    const origin = this.lastSceneIr?.anchorPositions?.[portalId]
      ?? portal?.position
      ?? [this.target.x, 0, this.target.z];
    const wallSide = portal?.wallSide;
    const outward = wallSide === 'e'
      ? [1, 0]
      : wallSide === 'w'
        ? [-1, 0]
        : wallSide === 's'
          ? [0, 1]
          : [0, -1];
    this.navigationMode = 'first-person';
    this.shotLocked = false;
    this.camera.position.set(origin[0] + outward[0] * 0.45, origin[1] + 1.65, origin[2] + outward[1] * 0.45);
    this.target.set(origin[0] - outward[0] * 3, origin[1] + 1.55, origin[2] - outward[1] * 3);
    this.camera.lookAt(this.target);
    this.camera.updateMatrixWorld(true);
    this.updateCameraClipping();
    this.canvas.dataset.navigationMode = this.navigationMode;
    this.canvas.dataset.portalEntry = portalId ?? 'fallback';
    this.canvas.dataset.portalSide = wallSide ?? 'n';
    this.canvas.focus({ preventScroll: true });
    this.markOverlayDirty();
    this.render();
    return this.navigationMode;
  }

  toggleNavigationMode() {
    if (this.navigationMode !== 'first-person') return this.enterFirstPerson();
    this.navigationMode = 'orbit';
    this.canvas.dataset.navigationMode = this.navigationMode;
    this.fitCamera();
    this.markOverlayDirty();
    this.render();
    return this.navigationMode;
  }

  createGeometry(primitive) {
    if (primitive.shape === 'box') {
      return new THREE.BoxGeometry(1, 1, 1, 1, 1, 1);
    }
    if (primitive.shape === 'sphere') {
      const widthSegments = primitive.segments ?? 16;
      const heightSegments = primitive.segments == null ? 12 : Math.max(8, Math.round(widthSegments * 0.75));
      return new THREE.SphereGeometry(0.5, widthSegments, heightSegments);
    }
    if (primitive.shape === 'cone') {
      return new THREE.ConeGeometry(0.5, 1, primitive.segments ?? 12, 1);
    }
    if (primitive.shape === 'cylinder') {
      return new THREE.CylinderGeometry(0.5, 0.5, 1, primitive.segments ?? 12, 1);
    }
    return new THREE.BoxGeometry(1, 1, 1);
  }

  getGeometry(primitive) {
    const key = geometryKey(primitive);
    if (!this.geometryCache.has(key)) this.geometryCache.set(key, this.createGeometry(primitive));
    return this.geometryCache.get(key);
  }

  getMaterial(primitive) {
    const key = materialKey(primitive);
    if (!this.materialCache.has(key)) {
      const opacity = primitive.opacity ?? 1;
      this.materialCache.set(
        key,
        new THREE.MeshStandardMaterial({
          color: primitive.color,
          roughness: 0.78,
          metalness: primitive.semanticId.includes('vehicle') ? 0.18 : 0.03,
          transparent: opacity < 1,
          opacity,
          wireframe: Boolean(primitive.wireframe),
          depthWrite: opacity >= 0.5,
        }),
      );
    }
    return this.materialCache.get(key);
  }

  ensureNamedCastAsset() {
    if (this.namedCastAsset) return Promise.resolve(this.namedCastAsset);
    if (this.namedCastAssetPromise) return this.namedCastAssetPromise;
    this.canvas.dataset.namedCastAsset = 'loading';
    this.namedCastAssetPromise = fetch(NAMED_CAST_ASSET_URL, {
      cache: 'force-cache',
      integrity: NAMED_CAST_ASSET_INTEGRITY,
    })
      .then(async (response) => {
        if (!response.ok) throw new Error('Named cast asset request failed');
        const buffer = await response.arrayBuffer();
        if (buffer.byteLength !== NAMED_CAST_ASSET_BYTES) throw new Error('Named cast asset size mismatch');
        return new Promise((resolve, reject) => new GLTFLoader().parse(buffer, '', resolve, reject));
      })
      .then((gltf) => {
        let triangles = 0;
        let skinnedMesh = null;
        gltf.scene.traverse((object) => {
          if (!object.isMesh || !object.geometry) return;
          if (object.isSkinnedMesh && !skinnedMesh) skinnedMesh = object;
          const count = object.geometry.index?.count ?? object.geometry.attributes?.position?.count ?? 0;
          triangles += Math.floor(count / 3);
        });
        const jointNames = skinnedMesh?.skeleton?.bones?.map((bone) => bone.name) ?? [];
        if (jointNames.length !== NAMED_CAST_SKELETON_PRESET.jointOrder.length
          || jointNames.some((joint, index) => joint !== NAMED_CAST_SKELETON_PRESET.jointOrder[index])) {
          throw new Error('Named cast rig signature mismatch');
        }
        const sourceBounds = new THREE.Box3().setFromObject(gltf.scene, true);
        const sourceHeight = Math.max(1e-6, sourceBounds.max.y - sourceBounds.min.y);
        this.namedCastAsset = {
          scene: gltf.scene,
          animations: gltf.animations ?? [],
          triangles,
          sourceHeight,
        };
        this.namedCastMaterial = new THREE.MeshStandardMaterial({
          color: '#e5e8eb',
          roughness: 0.72,
          metalness: 0.02,
        });
        this.canvas.dataset.namedCastAsset = 'ready';
        this.canvas.dataset.namedCastTrianglesEach = String(triangles);
        this.canvas.dataset.namedCastSourceHeightM = sourceHeight.toFixed(4);
        this.canvas.dataset.namedCastJointSignature = NAMED_CAST_SKELETON_PRESET.jointSignature;
        this.rebuildForNamedCastAsset();
        return this.namedCastAsset;
      })
      .catch((error) => {
        this.canvas.dataset.namedCastAsset = 'procedural-fallback';
        this.canvas.dataset.namedCastAssetError = String(error?.message ?? 'Named cast asset unavailable');
        return null;
      });
    return this.namedCastAssetPromise;
  }

  rebuildForNamedCastAsset() {
    if (!this.available || this.contextLost || !this.lastSceneIr || !this.namedCastAsset) return;
    if (this.degradationLevel > 0) {
      this.setDegradationLevel(this.degradationLevel);
      return;
    }
    const shots = this.shots;
    const shotIndex = this.shotIndex;
    this.loadScene(this.lastSceneIr, {
      preserveDegradation: true,
      degradationLevel: 0,
      preserveNavigation: true,
      skipShotReset: true,
    });
    this.shots = shots;
    this.shotIndex = shotIndex;
    if (this.shots.length) this.applyShot(this.shotIndex);
  }

  poseNamedCast(root, poseValue) {
    const resolved = resolveNamedCastSkeletonPose(poseValue);
    if (resolved.kind === 'clip-sample' && resolved.clip) {
      const clip = THREE.AnimationClip.findByName(this.namedCastAsset?.animations ?? [], resolved.clip.name);
      if (clip) {
        const mixer = new THREE.AnimationMixer(root);
        const action = mixer.clipAction(clip);
        action.play();
        mixer.setTime(Math.min(resolved.clip.sampleTimeS, clip.duration));
        action.paused = true;
        this.namedCastMixers.push(mixer);
      }
    }
    const bones = resolved.bones ?? resolved.fallbackBones ?? {};
    for (const [boneName, quaternion] of Object.entries(bones)) {
      const bone = root.getObjectByName(boneName);
      if (bone) bone.quaternion.fromArray(quaternion).normalize();
    }
    root.quaternion.fromArray(resolved.rootQuaternion).normalize();
    root.userData.poseCode = resolved.code;
    root.userData.poseAuthoredIndex = resolved.authoredIndex;
    root.userData.poseVariantIndex = resolved.variantIndex;
    root.userData.poseVariant = resolved.variant;
    root.userData.posePresetVersion = NAMED_CAST_SKELETON_PRESET_VERSION;
    root.updateMatrixWorld(true);
    return resolved;
  }

  alignNamedCastBone(root, boneName, childName, targetDirection) {
    root.updateMatrixWorld(true);
    const bone = root.getObjectByName(boneName);
    const child = root.getObjectByName(childName);
    if (!bone?.parent || !child) return;
    const start = bone.getWorldPosition(new THREE.Vector3());
    const current = child.getWorldPosition(new THREE.Vector3()).sub(start).normalize();
    const desired = new THREE.Vector3(...targetDirection).normalize();
    const delta = new THREE.Quaternion().setFromUnitVectors(current, desired);
    const worldRotation = bone.getWorldQuaternion(new THREE.Quaternion());
    const parentRotation = bone.parent.getWorldQuaternion(new THREE.Quaternion()).invert();
    bone.quaternion.copy(parentRotation.multiply(delta.multiply(worldRotation)));
    root.updateMatrixWorld(true);
  }

  addNamedCastRoots(sceneIr, namedCastByEntity) {
    const renderedEntityIds = new Set();
    if (!this.namedCastAsset || !this.namedCastMaterial) return renderedEntityIds;
    const poseCounts = new Map();
    for (const [entityId, primitives] of namedCastByEntity) {
      const root = cloneSkinnedModel(this.namedCastAsset.scene);
      root.name = 'named-cast:' + entityId;
      root.userData.semanticId = entityId;
      root.userData.primitives = primitives;
      const resolvedPose = this.poseNamedCast(root, sceneIr.poses?.[entityId] ?? null);
      poseCounts.set(resolvedPose.code, (poseCounts.get(resolvedPose.code) ?? 0) + 1);
      root.userData.poseCode = resolvedPose.code;
      root.userData.poseAuthoredIndex = resolvedPose.authoredIndex;
      root.userData.poseVariant = resolvedPose.variant;
      root.userData.posePresetVersion = NAMED_CAST_SKELETON_PRESET_VERSION;

      root.traverse((object) => {
        if (!object.isMesh) return;
        object.material = this.namedCastMaterial;
        object.castShadow = true;
        object.receiveShadow = true;
        object.userData.semanticId = entityId;
        object.frustumCulled = false;
        this.selectableMeshes.push(object);
      });

      const authoredBounds = new THREE.Box3();
      for (const primitive of primitives) authoredBounds.union(metricBoundsForPrimitive(primitive));
      const anchor = sceneIr.anchorPositions?.[entityId] ?? [
        (authoredBounds.min.x + authoredBounds.max.x) / 2,
        authoredBounds.min.y,
        (authoredBounds.min.z + authoredBounds.max.z) / 2,
      ];
      const desiredHeight = Math.max(0.1, authoredBounds.max.y - authoredBounds.min.y);
      const entityRotation = primitives[0]?.entityRotation ?? primitives[0]?.rotation ?? [0, 0, 0];
      const support = namedCastPoseSupport(sceneIr, entityId, resolvedPose.code);
      let yawDegrees = entityRotation[0] ?? 0;
      if (support && resolvedPose.code === 'sit') yawDegrees = support.primitive.rotation?.[0] ?? yawDegrees;
      const yaw = new THREE.Quaternion().setFromAxisAngle(Y_AXIS, yawDegrees * DEG);
      const pitch = new THREE.Quaternion().setFromAxisAngle(X_AXIS, (entityRotation[1] ?? 0) * DEG);
      const roll = new THREE.Quaternion().setFromAxisAngle(Z_AXIS, -(entityRotation[2] ?? 0) * DEG);
      root.quaternion.copy(yaw.multiply(pitch).multiply(roll));
      root.updateMatrixWorld(true);

      const sourceHeight = Math.max(1e-6, this.namedCastAsset.sourceHeight ?? NAMED_CAST_SKELETON_PRESET.authoredHeightM);
      root.scale.setScalar(desiredHeight / sourceHeight);
      root.updateMatrixWorld(true);
      const placedBounds = new THREE.Box3().setFromObject(root, true);
      const placedCenter = placedBounds.getCenter(new THREE.Vector3());
      let positionY = Number(anchor[1]) - placedBounds.min.y;
      if (resolvedPose.contact === 'support' && support) {
        positionY = support.bounds.max.y + NAMED_CAST_CONTACT_CALIBRATION.support.surfaceGapM - placedBounds.min.y;
      }
      root.position.set(Number(anchor[0]) - placedCenter.x, positionY, Number(anchor[2]) - placedCenter.z);
      root.updateMatrixWorld(true);

      this.world.add(root);
      this.namedCastRoots.push(root);
      renderedEntityIds.add(entityId);
    }
    this.canvas.dataset.namedCastRendered = String(this.namedCastRoots.length);
    this.canvas.dataset.namedCastRenderedTriangles = String(
      this.namedCastRoots.length * (this.namedCastAsset.triangles ?? 0),
    );
    this.canvas.dataset.namedCastPoseCounts = [...poseCounts.entries()]
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([pose, count]) => `${pose}:${count}`)
      .join(',');
    return renderedEntityIds;
  }

  matrixFor(primitive) {
    const position = new THREE.Vector3(...primitive.position);
    const scale = new THREE.Vector3(...primitiveDimensions(primitive));
    const yaw = new THREE.Quaternion().setFromAxisAngle(Y_AXIS, primitive.rotation[0] * DEG);
    const pitch = new THREE.Quaternion().setFromAxisAngle(X_AXIS, primitive.rotation[1] * DEG);
    const roll = new THREE.Quaternion().setFromAxisAngle(Z_AXIS, -primitive.rotation[2] * DEG);
    const rotation = yaw.multiply(pitch).multiply(roll);
    return new THREE.Matrix4().compose(position, rotation, scale);
  }

  canExportWorldGlb() {
    return Boolean(this.available && !this.contextLost && this.lastSceneIr);
  }

  /**
   * Build a fresh full-world scene from canonical IR. Never export the live
   * world: an active cutaway may have zero-scaled wall instances and the live
   * tree may contain named-cast skeletons, camera helpers, or bulky metadata.
   */
  async exportWorldGlb() {
    if (!this.canExportWorldGlb()) {
      const error = new Error('Compile a world before exporting GLB.');
      error.code = 'WORLD_GLB_UNAVAILABLE';
      throw error;
    }

    this.canvas.dataset.worldGlbExportState = 'exporting';
    const selection = summarizeWorldGlbSelection(this.lastSceneIr.primitives ?? []);
    const exportScene = new THREE.Scene();
    exportScene.name = 'SpatialLang World';
    exportScene.userData = {
      format: WORLD_GLB_FORMAT,
      formatVersion: WORLD_GLB_FORMAT_VERSION,
      units: 'm',
      metersPerUnit: 1,
      castExcluded: true,
      exportedPrimitiveCount: selection.exportedPrimitiveCount,
      exportedEntityCount: selection.exportedEntityCount,
    };

    const groups = new Map();
    for (const primitive of selection.primitives) {
      const key = geometryKey(primitive) + '::' + materialKey(primitive);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(primitive);
    }

    let groupIndex = 0;
    for (const primitives of groups.values()) {
      const first = primitives[0];
      const mesh = new THREE.InstancedMesh(this.getGeometry(first), this.getMaterial(first), primitives.length);
      mesh.name = `world-geometry-${String(++groupIndex).padStart(3, '0')}`;
      primitives.forEach((primitive, index) => mesh.setMatrixAt(index, this.matrixFor(primitive)));
      mesh.instanceMatrix.needsUpdate = true;
      exportScene.add(mesh);
    }
    exportScene.updateMatrixWorld(true);

    try {
      const { GLTFExporter } = await import('/vendor/examples/jsm/exporters/GLTFExporter.js');
      const arrayBuffer = await new GLTFExporter().parseAsync(exportScene, {
        binary: true,
        onlyVisible: true,
        animations: [],
        includeCustomExtensions: false,
      });
      if (!(arrayBuffer instanceof ArrayBuffer) || arrayBuffer.byteLength < 20) {
        throw new TypeError('GLTFExporter did not return a valid binary payload.');
      }
      this.canvas.dataset.worldGlbExportState = 'ready';
      this.canvas.dataset.worldGlbExportBytes = String(arrayBuffer.byteLength);
      this.canvas.dataset.worldGlbExportPrimitives = String(selection.exportedPrimitiveCount);
      this.canvas.dataset.worldGlbExportCastPrimitives = String(selection.excludedCastPrimitiveCount);
      return {
        arrayBuffer,
        byteLength: arrayBuffer.byteLength,
        sourcePrimitiveCount: selection.sourcePrimitiveCount,
        exportedPrimitiveCount: selection.exportedPrimitiveCount,
        excludedCastPrimitiveCount: selection.excludedCastPrimitiveCount,
        exportedEntityCount: selection.exportedEntityCount,
      };
    } catch (error) {
      this.canvas.dataset.worldGlbExportState = 'error';
      throw error;
    }
  }

  clearWorld() {
    this.scene.remove(this.world);
    for (const geometry of this.geometryCache.values()) geometry.dispose();
    for (const material of this.materialCache.values()) material.dispose();
    this.geometryCache.clear();
    this.materialCache.clear();
    this.world = new THREE.Group();
    this.scene.add(this.world);
    this.selectableMeshes = [];
    this.instancedMeshes = [];
    this.namedCastRoots = [];
    for (const mixer of this.namedCastMixers) mixer.stopAllAction();
    this.namedCastMixers = [];
    this.labels = [];
    this.semanticEntries.clear();
    this.shots = [];
    this.shotIndex = 0;
    this.shotLocked = false;
    this.layoutState = { mode: 'direct', layouts: [], leaders: [], visibleIds: [] };
    this.labelContext.clearRect(0, 0, this.labelCanvas.width, this.labelCanvas.height);
    this.labelCanvas.dataset.labelCount = '0';
    this.labelCanvas.dataset.visibleLabelCount = '0';
    this.labelCanvas.dataset.legendEntryCount = '0';
    this.labelCanvas.dataset.cameraVisibleLabelCount = '0';
    this.labelCanvas.dataset.suppressedLabelCount = '0';
    this.labelCanvas.dataset.personLabelCount = '0';
    this.labelCanvas.dataset.layoutMode = 'direct';
    this.canvas.dataset.namedCastRendered = '0';
    this.canvas.dataset.namedCastRenderedTriangles = '0';
    this.canvas.dataset.worldGlbExportState = this.lastSceneIr ? 'ready' : 'unavailable';
    this.canvas.dataset.worldGlbExportBytes = '0';
    this.canvas.dataset.worldGlbExportPrimitives = '0';
    this.canvas.dataset.worldGlbExportCastPrimitives = '0';
    this.renderer.info.reset();
  }

  /** Clear the live preview after a failed compile/generate so UI does not keep a stale world. */
  clearScene() {
    if (!this.available || this.contextLost) return;
    this.lastSceneIr = null;
    this.degradationLevel = 0;
    this.compiledGpuEstimate = 0;
    this.compiledEntityCount = 0;
    this.sceneMeasurement = { units: 'm', metersPerUnit: 1, bounds: null };
    this.clearWorld();
    this.configureWorldScale({
      empty: true,
      size: [0, 0, 0],
      center: [0, 0, 0],
      diagonalM: 0,
    });
    this.applyEnvironment('day');
    if (this.navigationMode === 'first-person') {
      this.navigationMode = 'orbit';
      this.canvas.dataset.navigationMode = this.navigationMode;
    }
    this.callbacks.onShots?.({ count: 0, index: 0, shot: null });
    this.callbacks.onStats?.({
      objects: 0,
      calls: 0,
      triangles: 0,
      memory: '0 KB',
      visibleLabels: 0,
      layoutMode: 'direct',
      scale: '1 m grid',
      sceneWidthM: 0,
      sceneDepthM: 0,
    });
    this.callbacks.onSelect?.(null);
    this.overlayDirty = true;
    this.render();
  }

  deriveLabels(primitives) {
    const labels = new Map();
    for (const primitive of primitives) {
      const id = primitive.entityId ?? primitive.id.split(':')[0];
      const current = labels.get(id);
      const height = primitive.size?.[1] ?? primitive.height ?? (primitive.radius ? primitive.radius * 2 : 1);
      const position = [primitive.position[0], primitive.position[1] + height / 2 + 0.2, primitive.position[2]];
      if (!current || position[1] > current.position[1]) {
        labels.set(id, {
          id,
          text: primitive.label || id,
          description: primitive.description || this.fallbackDescription(primitive),
          kind: primitive.kind === 'person' || String(primitive.semanticId).includes('actor.person') ? 'person' : 'object',
          semanticId: primitive.semanticId,
          role: primitive.role ?? null,
          position,
          priority: primitive.kind === 'person' ? 0 : 2,
        });
      }
    }
    return [...labels.values()];
  }

  fallbackDescription(record) {
    const kind = record.kind || 'object';
    const semantic = record.semanticId ? String(record.semanticId).split('.').at(-1) : kind;
    return humanizeLocal(kind) + ' · ' + humanizeLocal(semantic);
  }

  /** Build semantic mesh registry — one annotation group per live entity. */
  buildSemanticRegistry(primitives, labels) {
    this.semanticEntries.clear();
    const byEntity = new Map();
    for (const primitive of primitives) {
      if (primitive.visible === false) continue;
      const eid = primitive.entityId ?? primitive.id.split(':')[0];
      if (!byEntity.has(eid)) byEntity.set(eid, []);
      byEntity.get(eid).push(primitive);
    }
    const labelById = new Map(labels.map((l) => [l.id, l]));
    for (const [entityId, prims] of byEntity) {
      const label = labelById.get(entityId);
      const first = prims[0];
      const kind = label?.kind ?? first.kind ?? 'object';
      const text = label?.text ?? first.label ?? entityId;
      const description = label?.description ?? this.fallbackDescription(first);
      // Anchor at highest top of owned primitives (SpatialLang-style top-of-mesh badge).
      let ax = 0;
      let ay = -Infinity;
      let az = 0;
      let n = 0;
      for (const p of prims) {
        const h = p.size?.[1] ?? p.height ?? (p.radius ? p.radius * 2 : 1);
        const top = p.position[1] + h / 2;
        ax += p.position[0];
        az += p.position[2];
        if (top > ay) ay = top;
        n += 1;
      }
      ax /= Math.max(1, n);
      az /= Math.max(1, n);
      if (!Number.isFinite(ay)) ay = first.position[1];
      this.semanticEntries.set(entityId, {
        id: entityId,
        label: text,
        description,
        kind,
        semanticId: label?.semanticId ?? first.semanticId,
        role: label?.role ?? first.role ?? null,
        anchor: new THREE.Vector3(ax, ay + 0.15, az),
        primitives: prims,
        active: true,
        priority: label?.priority ?? (kind === 'person' ? 0 : 2),
      });
    }
  }

  measurePrimitives(primitives = []) {
    const bounds = new THREE.Box3();
    for (const primitive of primitives) {
      if (primitive.visible === false) continue;
      bounds.union(metricBoundsForPrimitive(primitive));
    }
    if (bounds.isEmpty()) {
      return {
        empty: true,
        min: [0, 0, 0],
        max: [0, 0, 0],
        size: [0, 0, 0],
        center: [0, 0, 0],
        diagonalM: 0,
      };
    }
    const size = bounds.getSize(new THREE.Vector3());
    const center = bounds.getCenter(new THREE.Vector3());
    return {
      empty: false,
      min: bounds.min.toArray().map((value) => roundedMeters(value, 3)),
      max: bounds.max.toArray().map((value) => roundedMeters(value, 3)),
      size: size.toArray().map((value) => roundedMeters(value, 3)),
      center: center.toArray().map((value) => roundedMeters(value, 3)),
      diagonalM: roundedMeters(size.length(), 3),
    };
  }

  measurementForEntry(entry, fallbackPrimitive) {
    const primitives = entry?.primitives?.length ? entry.primitives : fallbackPrimitive ? [fallbackPrimitive] : [];
    const bounds = this.measurePrimitives(primitives);
    const id = entry?.id ?? fallbackPrimitive?.entityId ?? fallbackPrimitive?.id;
    const anchor = this.lastSceneIr?.anchorPositions?.[id];
    const position = Array.isArray(anchor)
      ? anchor.map((value) => roundedMeters(value, 3))
      : [bounds.center[0], bounds.min[1], bounds.center[2]];
    return {
      units: 'm',
      position,
      widthM: bounds.size[0],
      heightM: bounds.size[1],
      depthM: bounds.size[2],
      footprintAreaM2: roundedMeters(bounds.size[0] * bounds.size[2], 2),
      bounds,
    };
  }

  loadScene(sceneIr, options = {}) {
    if (!this.available || this.contextLost) return;
    // Keep original IR for context restore / degradation rebuilds.
    if (!options.preserveDegradation) {
      this.lastSceneIr = sceneIr;
      this.degradationLevel = 0;
      // New scenes return to orbit so walk mode does not stick across generate/reset.
      if (this.navigationMode === 'first-person' && !options.preserveNavigation) {
        this.navigationMode = 'orbit';
        this.canvas.dataset.navigationMode = this.navigationMode;
        this.callbacks.onNavigationMode?.('orbit');
      }
    } else if (options.degradationLevel != null) {
      this.degradationLevel = options.degradationLevel;
    }
    this.clearWorld();
    const units = sceneIr.units ?? 'm';
    const metersPerUnit = sceneIr.metersPerUnit ?? 1;
    if (units !== 'm' || metersPerUnit !== 1) {
      throw new TypeError('Scene IR must use one meter per world unit');
    }
    // A degradation rebuild may hide peripheral/cosmetic meshes. Retain the
    // complete authored footprint so ground, fog, shadows, and clipping do not
    // visibly jump inward as quality is reduced.
    const measurementScene = options.preserveDegradation && this.lastSceneIr
      ? this.lastSceneIr
      : sceneIr;
    const measuredBounds = this.measurePrimitives(measurementScene.primitives || []);
    this.sceneMeasurement = { units, metersPerUnit, bounds: measuredBounds };
    this.canvas.dataset.units = units;
    this.canvas.dataset.metersPerUnit = String(metersPerUnit);
    this.canvas.dataset.sceneWidthM = String(measuredBounds.size[0]);
    this.canvas.dataset.sceneDepthM = String(measuredBounds.size[2]);
    this.configureWorldScale(
      measuredBounds,
      sceneIr.cameras ?? this.lastSceneIr?.cameras ?? [],
    );
    this.applyEnvironment(sceneIr.timeOfDay);
    this.compiledGpuEstimate = sceneIr.stats?.estimatedGpuBytes ?? 0;
    this.compiledEntityCount = sceneIr.stats?.entities ?? sceneIr.labels?.length ?? sceneIr.primitives.length;
    this.labels = [...(sceneIr.labels ?? this.deriveLabels(sceneIr.primitives))]
      .map((label) => ({
        ...label,
        description: label.description || this.fallbackDescription(label),
      }))
      .sort((left, right) => (left.priority ?? 2) - (right.priority ?? 2) || left.id.localeCompare(right.id));
    this.buildSemanticRegistry(sceneIr.primitives, this.labels);
    this.canvas.dataset.worldGlbExportState = 'ready';

    const people = this.labels.filter((label) => label.kind === 'person');
    this.labelCanvas.dataset.labelCount = String(this.labels.length);
    this.labelCanvas.dataset.personLabelCount = String(people.length);
    this.labelCanvas.setAttribute(
      'aria-label',
      this.labels.length +
        ' entity labels with name and description. Only camera-visible meshes receive layout slots.' +
        (people.length ? ' People: ' + people.map((label) => label.text).join(', ') + '.' : ''),
    );

    const namedCastByEntity = new Map();
    for (const primitive of sceneIr.primitives) {
      if (primitive.visible === false || primitive.semanticId !== NAMED_CAST_SEMANTIC_ID) continue;
      const entityId = primitive.entityId ?? primitive.id.split(':')[0];
      if (!namedCastByEntity.has(entityId)) namedCastByEntity.set(entityId, []);
      namedCastByEntity.get(entityId).push(primitive);
    }
    if (namedCastByEntity.size) void this.ensureNamedCastAsset();
    const substitutedNamedCast = this.addNamedCastRoots(sceneIr, namedCastByEntity);

    const groups = new Map();
    for (const primitive of sceneIr.primitives) {
      if (primitive.visible === false) continue;
      // Use the same entity key as named-cast substitution so procedural parts
      // without entityId are not double-rendered alongside the GLB root.
      const namedCastKey = primitive.entityId ?? String(primitive.id ?? '').split(':')[0];
      if (substitutedNamedCast.has(namedCastKey)) continue;
      const key = geometryKey(primitive) + '::' + materialKey(primitive);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(primitive);
    }

    for (const primitives of groups.values()) {
      const first = primitives[0];
      const mesh = new THREE.InstancedMesh(this.getGeometry(first), this.getMaterial(first), primitives.length);
      mesh.instanceMatrix.setUsage(THREE.StaticDrawUsage);
      mesh.castShadow = (first.opacity ?? 1) >= 0.99 && !first.wireframe;
      mesh.receiveShadow = true;
      primitives.forEach((primitive, index) => mesh.setMatrixAt(index, this.matrixFor(primitive)));
      mesh.instanceMatrix.needsUpdate = true;
      mesh.userData.primitives = primitives;
      // Semantic id for group-level resolve (instance picks override via instanceId)
      mesh.userData.semanticId = first.entityId ?? first.id;
      mesh.computeBoundingBox();
      mesh.computeBoundingSphere();
      this.world.add(mesh);
      this.selectableMeshes.push(mesh);
      this.instancedMeshes.push(mesh);
    }

    this.world.updateMatrixWorld(true);
    if (!options.skipShotReset) {
      this.shots = Array.isArray(sceneIr.cameras)
        ? sceneIr.cameras.filter((s) => s && s.eye && s.look)
        : Array.isArray(this.lastSceneIr?.cameras)
          ? this.lastSceneIr.cameras.filter((s) => s && s.eye && s.look)
          : [];
      this.shotIndex = 0;
      if (this.shots.length) this.applyShot(0);
      else this.fitCamera();
    } else {
      this.fitCamera();
    }
    // Auto-degrade only when the published low-RAM profile is genuinely under
    // pressure. Its budgets are 200 draw calls and 1.5M resident triangles;
    // the previous 120-call threshold hollowed otherwise-valid interiors.
    if (!options.preserveDegradation && sceneIr.resourcePlan?.estimates) {
      const est = sceneIr.resourcePlan.estimates;
      let level = 0;
      if ((est.residentTriangles || 0) > 1_275_000) level = Math.max(level, 1);
      if ((est.drawCallsPerFrame || 0) > 170) level = Math.max(level, 1);
      if ((est.residentTriangles || 0) > 1_500_000) level = Math.max(level, 2);
      if (level > 0) this.setDegradationLevel(level);
    }
    this.overlayDirty = true;
    this.runOverlayPass();
    this.render();
    this.callbacks.onShots?.({
      count: this.shots.length,
      index: this.shotIndex,
      shot: this.shots[this.shotIndex] ?? null,
    });
  }

  fitCamera() {
    this.shotLocked = false;
    this.applyShotVisibility(null);
    this.camera.fov = DEFAULT_FOV;
    this.camera.updateProjectionMatrix();
    const bounds = new THREE.Box3().setFromObject(this.world);
    if (bounds.isEmpty()) {
      this.target.set(0, 0, 0);
      this.spherical.radius = 20;
    } else {
      bounds.getCenter(this.target);
      const sphere = bounds.getBoundingSphere(new THREE.Sphere());
      const verticalFov = this.camera.fov * DEG;
      const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * this.camera.aspect);
      const limitingFov = Math.max(0.2, Math.min(verticalFov, horizontalFov));
      const fitDistance = sphere.radius / Math.sin(limitingFov / 2);
      this.spherical.radius = Math.max(8, fitDistance * 1.18);
      this.maxOrbitRadiusM = Math.max(this.maxOrbitRadiusM, this.spherical.radius * 1.5);
      this.canvas.dataset.orbitMaxRadiusM = String(roundedMeters(this.maxOrbitRadiusM, 3));
    }
    this.spherical.theta = 0.72;
    this.spherical.phi = 1.03;
    this.updateCamera();
  }

  /**
   * Apply a compiled K-shot (eye/look/fov) from Scene IR.
   */
  wallSideForRoom(primitive, roomId) {
    return primitive.wallSideByRoom?.[roomId]
      ?? primitive.wallSides?.[roomId]
      ?? primitive.wallOwners?.find((owner) => owner.roomId === roomId)?.side
      ?? primitive.wallSide
      ?? String(primitive.entityId ?? primitive.id ?? '').match(/\.wl([nsew])(?:\.|$)/u)?.[1]
      ?? null;
  }

  wallBelongsToRoom(primitive, roomId) {
    if (!roomId) return false;
    if (primitive.roomId === roomId) return true;
    if (Array.isArray(primitive.roomIds) && primitive.roomIds.includes(roomId)) return true;
    return String(primitive.entityId ?? primitive.id ?? '').startsWith(roomId + '.wl');
  }

  prepareTargetRoomCutaway(shot) {
    const visibility = shot?.visibility ?? shot?.cutaway;
    const roomId = visibility?.targetRoomId;
    if (!visibility?.hideOccludingNearWalls) return null;
    const envelopeCutaway = buildEnvelopeWallCutaway(shot, this.lastSceneIr?.anchorPositions);
    if (!roomId) return envelopeCutaway;
    const roomAnchor = this.lastSceneIr?.anchorPositions?.[roomId] ?? shot.look;
    const dx = Number(shot.eye?.[0] ?? 0) - Number(roomAnchor?.[0] ?? 0);
    const dz = Number(shot.eye?.[2] ?? 0) - Number(roomAnchor?.[2] ?? 0);
    const side = Math.abs(dx) > Math.abs(dz)
      ? (dx >= 0 ? 'e' : 'w')
      : (dz >= 0 ? 's' : 'n');
    const axis = side === 'e' || side === 'w' ? 0 : 2;
    const tangentAxis = axis === 0 ? 2 : 0;
    const floor = Number(visibility.targetFloor ?? (Number(visibility.story ?? 1) - 1));
    const source = this.lastSceneIr?.primitives ?? [];
    const targetWalls = source.filter((primitive) =>
      primitive.role === 'wall'
        && (primitive.floor == null || primitive.floor === floor)
        && this.wallBelongsToRoom(primitive, roomId)
        && this.wallSideForRoom(primitive, roomId) === side,
    );

    if (targetWalls.length) {
      const bounds = new THREE.Box3();
      for (const primitive of targetWalls) bounds.union(metricBoundsForPrimitive(primitive));
      const min = bounds.min.getComponent(axis);
      const max = bounds.max.getComponent(axis);
      return {
        roomId,
        side,
        floor,
        axis,
        tangentAxis,
        plane: (min + max) / 2,
        normalThicknessM: max - min,
        tangentMin: bounds.min.getComponent(tangentAxis),
        tangentMax: bounds.max.getComponent(tangentAxis),
      };
    }

    // Compatibility fallback for Scene IR without room wall ownership.
    return envelopeCutaway;
  }

  primitiveHiddenForShot(primitive, shot) {
    const metricBounds = primitive.role === 'wall' && this.activeWallCutaway
      ? metricBoundsForPrimitive(primitive)
      : null;
    return primitiveHiddenForShotPolicy(primitive, shot, {
      cutaway: this.activeWallCutaway,
      bounds: metricBounds
        ? { min: metricBounds.min.toArray(), max: metricBounds.max.toArray() }
        : null,
    });
  }

  applyShotVisibility(shot) {
    this.shotHiddenEntityIds.clear();
    this.activeWallCutaway = null;
    this.activeWallCutaway = this.prepareTargetRoomCutaway(shot);
    for (const mesh of this.instancedMeshes) {
      const primitives = mesh.userData.primitives || [];
      primitives.forEach((primitive, index) => {
        const hidden = this.primitiveHiddenForShot(primitive, shot);
        mesh.setMatrixAt(index, hidden ? this._hiddenMatrix : this.matrixFor(primitive));
        if (hidden) this.shotHiddenEntityIds.add(primitive.entityId ?? primitive.id);
      });
      mesh.instanceMatrix.needsUpdate = true;
      mesh.computeBoundingBox();
      mesh.computeBoundingSphere();
    }
    for (const root of this.namedCastRoots) {
      const primitives = root.userData.primitives ?? [];
      const hidden = primitives.length > 0 && primitives.every((primitive) => this.primitiveHiddenForShot(primitive, shot));
      root.visible = !hidden;
      if (hidden) this.shotHiddenEntityIds.add(root.userData.semanticId);
    }
    this.canvas.dataset.cutawayActive = String(Boolean(shot?.visibility || shot?.cutaway));
    this.canvas.dataset.cutawayHiddenEntities = String(this.shotHiddenEntityIds.size);
    this.world.updateMatrixWorld(true);
  }

  applyShot(index) {
    if (!this.shots.length) return null;
    const i = ((index % this.shots.length) + this.shots.length) % this.shots.length;
    this.shotIndex = i;
    const shot = this.shots[i];
    this.shotLocked = true;
    this.camera.fov = shot.fov ?? 48;
    this.camera.updateProjectionMatrix();
    this.camera.position.set(shot.eye[0], shot.eye[1], shot.eye[2]);
    this.target.set(shot.look[0], shot.look[1], shot.look[2]);
    this.camera.lookAt(this.target);
    this.camera.updateMatrixWorld(true);
    this.updateCameraClipping();
    this.applyShotVisibility(shot);
    // Sync spherical for subsequent orbit drag from this pose
    const offset = this.camera.position.clone().sub(this.target);
    this.spherical.radius = Math.max(2.5, offset.length());
    this.spherical.phi = Math.acos(THREE.MathUtils.clamp(offset.y / this.spherical.radius, -1, 1));
    this.spherical.theta = Math.atan2(offset.x, offset.z);
    this.markOverlayDirty();
    this.render();
    this.callbacks.onShots?.({ count: this.shots.length, index: this.shotIndex, shot });
    return shot;
  }

  nextShot() {
    return this.applyShot(this.shotIndex + 1);
  }

  prevShot() {
    return this.applyShot(this.shotIndex - 1);
  }

  updateCamera() {
    if (this.shotLocked && this.drag) {
      // User is orbiting — leave shot lock after first drag move
      this.shotLocked = false;
    }
    if (this.shotLocked && this.shots[this.shotIndex]) {
      const shot = this.shots[this.shotIndex];
      this.camera.position.set(shot.eye[0], shot.eye[1], shot.eye[2]);
      this.target.set(shot.look[0], shot.look[1], shot.look[2]);
      this.camera.lookAt(this.target);
      this.camera.updateMatrixWorld(true);
      this.updateCameraClipping();
      return;
    }
    const { theta, phi, radius } = this.spherical;
    this.camera.position.set(
      this.target.x + radius * Math.sin(phi) * Math.sin(theta),
      this.target.y + radius * Math.cos(phi),
      this.target.z + radius * Math.sin(phi) * Math.cos(theta),
    );
    this.camera.lookAt(this.target);
    this.camera.updateMatrixWorld(true);
    this.updateCameraClipping();
  }

  // ---------- visibility helpers (SpatialLang sample_raycast path) ----------

  isEffectivelyVisible(obj) {
    let p = obj;
    while (p) {
      if (p.visible === false) return false;
      p = p.parent;
    }
    return true;
  }

  materialOpacity(obj) {
    if (!obj || !obj.material) return 1;
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    let minOp = 1;
    for (let i = 0; i < mats.length; i += 1) {
      const m = mats[i];
      if (!m) continue;
      const op = m.opacity != null ? Number(m.opacity) : 1;
      if (m.transparent || op < 1) minOp = Math.min(minOp, Number.isFinite(op) ? op : 1);
    }
    return minOp;
  }

  isOpaqueOccluder(obj) {
    if (!this.isEffectivelyVisible(obj)) return false;
    if (obj.userData?.isEdge) return false;
    return this.materialOpacity(obj) >= 0.99;
  }

  resolveHitEntityId(hit) {
    if (!hit || !hit.object) return null;
    const obj = hit.object;
    if (hit.instanceId != null && obj.userData?.primitives?.[hit.instanceId]) {
      const p = obj.userData.primitives[hit.instanceId];
      return p.entityId ?? p.id?.split?.(':')?.[0] ?? null;
    }
    let o = obj;
    while (o) {
      if (o.userData?.semanticId) return o.userData.semanticId;
      o = o.parent;
    }
    return null;
  }

  classifyRayHits(hits, ownId) {
    if (!hits || !hits.length) return { kind: 'miss', sid: null, object: null };
    let sawTranslucentOther = false;
    for (let i = 0; i < hits.length; i += 1) {
      const h = hits[i];
      if (!h || !h.object) continue;
      if (!this.isEffectivelyVisible(h.object)) continue;
      if (h.object.userData?.isEdge) continue;
      const sid = this.resolveHitEntityId(h);
      if (sid === ownId) return { kind: 'own', sid, object: h.object, hit: h };
      if (this.isOpaqueOccluder(h.object)) {
        return { kind: 'opaque_other', sid, object: h.object, hit: h };
      }
      sawTranslucentOther = true;
    }
    if (sawTranslucentOther) return { kind: 'translucent_only', sid: null, object: null };
    return { kind: 'miss', sid: null, object: null };
  }

  projectToPixel(vec3, w, h) {
    this._ndc.copy(vec3).project(this.camera);
    if (!Number.isFinite(this._ndc.x) || !Number.isFinite(this._ndc.y) || !Number.isFinite(this._ndc.z)) return null;
    if (this._ndc.z < -1 || this._ndc.z > 1) return null;
    return {
      x: (this._ndc.x * 0.5 + 0.5) * w,
      y: (-this._ndc.y * 0.5 + 0.5) * h,
      z: this._ndc.z,
    };
  }

  entryWorldPoints(entry) {
    const pts = [entry.anchor.clone()];
    for (const p of entry.primitives) {
      const h = p.size?.[1] ?? p.height ?? (p.radius ? p.radius * 2 : 1);
      const w = p.size?.[0] ?? (p.radius ? p.radius * 2 : 1);
      const d = p.size?.[2] ?? (p.radius ? p.radius * 2 : 1);
      const cx = p.position[0];
      const cy = p.position[1];
      const cz = p.position[2];
      // Interior-biased samples (inset 10%)
      const ix = Math.max(0.05, w * 0.1);
      const iy = Math.max(0.05, h * 0.1);
      const iz = Math.max(0.05, d * 0.1);
      pts.push(new THREE.Vector3(cx, cy + h / 2 - iy, cz));
      pts.push(new THREE.Vector3(cx, cy, cz));
      pts.push(new THREE.Vector3(cx - w / 2 + ix, cy + h / 2 - iy, cz - d / 2 + iz));
      pts.push(new THREE.Vector3(cx + w / 2 - ix, cy + h / 2 - iy, cz + d / 2 - iz));
    }
    return pts;
  }

  entryInFrustum(entry) {
    this._projMat.multiplyMatrices(this.camera.projectionMatrix, this.camera.matrixWorldInverse);
    this._frustum.setFromProjectionMatrix(this._projMat);
    // Approximate sphere from primitives
    let minX = Infinity;
    let minY = Infinity;
    let minZ = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    let maxZ = -Infinity;
    for (const p of entry.primitives) {
      const hw = (p.size?.[0] ?? (p.radius ? p.radius * 2 : 1)) / 2;
      const hh = (p.size?.[1] ?? p.height ?? (p.radius ? p.radius * 2 : 1)) / 2;
      const hd = (p.size?.[2] ?? (p.radius ? p.radius * 2 : 1)) / 2;
      minX = Math.min(minX, p.position[0] - hw);
      maxX = Math.max(maxX, p.position[0] + hw);
      minY = Math.min(minY, p.position[1] - hh);
      maxY = Math.max(maxY, p.position[1] + hh);
      minZ = Math.min(minZ, p.position[2] - hd);
      maxZ = Math.max(maxZ, p.position[2] + hd);
    }
    if (!Number.isFinite(minX)) return this._frustum.containsPoint(entry.anchor);
    this._box.min.set(minX, minY, minZ);
    this._box.max.set(maxX, maxY, maxZ);
    this._box.getBoundingSphere(this._sphere);
    return this._frustum.intersectsSphere(this._sphere) || this._frustum.containsPoint(entry.anchor);
  }

  /**
   * Raycast ownership: only meshes with on-screen owned samples become label candidates.
   * Port of SpatialLang sampleVisibility fallback path (no full semantic RT — low-RAM).
   */
  sampleVisibility(entry, w, h) {
    const ownId = entry.id;
    let hitOwn = 0;
    let hitOther = 0;
    const ownedSamples = [];
    const camPos = this.camera.position;

    const considerWorld = (pt) => {
      const dir = pt.clone().sub(camPos);
      const dd = dir.length();
      if (dd < 1e-4) {
        const proj = this.projectToPixel(pt, w, h);
        if (proj && proj.x >= 0 && proj.x <= w && proj.y >= 0 && proj.y <= h) {
          hitOwn += 1;
          ownedSamples.push({ world: pt.clone(), proj });
        }
        return;
      }
      dir.multiplyScalar(1 / dd);
      this.raycaster.set(camPos, dir);
      this.raycaster.near = 0.01;
      this.raycaster.far = dd * 1.08;
      const hits = this.raycaster.intersectObjects(this.selectableMeshes, false);
      const cls = this.classifyRayHits(hits, ownId);
      if (cls.kind === 'own') {
        const world = cls.hit?.point ? cls.hit.point.clone() : pt.clone();
        const proj = this.projectToPixel(world, w, h);
        if (proj && proj.x >= 0 && proj.x <= w && proj.y >= 0 && proj.y <= h) {
          hitOwn += 1;
          ownedSamples.push({ world, proj });
        } else if (proj) {
          hitOwn += 1;
        }
      } else if (cls.kind === 'opaque_other') {
        hitOther += 1;
      }
    };

    for (const pt of this.entryWorldPoints(entry)) considerWorld(pt);

    // Screen-grid samples over projected footprint for partial edge cases
    let minPX = Infinity;
    let minPY = Infinity;
    let maxPX = -Infinity;
    let maxPY = -Infinity;
    let any = false;
    for (const p of entry.primitives) {
      const hw = (p.size?.[0] ?? (p.radius ? p.radius * 2 : 1)) / 2;
      const hh = (p.size?.[1] ?? p.height ?? (p.radius ? p.radius * 2 : 1)) / 2;
      const hd = (p.size?.[2] ?? (p.radius ? p.radius * 2 : 1)) / 2;
      const corners = [
        [p.position[0] - hw, p.position[1] - hh, p.position[2] - hd],
        [p.position[0] + hw, p.position[1] + hh, p.position[2] + hd],
        [p.position[0] - hw, p.position[1] + hh, p.position[2] + hd],
        [p.position[0] + hw, p.position[1] + hh, p.position[2] - hd],
      ];
      for (const c of corners) {
        const proj = this.projectToPixel(this._v.set(c[0], c[1], c[2]), w, h);
        if (!proj) continue;
        any = true;
        minPX = Math.min(minPX, proj.x);
        maxPX = Math.max(maxPX, proj.x);
        minPY = Math.min(minPY, proj.y);
        maxPY = Math.max(maxPY, proj.y);
      }
    }
    if (any) {
      const cminX = Math.max(0, minPX);
      const cminY = Math.max(0, minPY);
      const cmaxX = Math.min(w, maxPX);
      const cmaxY = Math.min(h, maxPY);
      if (cmaxX > cminX && cmaxY > cminY) {
        const xs = [cminX, 0.5 * (cminX + cmaxX), cmaxX];
        const ys = [cminY, 0.5 * (cminY + cmaxY), cmaxY];
        for (const sx of xs) {
          for (const sy of ys) {
            const ndcX = (sx / w) * 2 - 1;
            const ndcY = -(sy / h) * 2 + 1;
            const near = new THREE.Vector3(ndcX, ndcY, -1).unproject(this.camera);
            const far = new THREE.Vector3(ndcX, ndcY, 1).unproject(this.camera);
            const dir = far.sub(near).normalize();
            this.raycaster.set(near, dir);
            this.raycaster.near = 0;
            this.raycaster.far = 1e6;
            const hits = this.raycaster.intersectObjects(this.selectableMeshes, false);
            const cls = this.classifyRayHits(hits, ownId);
            if (cls.kind === 'own') {
              hitOwn += 1;
              ownedSamples.push({
                world: cls.hit?.point?.clone() || near.clone(),
                proj: { x: sx, y: sy, z: 0.4 },
              });
            } else if (cls.kind === 'opaque_other') hitOther += 1;
          }
        }
      }
    }

    const visibleSamples = ownedSamples.filter(
      (s) => s.proj && s.proj.x >= 0 && s.proj.x <= w && s.proj.y >= 0 && s.proj.y <= h,
    );
    let overlayProj = null;
    let overlayWorld = null;
    if (visibleSamples.length) {
      // Prefer sample nearest viewport center
      visibleSamples.sort((a, b) => {
        const da = Math.hypot(a.proj.x - w * 0.5, a.proj.y - h * 0.45);
        const db = Math.hypot(b.proj.x - w * 0.5, b.proj.y - h * 0.45);
        return da - db;
      });
      overlayProj = visibleSamples[0].proj;
      overlayWorld = visibleSamples[0].world;
    }
    const occluded = hitOwn === 0 && hitOther > 0 && visibleSamples.length === 0;
    return {
      occluded,
      hitOwn,
      hitOther,
      visibleSamples,
      overlayProj,
      overlayWorld,
    };
  }

  getReservedUiRects(w, h) {
    // Match Spatial3d chrome so labels never sit under toolbar/stats/card.
    return [
      { x: 10, y: 10, w: Math.max(120, w - 20), h: 40 }, // top toolbar band
      { x: Math.max(0, w - 280), y: 56, w: 270, h: 150 }, // object card + metric detail
      { x: 10, y: Math.max(0, h - 78), w: Math.max(120, w - 20), h: 68 }, // stats rail
      { x: w * 0.5 - 140, y: Math.max(0, h - 130), w: 280, h: 28 }, // viewer hint
      { x: 14, y: Math.max(0, h - 132), w: 150, h: 36 }, // metric scale bar
    ];
  }

  markOverlayDirty() {
    this.overlayDirty = true;
    if (this.overlayTimer) return;
    this.overlayTimer = setTimeout(() => {
      this.overlayTimer = null;
      if (!this.overlayDirty) return;
      this.runOverlayPass();
      this.renderLabels();
    }, OVERLAY_DEBOUNCE_MS);
  }

  runOverlayPass() {
    if (!this.available) return;
    const w = this.canvas.clientWidth || 1;
    const h = this.canvas.clientHeight || 1;
    const reserved = this.getReservedUiRects(w, h);
    const minX = VIEW_INSET;
    const maxX = w - VIEW_INSET;
    const minY = VIEW_INSET + 36;
    const maxY = h - VIEW_INSET - 70;

    const cameraVisibleCandidates = [];
    const entries = [...this.semanticEntries.values()].sort(
      (a, b) => (a.priority ?? 2) - (b.priority ?? 2) || a.id.localeCompare(b.id),
    );

    for (const entry of entries) {
      if (!entry.active) continue;
      if (this.shotHiddenEntityIds.has(entry.id)) continue;
      if (!this.entryInFrustum(entry)) continue;
      const cov = this.sampleVisibility(entry, w, h);
      if (cov.occluded || !cov.overlayProj) continue;
      // Never clamp offscreen non-owned points as anchors (SpatialLang hard rule).
      const proj = cov.overlayProj;
      if (proj.x < 0 || proj.x > w || proj.y < 0 || proj.y > h) continue;
      const size = measureLabel(entry.label, entry.description);
      cameraVisibleCandidates.push({
        id: entry.id,
        label: entry.label,
        desc: entry.description,
        kind: entry.kind,
        proj,
        size,
        entry,
      });
    }

    const freeH = Math.max(1, maxY - minY);
    const freeW = Math.max(1, maxX - minX);
    const densityPressure =
      anchorsTightlyClustered(cameraVisibleCandidates) ||
      cameraVisibleCandidates.length > 6 ||
      (cameraVisibleCandidates.length >= 4 && freeH < 560) ||
      (cameraVisibleCandidates.length >= 3 && freeW < 700);
    // Dense views use one legend entry per semantic kind while retaining one
    // numbered marker per visible instance. Sparse direct labels stay fully
    // individual because they do not use a numbered legend.
    const legendCandidates = densityPressure
      ? groupOverlayCandidates(cameraVisibleCandidates)
      : cameraVisibleCandidates;
    const candidates = prioritizeOverlayCandidates(legendCandidates, { dense: densityPressure });
    const visibleIds = candidates.flatMap((candidate) => candidate.memberIds ?? [candidate.id]);
    const cameraVisibleIds = cameraVisibleCandidates.map((candidate) => candidate.id);
    const preferRail =
      densityPressure ||
      anchorsTightlyClustered(candidates) ||
      candidates.length > 6 ||
      (candidates.length >= 4 && freeH < 560) ||
      (candidates.length >= 3 && freeW < 700);

    let layouts;
    let mode = 'direct';
    if (preferRail) {
      layouts = layoutRailLabels(candidates, minX, maxX, minY, maxY, reserved);
      mode = 'rail';
    } else {
      layouts = tryDirectLabelLayout(candidates, minX, maxX, minY, maxY, reserved);
      if (!layouts) {
        layouts = layoutRailLabels(candidates, minX, maxX, minY, maxY, reserved);
        mode = 'rail';
      } else {
        mode = 'direct';
      }
    }

    // Attach measure for painting
    layouts.forEach((L) => {
      if (!L.chosen.measure) {
        L.chosen.measure = measureLabel(L.c.label, L.c.desc, {
          rail: !!L.chosen.column,
          maxW: L.chosen.rect.w,
        });
      }
    });

    const leaders = [];
    if (mode === 'direct') {
      layouts.forEach((L) => {
        if (L.chosen.badgeOnly || L.chosen.column) return;
        const attachX = L.chosen.rect.x + L.chosen.rect.w / 2;
        const attachY = L.chosen.rect.y + L.chosen.rect.h;
        if (L.chosen.displaced || Math.hypot(attachX - L.c.proj.x, attachY - L.c.proj.y) > 6) {
          leaders.push({
            x1: L.c.proj.x,
            y1: L.c.proj.y,
            x2: attachX,
            y2: attachY,
            id: L.c.id,
          });
        }
      });
      // Drop leaders that cross each other or hit foreign panels
      const clean = [];
      for (const seg of leaders) {
        let bad = false;
        for (const other of clean) {
          if (segmentsForbiddenIntersect(seg.x1, seg.y1, seg.x2, seg.y2, other.x1, other.y1, other.x2, other.y2)) {
            bad = true;
            break;
          }
        }
        if (bad) continue;
        for (const L of layouts) {
          if (L.c.id === seg.id) continue;
          const r = L.chosen.rect;
          const corners = [
            [r.x, r.y],
            [r.x + r.w, r.y],
            [r.x + r.w, r.y + r.h],
            [r.x, r.y + r.h],
          ];
          for (let i = 0; i < 4; i += 1) {
            const a = corners[i];
            const b = corners[(i + 1) % 4];
            if (segmentsForbiddenIntersect(seg.x1, seg.y1, seg.x2, seg.y2, a[0], a[1], b[0], b[1])) {
              bad = true;
              break;
            }
          }
          if (bad) break;
        }
        if (!bad) clean.push(seg);
      }
      this.layoutState.leaders = clean;
    } else {
      this.layoutState.leaders = [];
    }

    this.layoutState.mode = mode;
    this.layoutState.layouts = layouts;
    this.layoutState.visibleIds = visibleIds;
    this.labelCanvas.dataset.visibleLabelCount = String(visibleIds.length);
    this.labelCanvas.dataset.legendEntryCount = String(layouts.length);
    this.labelCanvas.dataset.cameraVisibleLabelCount = String(cameraVisibleIds.length);
    this.labelCanvas.dataset.suppressedLabelCount = String(cameraVisibleIds.length - visibleIds.length);
    this.labelCanvas.dataset.layoutMode = mode;
    this.labelCanvas.dataset.labelCount = String(this.labels.length);
    this.overlayDirty = false;
    this.callbacks.onLabelAudit?.({
      total: this.labels.length,
      visible: visibleIds.length,
      legendEntries: layouts.length,
      cameraVisible: cameraVisibleIds.length,
      suppressed: cameraVisibleIds.length - visibleIds.length,
      mode,
      ids: visibleIds.slice(),
    });
  }

  pick(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    this.pointer.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(this.pointer, this.camera);
    this.raycaster.near = 0;
    this.raycaster.far = 1e6;
    const hits = this.raycaster.intersectObjects(this.selectableMeshes, false);
    const hit = hits.find((h) => h && h.object && !h.object.userData?.isEdge);
    if (!hit) {
      this.callbacks.onSelect?.(null);
      return;
    }
    const hitEntityId = this.resolveHitEntityId(hit);
    const entry = hitEntityId ? this.semanticEntries.get(hitEntityId) : null;
    const primitive = hit.instanceId != null
      ? hit.object.userData.primitives?.[hit.instanceId] ?? null
      : entry?.primitives?.[0] ?? null;
    if (!primitive) {
      this.callbacks.onSelect?.(null);
      return;
    }
    this.callbacks.onSelect?.({
      ...primitive,
      description: entry?.description || primitive.description || this.fallbackDescription(primitive),
      label: entry?.label || primitive.label,
      measurement: this.measurementForEntry(entry, primitive),
    });
  }

  resize() {
    if (!this.available) return;
    const width = Math.max(1, this.canvas.clientWidth);
    const height = Math.max(1, this.canvas.clientHeight);
    const pixelRatio = adaptivePixelRatio(width, height);
    this.renderPixelRatio = pixelRatio;
    this.canvas.dataset.renderPixelRatio = String(roundedMeters(pixelRatio, 3));
    const targetWidth = Math.floor(width * pixelRatio);
    const targetHeight = Math.floor(height * pixelRatio);
    if (this.canvas.width !== targetWidth || this.canvas.height !== targetHeight) {
      const previousAspect = this.camera.aspect;
      this.renderer.setPixelRatio(pixelRatio);
      this.renderer.setSize(width, height, false);
      this.camera.aspect = width / height;
      this.camera.updateProjectionMatrix();
      this.labelCanvas.width = targetWidth;
      this.labelCanvas.height = targetHeight;
      this.labelContext.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
      if (this.world.children.length > 0 && Math.abs(previousAspect - this.camera.aspect) > 0.01) {
        if (this.shotLocked && this.shots[this.shotIndex]) this.applyShot(this.shotIndex);
        else this.fitCamera();
      }
      this.overlayDirty = true;
    }
    if (this.overlayDirty) this.runOverlayPass();
    this.render();
  }

  renderLabels() {
    const width = this.labelCanvas.clientWidth;
    const height = this.labelCanvas.clientHeight;
    const ctx = this.labelContext;
    ctx.clearRect(0, 0, width, height);

    const { layouts, leaders, mode } = this.layoutState;

    // Leaders (sparse continuous — direct mode only)
    if (mode === 'direct' && leaders.length) {
      ctx.strokeStyle = 'rgba(170, 105, 40, 0.85)';
      ctx.lineWidth = 1.25;
      for (const seg of leaders) {
        ctx.beginPath();
        ctx.moveTo(seg.x1, seg.y1);
        ctx.lineTo(seg.x2, seg.y2);
        ctx.stroke();
        // Anchor badge at owned mesh sample
        ctx.fillStyle = 'rgba(255, 248, 230, 0.95)';
        ctx.strokeStyle = 'rgba(160, 80, 30, 0.9)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(seg.x1, seg.y1, 4, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }

    // Numbered mesh badges for rail mode
    if (mode === 'rail') {
      for (const L of layouts) {
        const { c, chosen } = L;
        if (chosen.markerIndex == null) continue;
        const markerPoints = c.markerPoints?.length ? c.markerPoints : [{ id: c.id, proj: c.proj }];
        for (const marker of markerPoints) {
          const bx = marker.proj.x;
          const by = marker.proj.y;
          const r = 8;
          ctx.fillStyle = chosen.markerColor || MARKER_PALETTE[0];
          ctx.strokeStyle = 'rgba(20, 16, 10, 0.85)';
          ctx.lineWidth = 1.25;
          ctx.beginPath();
          ctx.arc(bx, by, r, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = '#1a1208';
          ctx.font = '700 10px Inter, system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(String(chosen.markerIndex), bx, by + 0.5);
        }
      }
    }

    for (const L of layouts) {
      const { c, chosen } = L;
      const rect = chosen.rect;
      const person = c.kind === 'person';
      const rail = !!chosen.column;

      // Panel
      ctx.fillStyle = person ? 'rgba(40, 21, 17, 0.94)' : 'rgba(252, 252, 250, 0.94)';
      ctx.strokeStyle = person
        ? 'rgba(255, 176, 126, 0.9)'
        : chosen.overflow
          ? 'rgba(240, 179, 90, 0.75)'
          : 'rgba(120, 80, 40, 0.75)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (typeof ctx.roundRect === 'function') ctx.roundRect(rect.x, rect.y, rect.w, rect.h, 6);
      else ctx.rect(rect.x, rect.y, rect.w, rect.h);
      ctx.fill();
      ctx.stroke();

      const padX = 6;
      const innerW = rect.w - padX * 2 - (rail && chosen.markerIndex != null ? 18 : 0);
      let textX = rect.x + padX;
      let textY = rect.y + 5;

      if (rail && chosen.markerIndex != null) {
        const badge = 14;
        ctx.fillStyle = chosen.markerColor || MARKER_PALETTE[0];
        ctx.beginPath();
        if (typeof ctx.roundRect === 'function') ctx.roundRect(rect.x + 4, rect.y + 5, badge, badge, 4);
        else ctx.rect(rect.x + 4, rect.y + 5, badge, badge);
        ctx.fill();
        ctx.fillStyle = '#1a1208';
        ctx.font = '700 9px Inter, system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(String(chosen.markerIndex), rect.x + 4 + badge / 2, rect.y + 5 + badge / 2 + 0.5);
        textX = rect.x + 4 + badge + 4;
      }

      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      ctx.font = person ? '700 12px Inter, system-ui, sans-serif' : '700 11px Inter, system-ui, sans-serif';
      ctx.fillStyle = person ? '#ffd8c1' : '#8c200c';
      const nameLines = wrapText(ctx, c.label, Math.max(40, innerW), chosen.measure?.nameLines || 2);
      for (const line of nameLines) {
        ctx.fillText(line, textX, textY);
        textY += chosen.measure?.lhName || 12;
      }
      textY += 2;
      ctx.font = '500 10px Inter, system-ui, sans-serif';
      ctx.fillStyle = person ? 'rgba(255, 216, 193, 0.82)' : 'rgba(28, 30, 36, 0.88)';
      const descLines = wrapText(ctx, c.desc, Math.max(40, innerW), chosen.measure?.descLines || 3);
      for (const line of descLines) {
        ctx.fillText(line, textX, textY);
        textY += chosen.measure?.lhDesc || 11;
      }
    }
    this.renderMetricScaleBar(ctx, width, height);
  }

  renderMetricScaleBar(ctx, width, height) {
    const distanceM = Math.max(0.1, this.camera.position.distanceTo(this.target));
    const visibleHeightM = 2 * distanceM * Math.tan((this.camera.fov * DEG) / 2);
    const metersPerPixel = visibleHeightM / Math.max(1, height);
    const scaleM = niceScaleLength(metersPerPixel, { targetPixels: 96, minPixels: 48, maxPixels: 150 });
    const pixelLength = scaleM / Math.max(metersPerPixel, 1e-9);
    const x = 24;
    const y = Math.max(28, height - 106);
    ctx.save();
    ctx.fillStyle = 'rgba(14, 18, 22, 0.82)';
    ctx.strokeStyle = 'rgba(238, 191, 93, 0.95)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (typeof ctx.roundRect === 'function') ctx.roundRect(x - 10, y - 23, pixelLength + 20, 34, 8);
    else ctx.rect(x - 10, y - 23, pixelLength + 20, 34);
    ctx.fill();
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + pixelLength, y);
    ctx.moveTo(x, y - 5);
    ctx.lineTo(x, y + 5);
    ctx.moveTo(x + pixelLength, y - 5);
    ctx.lineTo(x + pixelLength, y + 5);
    ctx.stroke();
    ctx.fillStyle = 'rgba(245, 242, 234, 0.96)';
    ctx.font = '600 11px Inter, system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(scaleM.toLocaleString(undefined, { maximumFractionDigits: 2 }) + ' m', x + pixelLength / 2, y - 8);
    ctx.restore();
    this.labelCanvas.dataset.scaleBarM = String(scaleM);
  }

  render() {
    if (!this.available || this.contextLost || this.pausedHidden || document.hidden) return;
    this.renderer.render(this.scene, this.camera);
    if (this.overlayDirty) this.runOverlayPass();
    this.renderLabels();
    this.callbacks.onStats?.({
      objects: this.compiledEntityCount,
      calls: this.renderer.info.render.calls,
      triangles: this.renderer.info.render.triangles,
      memory: formatBytes(this.compiledGpuEstimate),
      visibleLabels: this.layoutState.visibleIds.length,
      layoutMode: this.layoutState.mode,
      scale: '1 m grid',
      sceneWidthM: this.sceneMeasurement.bounds?.size?.[0] ?? 0,
      sceneDepthM: this.sceneMeasurement.bounds?.size?.[2] ?? 0,
    });
  }
}

function humanizeLocal(value) {
  const spaced = String(value).replaceAll('_', ' ').replaceAll('-', ' ').replaceAll('.', ' ');
  return spaced.replace(/\b[a-z]/gu, (letter) => letter.toUpperCase());
}
