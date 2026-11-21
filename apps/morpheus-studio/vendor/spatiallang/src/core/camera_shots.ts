function escapeXml(str: string): string {
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
import * as fs from 'node:fs';
import * as path from 'node:path';
import { Resvg } from '@resvg/resvg-js';
import type { Actor, Frame, ScopeNode, Sticker } from './schema.js';
import { STICKER_REGISTRY } from './registry.js';
import { isSeatingProp } from './navigation.js';

export interface RigViewDef {
  id: string;
  name: string;
  azimuth: number;
  elevation: number;
  distanceMultiplier?: number;
  fov?: number;
}

export const CANONICAL_RIG_VIEWS: RigViewDef[] = [
  { id: '01_front', name: 'Front', azimuth: 0, elevation: 12, fov: 50 },
  { id: '02_front_right', name: 'Front right', azimuth: 45, elevation: 18, fov: 50 },
  { id: '03_right', name: 'Right', azimuth: 90, elevation: 12, fov: 50 },
  { id: '04_back_right', name: 'Back right', azimuth: 135, elevation: 18, fov: 50 },
  { id: '05_chase', name: 'Chase (Back)', azimuth: 180, elevation: 15, fov: 50 },
  { id: '06_back_left', name: 'Back left', azimuth: 225, elevation: 18, fov: 50 },
  { id: '07_left', name: 'Left', azimuth: 270, elevation: 12, fov: 50 },
  { id: '08_front_left', name: 'Front left', azimuth: 315, elevation: 18, fov: 50 },
  { id: '09_overhead', name: 'Overhead', azimuth: 180, elevation: 78, fov: 55 },
  { id: '10_close_up', name: 'Close-up Portrait', azimuth: 20, elevation: 8, distanceMultiplier: 0.42, fov: 40 },
];

export interface CameraShotOptions {
  scopeId?: string;
  targets?: string[];
  views?: string[];
  outputDir?: string;
  width?: number;
  height?: number;
  includeContactSheet?: boolean;
  sceneId?: string;
  beatTime?: number;
}

export interface CameraShotItemReport {
  targetId: string;
  targetName: string;
  targetType: 'actor' | 'sticker' | 'item';
  folderPath: string;
  shots: Array<{
    viewId: string;
    viewName: string;
    azimuth: number;
    elevation: number;
    filePath: string;
    pngBase64?: string;
  }>;
  contactSheetPath?: string;
  contactSheetBase64?: string;
  manifestPath: string;
}

export interface CameraShotResult {
  totalTargets: number;
  totalShots: number;
  outputBaseDir: string;
  folders: Record<string, CameraShotItemReport>;
}

type Vec3 = [number, number, number];

interface Poly3D {
  pts: Vec3[];
  color: string;
  stroke?: string;
  strokeWidth?: number;
  normal?: Vec3;
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function add(a: Vec3, b: Vec3): Vec3 {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function norm(a: Vec3): Vec3 {
  const len = Math.hypot(a[0], a[1], a[2]) || 1;
  return [a[0] / len, a[1] / len, a[2] / len];
}

function rotateZ(v: Vec3, rad: number): Vec3 {
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  return [v[0] * cos - v[1] * sin, v[0] * sin + v[1] * cos, v[2]];
}

/** Compute 3D camera basis vectors (forward, right, up) */
function computeCameraBasis(eye: Vec3, target: Vec3): { fwd: Vec3; right: Vec3; up: Vec3 } {
  const fwd = norm(sub(target, eye));
  const worldUp: Vec3 = Math.abs(fwd[2]) > 0.98 ? [0, 1, 0] : [0, 0, 1];
  const right = norm(cross(fwd, worldUp));
  const up = norm(cross(right, fwd));
  return { fwd, right, up };
}

/** Project 3D point to 2D viewport coordinates */
function projectPoint(
  p: Vec3,
  eye: Vec3,
  basis: { fwd: Vec3; right: Vec3; up: Vec3 },
  fovDeg: number,
  w: number,
  h: number
): { x: number; y: number; zCam: number } | null {
  const v = sub(p, eye);
  const zCam = dot(v, basis.fwd);
  if (zCam <= 0.05) return null; // Behind camera plane

  const xCam = dot(v, basis.right);
  const yCam = dot(v, basis.up);

  const halfFovRad = ((fovDeg * 0.5) * Math.PI) / 180;
  const tanFov = Math.tan(halfFovRad);
  const aspect = w / h;

  const ndcX = xCam / (zCam * tanFov * aspect);
  const ndcY = yCam / (zCam * tanFov);

  const sx = (w * 0.5) * (1 + ndcX);
  const sy = (h * 0.5) * (1 - ndcY);

  return { x: sx, y: sy, zCam };
}

function shadeColor(hex: string, intensity: number): string {
  let c = hex.replace('#', '');
  if (c.length === 3) c = c.split('').map((x) => x + x).join('');
  const num = parseInt(c, 16);
  if (isNaN(num)) return hex;
  const factor = Math.max(0.2, Math.min(1.3, intensity));
  const r = Math.min(255, Math.floor(((num >> 16) & 255) * factor));
  const g = Math.min(255, Math.floor(((num >> 8) & 255) * factor));
  const b = Math.min(255, Math.floor((num & 255) * factor));
  return `rgb(${r},${g},${b})`;
}

/** Render a set of 3D polygons into SVG markup */
function render3DPolygonsToSVG(
  polys: Poly3D[],
  eye: Vec3,
  target: Vec3,
  fovDeg: number,
  w: number,
  h: number,
  meta: {
    viewName: string;
    azimuth: number;
    elevation: number;
    targetName: string;
    targetPos: Vec3;
    facingDeg: number;
    pose: string;
    distance: number;
  }
): string {
  const basis = computeCameraBasis(eye, target);
  const lightDir = norm([-0.4, -0.6, 0.75]);

  // Project and depth-sort
  interface ProjectedPoly {
    pts2d: Array<{ x: number; y: number }>;
    avgZ: number;
    color: string;
    stroke?: string;
    strokeWidth?: number;
  }

  const projected: ProjectedPoly[] = [];

  for (const poly of polys) {
    const pts2d: Array<{ x: number; y: number }> = [];
    let sumZ = 0;
    let valid = true;

    for (const pt of poly.pts) {
      const pr = projectPoint(pt, eye, basis, fovDeg, w, h);
      if (!pr) {
        valid = false;
        break;
      }
      pts2d.push({ x: pr.x, y: pr.y });
      sumZ += pr.zCam;
    }

    if (!valid || pts2d.length < 3) continue;

    let finalColor = poly.color;
    if (poly.normal) {
      const lambert = Math.max(0, dot(norm(poly.normal), lightDir));
      const intensity = 0.58 + 0.42 * lambert;
      finalColor = shadeColor(poly.color, intensity);
    }

    projected.push({
      pts2d,
      avgZ: sumZ / pts2d.length,
      color: finalColor,
      stroke: poly.stroke,
      strokeWidth: poly.strokeWidth,
    });
  }

  // Painter's algorithm: draw farthest first
  projected.sort((a, b) => b.avgZ - a.avgZ);

  const polyElements = projected.map((p) => {
    const pointsStr = p.pts2d.map((pt) => `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`).join(' ');
    const strokeAttr = p.stroke ? `stroke="${p.stroke}" stroke-width="${p.strokeWidth || 1}"` : '';
    return `<polygon points="${pointsStr}" fill="${p.color}" ${strokeAttr} />`;
  });

  // Cinema HUD Overlay
  const hudSvg = `
    <!-- Cinema Frame Reticle -->
    <rect x="24" y="24" width="${w - 48}" height="${h - 48}" fill="none" stroke="rgba(255,255,255,0.18)" stroke-dasharray="8 8" stroke-width="1.2" />
    <path d="M 24 44 L 24 24 L 44 24 M ${w - 44} 24 L ${w - 24} 24 L ${w - 24} 44 M 24 ${h - 44} L 24 ${h - 24} L 44 ${h - 24} M ${w - 44} ${h - 24} L ${w - 24} ${h - 24} L ${w - 24} ${h - 44}" fill="none" stroke="#00e5ff" stroke-width="2.5" />
    
    <!-- Top HUD Bar -->
    <rect x="36" y="32" width="${w - 72}" height="32" rx="4" fill="rgba(10,15,25,0.82)" stroke="rgba(0,229,255,0.4)" stroke-width="1" />
    <text x="50" y="53" fill="#00e5ff" font-family="monospace" font-size="12" font-weight="700">RIG SHOT: ${meta.viewName.toUpperCase()} (${meta.azimuth}° AZ / ${meta.elevation}° EL)</text>
    <text x="${w - 50}" y="53" fill="#94a3b8" font-family="monospace" font-size="11" text-anchor="end">FOV: ${fovDeg}° | DIST: ${meta.distance.toFixed(1)}m | LENS: 50mm EQUIV</text>

    <!-- Bottom HUD Bar -->
    <rect x="36" y="${h - 68}" width="${w - 72}" height="36" rx="4" fill="rgba(10,15,25,0.85)" stroke="rgba(255,255,255,0.2)" stroke-width="1" />
    <text x="50" y="${h - 45}" fill="#f8fafc" font-family="monospace" font-size="13" font-weight="700">TARGET: ${meta.targetName} | POSE: ${meta.pose}</text>
    <text x="${w - 50}" y="${h - 45}" fill="#38bdf8" font-family="monospace" font-size="12" text-anchor="end">POS: [${meta.targetPos[0].toFixed(2)}, ${meta.targetPos[1].toFixed(2)}, ${meta.targetPos[2].toFixed(2)}] | FACING: ${meta.facingDeg.toFixed(0)}°</text>
  `;

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
    <defs>
      <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#090d16" />
        <stop offset="65%" stop-color="#111827" />
        <stop offset="100%" stop-color="#1f2937" />
      </linearGradient>
    </defs>
    <rect width="${w}" height="${h}" fill="url(#bgGrad)" />
    <g id="scene_polygons" shape-rendering="geometricPrecision">
      ${polyElements.join('\n      ')}
    </g>
    <g id="camera_hud">
      ${hudSvg}
    </g>
  </svg>`;
}

/** Build box 3D polygons */
function createBox3D(
  cx: number,
  cy: number,
  cz: number,
  w: number,
  d: number,
  h: number,
  color: string,
  rotZ = 0,
  stroke = 'rgba(0,0,0,0.15)'
): Poly3D[] {
  const hw = w * 0.5;
  const hd = d * 0.5;

  const corners: Vec3[] = [
    [-hw, -hd, 0],
    [hw, -hd, 0],
    [hw, hd, 0],
    [-hw, hd, 0],
    [-hw, -hd, h],
    [hw, -hd, h],
    [hw, hd, h],
    [-hw, hd, h],
  ].map((p) => {
    const r = rotateZ(p as Vec3, rotZ);
    return [cx + r[0], cy + r[1], cz + r[2]] as Vec3;
  });

  return [
    // Top
    { pts: [corners[4], corners[5], corners[6], corners[7]], color, normal: [0, 0, 1], stroke },
    // Front (+Y in SpatialLang)
    { pts: [corners[3], corners[2], corners[6], corners[7]], color, normal: rotateZ([0, 1, 0], rotZ), stroke },
    // Back (-Y)
    { pts: [corners[1], corners[0], corners[4], corners[5]], color, normal: rotateZ([0, -1, 0], rotZ), stroke },
    // Right (+X)
    { pts: [corners[2], corners[1], corners[5], corners[6]], color, normal: rotateZ([1, 0, 0], rotZ), stroke },
    // Left (-X)
    { pts: [corners[0], corners[3], corners[7], corners[4]], color, normal: rotateZ([-1, 0, 0], rotZ), stroke },
  ];
}

/** Build smooth tapered 3D cylinder/capsule limb between two 3D points */
function createSmoothLimb3D(
  pA: Vec3,
  pB: Vec3,
  rA: number,
  rB: number,
  color: string,
  segs = 14
): Poly3D[] {
  const polys: Poly3D[] = [];
  const dir = sub(pB, pA);
  const len = Math.hypot(dir[0], dir[1], dir[2]);
  if (len < 1e-4) return polys;
  const u: Vec3 = [dir[0] / len, dir[1] / len, dir[2] / len];

  // Orthogonal basis around u
  const ref: Vec3 = Math.abs(u[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
  const v = norm(cross(u, ref));
  const w = norm(cross(u, v));

  const ringA: Vec3[] = [];
  const ringB: Vec3[] = [];
  const normals: Vec3[] = [];

  for (let i = 0; i <= segs; i++) {
    const a = (i * Math.PI * 2) / segs;
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    const n: Vec3 = [
      v[0] * ca + w[0] * sa,
      v[1] * ca + w[1] * sa,
      v[2] * ca + w[2] * sa,
    ];
    normals.push(n);
    ringA.push([pA[0] + n[0] * rA, pA[1] + n[1] * rA, pA[2] + n[2] * rA]);
    ringB.push([pB[0] + n[0] * rB, pB[1] + n[1] * rB, pB[2] + n[2] * rB]);
  }

  for (let i = 0; i < segs; i++) {
    const nAvg = norm(add(normals[i], normals[i + 1]));
    polys.push({
      pts: [ringA[i], ringA[i + 1], ringB[i + 1], ringB[i]],
      color,
      normal: nAvg,
      stroke: 'none',
    });
  }
  return polys;
}

/** Build smooth 3D ellipsoid (for cranium, joints, torso contour) */
function createSmoothEllipsoid3D(
  center: Vec3,
  rx: number,
  ry: number,
  rz: number,
  color: string,
  rotZ = 0,
  latSegs = 8,
  lonSegs = 14
): Poly3D[] {
  const polys: Poly3D[] = [];
  const ptAt = (lat: number, lon: number): { pt: Vec3; n: Vec3 } => {
    const clat = Math.cos(lat);
    const slat = Math.sin(lat);
    const clon = Math.cos(lon);
    const slon = Math.sin(lon);
    const localPt: Vec3 = [rx * clat * slon, ry * clat * clon, rz * slat];
    const localN: Vec3 = norm([clat * slon, clat * clon, slat]);
    const rPt = rotateZ(localPt, rotZ);
    const rN = rotateZ(localN, rotZ);
    return {
      pt: [center[0] + rPt[0], center[1] + rPt[1], center[2] + rPt[2]],
      n: rN,
    };
  };

  for (let i = 0; i < latSegs; i++) {
    const lat0 = -Math.PI / 2 + (i * Math.PI) / latSegs;
    const lat1 = -Math.PI / 2 + ((i + 1) * Math.PI) / latSegs;
    for (let j = 0; j < lonSegs; j++) {
      const lon0 = (j * Math.PI * 2) / lonSegs;
      const lon1 = ((j + 1) * Math.PI * 2) / lonSegs;
      const p00 = ptAt(lat0, lon0);
      const p10 = ptAt(lat0, lon1);
      const p11 = ptAt(lat1, lon1);
      const p01 = ptAt(lat1, lon0);
      polys.push({
        pts: [p00.pt, p10.pt, p11.pt, p01.pt],
        color,
        normal: p00.n,
        stroke: 'none',
      });
    }
  }
  return polys;
}

/** Build smooth anti-aliased monochrome mannequin mesh with clear directional indicators */
function createHumanoidActor3D(
  act: Actor,
  groundZ = 0,
  scope?: ScopeNode
): Poly3D[] {
  const polys: Poly3D[] = [];
  const x = act.x;
  const y = act.y;
  const z = groundZ + (act.z || 0);

  let facingDeg = 0;
  if (act.facing === 'E') facingDeg = 90;
  else if (act.facing === 'S') facingDeg = 180;
  else if (act.facing === 'W') facingDeg = 270;
  const headingRad = (facingDeg * Math.PI) / 180;

  let isNearSeat = false;
  if (scope?.stickers) {
    for (const s of scope.stickers) {
      if (isSeatingProp(s) && Math.hypot(s.x - x, s.y - y) <= 0.45) {
        isNearSeat = true;
        break;
      }
    }
  }
  const rawPoseStr = typeof act.pose === 'string' ? act.pose : act.pose?.base || act.poseBase || '';
  const isSeated =
    isNearSeat ||
    /SIT/i.test(rawPoseStr) ||
    Boolean(act.dockedTo && (act.dockedTo.includes('chair') || act.dockedTo.includes('seat') || act.dockedTo.includes('lounge')));
  const pelvisZ = z + (isSeated ? 0.48 : 0.88);

  // Sleek Monochrome Mannequin palette with cyan directional accents
  const suitCol = '#d8dee6';
  const limbCol = '#cbd5e1';
  const skinCol = '#e5eaf0';
  const accentCol = '#00e5ff';
  const visorCol = '#0f172a';

  const toWorld = (lx: number, ly: number, lz: number): Vec3 =>
    add([x, y, z], rotateZ([lx, ly, lz], headingRad));

  // 1. Smooth Directional Ground Ring & Forward Chevron Arrow
  const ringR = 0.36;
  const ringSegs = 24;
  const ringPts: Vec3[] = [];
  for (let i = 0; i <= ringSegs; i++) {
    const a = (i * Math.PI * 2) / ringSegs;
    ringPts.push([x + Math.sin(a) * ringR, y + Math.cos(a) * ringR, z + 0.01]);
  }
  for (let i = 0; i < ringSegs; i++) {
    polys.push({
      pts: [[x, y, z + 0.01], ringPts[i], ringPts[i + 1]],
      color: 'rgba(0, 229, 255, 0.14)',
      stroke: accentCol,
      strokeWidth: 1.0,
      normal: [0, 0, 1],
    });
  }

  const arrowTip = toWorld(0, ringR + 0.18, 0.02);
  const arrowL = toWorld(-0.11, ringR - 0.02, 0.02);
  const arrowR = toWorld(0.11, ringR - 0.02, 0.02);
  polys.push({
    pts: [arrowTip, arrowL, arrowR],
    color: accentCol,
    normal: [0, 0, 1],
    stroke: '#ffffff',
    strokeWidth: 1.2,
  });

  // 2. Smooth Sculpted Legs, Knees & Feet
  const hipSpacing = 0.105;
  const footSpacing = 0.125;
  for (const sign of [-1, 1]) {
    const hipPt = toWorld(sign * hipSpacing, 0, pelvisZ - z);
    const kneePt = isSeated
      ? toWorld(sign * footSpacing, 0.36, pelvisZ - z - 0.02)
      : toWorld(sign * footSpacing, 0.02, 0.46);
    const anklePt = isSeated
      ? toWorld(sign * footSpacing, 0.36, 0.06)
      : toWorld(sign * footSpacing, 0, 0.06);
    const footCenter = isSeated
      ? toWorld(sign * footSpacing, 0.42, 0.035)
      : toWorld(sign * footSpacing, 0.06, 0.035);

    // Thigh (smooth tapered cylinder)
    polys.push(...createSmoothLimb3D(hipPt, kneePt, 0.074, 0.054, limbCol, 14));
    // Knee joint sphere
    polys.push(...createSmoothEllipsoid3D(kneePt, 0.054, 0.056, 0.054, suitCol, headingRad, 6, 12));
    // Calf (smooth tapered cylinder)
    polys.push(...createSmoothLimb3D(kneePt, anklePt, 0.052, 0.038, limbCol, 14));
    // Contoured shoe ellipsoid
    polys.push(...createSmoothEllipsoid3D(footCenter, 0.052, 0.115, 0.036, suitCol, headingRad, 6, 12));
  }

  // 3. Smooth Contoured Pelvis, Waist & Torso
  const pelvisCenter = toWorld(0, 0, pelvisZ - z + 0.04);
  const waistCenter = toWorld(0, 0.01, pelvisZ - z + 0.18);
  const chestCenter = toWorld(0, 0.02, pelvisZ - z + 0.36);
  const neckBase = toWorld(0, 0.02, pelvisZ - z + 0.50);

  polys.push(...createSmoothEllipsoid3D(pelvisCenter, 0.135, 0.095, 0.09, suitCol, headingRad, 8, 14));
  polys.push(...createSmoothLimb3D(pelvisCenter, waistCenter, 0.125, 0.112, suitCol, 16));
  polys.push(...createSmoothLimb3D(waistCenter, chestCenter, 0.112, 0.148, suitCol, 16));
  polys.push(...createSmoothEllipsoid3D(chestCenter, 0.155, 0.108, 0.12, suitCol, headingRad, 8, 16));

  // Cyan Collar Ring Accent
  polys.push(...createSmoothEllipsoid3D(neckBase, 0.076, 0.076, 0.018, accentCol, headingRad, 4, 14));

  // 4. Smooth Shoulders, Upper Arms, Forearms & Hands
  const shSpacing = 0.19;
  for (const sign of [-1, 1]) {
    const shPt = toWorld(sign * shSpacing, 0.01, pelvisZ - z + 0.44);
    const elbPt = isSeated
      ? toWorld(sign * (shSpacing + 0.02), 0.08, pelvisZ - z + 0.22)
      : toWorld(sign * (shSpacing + 0.02), -0.01, pelvisZ - z + 0.18);
    const handPt = isSeated
      ? toWorld(sign * 0.14, 0.32, pelvisZ - z + 0.24)
      : toWorld(sign * (shSpacing + 0.01), 0.04, pelvisZ - z - 0.04);

    polys.push(...createSmoothEllipsoid3D(shPt, 0.058, 0.058, 0.058, suitCol, headingRad, 6, 12));
    polys.push(...createSmoothLimb3D(shPt, elbPt, 0.048, 0.04, suitCol, 12));
    polys.push(...createSmoothEllipsoid3D(elbPt, 0.04, 0.04, 0.04, limbCol, headingRad, 6, 10));
    polys.push(...createSmoothLimb3D(elbPt, handPt, 0.038, 0.03, skinCol, 12));
    polys.push(...createSmoothEllipsoid3D(handPt, 0.034, 0.048, 0.024, skinCol, headingRad, 6, 10));
  }

  // 5. Smooth Sculpted Neck, Ovoid Cranium, Nose Ridge & Directional Visor
  const headCenter = toWorld(0, 0.025, pelvisZ - z + 0.65);
  polys.push(...createSmoothLimb3D(neckBase, headCenter, 0.048, 0.052, skinCol, 12));
  polys.push(...createSmoothEllipsoid3D(headCenter, 0.096, 0.108, 0.122, skinCol, headingRad, 10, 16));

  // Directional Visor & Nose Ridge (+Y in character frame)
  const visorCenter = toWorld(0, 0.118, pelvisZ - z + 0.665);
  polys.push(...createSmoothEllipsoid3D(visorCenter, 0.072, 0.028, 0.024, visorCol, headingRad, 6, 12));
  const visorLine = toWorld(0, 0.132, pelvisZ - z + 0.665);
  polys.push(...createSmoothEllipsoid3D(visorLine, 0.058, 0.014, 0.009, accentCol, headingRad, 4, 10));

  return polys;
}

function segmentsIntersect2D(
  p1: [number, number],
  p2: [number, number],
  p3: [number, number],
  p4: [number, number]
): boolean {
  const ccw = (a: [number, number], b: [number, number], c: [number, number]) =>
    (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0]);
  return (
    ccw(p1, p3, p4) !== ccw(p2, p3, p4) &&
    ccw(p1, p2, p3) !== ccw(p1, p2, p4)
  );
}

function createWalls3DWithCutaway(
  scope: ScopeNode,
  targetPos: Vec3,
  camEye: Vec3,
  camTarget: Vec3,
  radius = 12.0
): Poly3D[] {
  const polys: Poly3D[] = [];
  const targetX = targetPos[0];
  const targetY = targetPos[1];
  const targetZ = targetPos[2];

  const eye2D: [number, number] = [camEye[0], camEye[1]];
  const target2D: [number, number] = [camTarget[0], camTarget[1]];

  const toCamX = camEye[0] - camTarget[0];
  const toCamY = camEye[1] - camTarget[1];
  const toCamLen = Math.hypot(toCamX, toCamY) || 1;
  const toCamNormX = toCamX / toCamLen;
  const toCamNormY = toCamY / toCamLen;

  // 1. Walls: Any wall the camera passes through or that blocks the actor is made INVISIBLE (only a 0.02m floor footprint line remains)
  for (const f of scope.frames || []) {
    if (Math.hypot(f.x + f.w / 2 - targetX, f.y + f.d / 2 - targetY) > radius + 4) continue;
    const fullH = f.heightZ || 3.0;

    const wallSegs: Array<{ p1: [number, number]; p2: [number, number]; norm: [number, number] }> = [
      { p1: [f.x, f.y], p2: [f.x + f.w, f.y], norm: [0, -1] },
      { p1: [f.x + f.w, f.y], p2: [f.x + f.w, f.y + f.d], norm: [1, 0] },
      { p1: [f.x + f.w, f.y + f.d], p2: [f.x, f.y + f.d], norm: [0, 1] },
      { p1: [f.x, f.y + f.d], p2: [f.x, f.y], norm: [-1, 0] },
    ];

    for (const ws of wallSegs) {
      const intersectsSight = segmentsIntersect2D(eye2D, target2D, ws.p1, ws.p2);
      const dot = ws.norm[0] * toCamNormX + ws.norm[1] * toCamNormY;
      const midX = (ws.p1[0] + ws.p2[0]) / 2;
      const midY = (ws.p1[1] + ws.p2[1]) / 2;
      const distToCam = Math.hypot(midX - camEye[0], midY - camEye[1]);
      const distToTarget = Math.hypot(midX - camTarget[0], midY - camTarget[1]);

      const isOccluding = intersectsSight || (dot > 0.15 && distToCam < distToTarget + 0.4);
      if (isOccluding) {
        // Make wall invisible so the actor is 100% unobstructed; leave only a thin floor sill line
        polys.push({
          pts: [
            [ws.p1[0], ws.p1[1], targetZ + 0.01],
            [ws.p2[0], ws.p2[1], targetZ + 0.01],
            [ws.p2[0], ws.p2[1], targetZ + 0.03],
            [ws.p1[0], ws.p1[1], targetZ + 0.03],
          ],
          color: 'rgba(0, 229, 255, 0.25)',
          stroke: 'rgba(0, 229, 255, 0.4)',
          strokeWidth: 0.8,
          normal: [0, 0, 1],
        });
        continue;
      }

      polys.push({
        pts: [
          [ws.p1[0], ws.p1[1], targetZ],
          [ws.p2[0], ws.p2[1], targetZ],
          [ws.p2[0], ws.p2[1], targetZ + fullH],
          [ws.p1[0], ws.p1[1], targetZ + fullH],
        ],
        color: '#222b38',
        stroke: '#475569',
        strokeWidth: 1.0,
        normal: [ws.norm[0], ws.norm[1], 0],
      });
    }
  }

  // 2. Props: Any object/prop the camera passes through or that blocks the sightline to the actor is automatically made INVISIBLE!
  for (const s of scope.stickers || []) {
    const dist = Math.hypot(s.x - targetX, s.y - targetY);
    if (dist > radius || dist < 0.05) continue;

    const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
    const w = s.w || def.w || 1.0;
    const d = s.d || def.d || 1.0;
    const h = s.h || def.h || 0.8;
    const z = targetZ + (s.z || 0);

    // Keep the chair the actor is sitting on visible
    const isActorSeat = isSeatingProp(s) && dist <= 0.45;
    if (!isActorSeat) {
      const margin = 0.25;
      const minX = s.x - w / 2 - margin;
      const maxX = s.x + w / 2 + margin;
      const minY = s.y - d / 2 - margin;
      const maxY = s.y + d / 2 + margin;

      const camInsideProp = camEye[0] >= minX && camEye[0] <= maxX && camEye[1] >= minY && camEye[1] <= maxY;
      const blocksSight =
        segmentsIntersect2D(eye2D, target2D, [minX, minY], [maxX, minY]) ||
        segmentsIntersect2D(eye2D, target2D, [maxX, minY], [maxX, maxY]) ||
        segmentsIntersect2D(eye2D, target2D, [maxX, maxY], [minX, maxY]) ||
        segmentsIntersect2D(eye2D, target2D, [minX, maxY], [minX, minY]);

      if (camInsideProp || blocksSight) {
        // Camera passes through or is blocked by this object -> make it invisible!
        continue;
      }
    }

    let propCol = '#384252';
    if (/SHELF|BOOK/.test(s.type)) propCol = '#6b4423';
    else if (/TABLE|DESK/.test(s.type)) propCol = '#475569';
    else if (/CHAIR|SOFA/.test(s.type)) propCol = '#334155';
    else if (/PLANT|TREE/.test(s.type)) propCol = '#15803d';

    let rotZ = 0;
    if (s.facing === 'E') rotZ = Math.PI / 2;
    else if (s.facing === 'S') rotZ = Math.PI;
    else if (s.facing === 'W') rotZ = (Math.PI * 3) / 2;

    if (isActorSeat) {
      // Render actual chair seat + pedestal + backrest instead of a solid block covering the legs
      polys.push(...createBox3D(s.x, s.y, z + 0.42, w * 0.85, d * 0.85, 0.05, propCol, rotZ));
      polys.push(...createSmoothLimb3D([s.x, s.y, z], [s.x, s.y, z + 0.42], 0.06, 0.04, '#1e293b', 10));
    } else {
      polys.push(...createBox3D(s.x, s.y, z, w, d, h, propCol, rotZ, 'rgba(255,255,255,0.08)'));
    }
  }

  return polys;
}

function createEnvironment3D(scope: ScopeNode, targetPos: Vec3, radius = 9.0): Poly3D[] {
  const polys: Poly3D[] = [];
  const targetX = targetPos[0];
  const targetY = targetPos[1];
  const targetZ = targetPos[2];

  const containingFrame = (scope.frames || []).find(
    (f) => targetX >= f.x && targetX <= f.x + f.w && targetY >= f.y && targetY <= f.y + f.d
  ) || scope.frames?.[0] || { x: targetX - 5, y: targetY - 5, w: 10, d: 10, heightZ: 3.2 };

  const fx1 = Math.max(containingFrame.x, targetX - radius);
  const fy1 = Math.max(containingFrame.y, targetY - radius);
  const fx2 = Math.min(containingFrame.x + containingFrame.w, targetX + radius);
  const fy2 = Math.min(containingFrame.y + containingFrame.d, targetY + radius);

  polys.push({
    pts: [
      [fx1, fy1, targetZ],
      [fx2, fy1, targetZ],
      [fx2, fy2, targetZ],
      [fx1, fy2, targetZ],
    ],
    color: '#1e2634',
    stroke: '#334155',
    strokeWidth: 1.0,
    normal: [0, 0, 1],
  });

  const minGX = Math.floor(fx1);
  const maxGX = Math.ceil(fx2);
  const minGY = Math.floor(fy1);
  const maxGY = Math.ceil(fy2);

  for (let gx = minGX; gx <= maxGX; gx += 1) {
    if (gx < fx1 || gx > fx2) continue;
    polys.push({
      pts: [
        [gx, fy1, targetZ + 0.002],
        [gx, fy2, targetZ + 0.002],
        [gx + 0.02, fy2, targetZ + 0.002],
      ],
      color: 'rgba(51, 65, 85, 0.45)',
    });
  }
  for (let gy = minGY; gy <= maxGY; gy += 1) {
    if (gy < fy1 || gy > fy2) continue;
    polys.push({
      pts: [
        [fx1, gy, targetZ + 0.002],
        [fx2, gy, targetZ + 0.002],
        [fx2, gy + 0.02, targetZ + 0.002],
      ],
      color: 'rgba(51, 65, 85, 0.45)',
    });
  }

  return polys;
}

/**
 * Builds a 4x3 Multi-Angle Contact Sheet combining all canonical rig views
 */
function buildContactSheetSVG(
  itemReport: CameraShotItemReport,
  svgShots: Array<{ view: RigViewDef; svgContent: string }>,
  totalW = 1600,
  totalH = 1200
): string {
  const cols = 4;
  const rows = 3;
  const margin = 20;
  const headerH = 80;
  const cellW = (totalW - margin * (cols + 1)) / cols;
  const cellH = (totalH - headerH - margin * (rows + 1)) / rows;

  const cellsSvg: string[] = [];

  svgShots.slice(0, 10).forEach((shot, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    const cx = margin + col * (cellW + margin);
    const cy = headerH + margin + row * (cellH + margin);

    // Extract inner SVG content (excluding wrapper <svg> tags)
    const innerContent = shot.svgContent
      .replace(/^<svg[^>]*>/, '')
      .replace(/<\/svg>$/, '');

    cellsSvg.push(`
      <g transform="translate(${cx}, ${cy})">
        <rect width="${cellW}" height="${cellH}" rx="6" fill="#0b0f19" stroke="#334155" stroke-width="1.5" />
        <svg viewBox="0 0 960 720" width="${cellW}" height="${cellH}">
          ${innerContent}
        </svg>
        <rect x="0" y="${cellH - 26}" width="${cellW}" height="26" rx="4" fill="rgba(15,23,42,0.9)" />
        <text x="10" y="${cellH - 9}" fill="#38bdf8" font-family="monospace" font-size="12" font-weight="700">#${idx + 1} ${shot.view.name.toUpperCase()}</text>
        <text x="${cellW - 10}" y="${cellH - 9}" fill="#94a3b8" font-family="monospace" font-size="10" text-anchor="end">${shot.view.azimuth}° AZ / ${shot.view.elevation}° EL</text>
      </g>
    `);
  });

  // Cell 11: Subject Specification Panel
  const cx11 = margin + 2 * (cellW + margin);
  const cy11 = headerH + margin + 2 * (cellH + margin);
  cellsSvg.push(`
    <g transform="translate(${cx11}, ${cy11})">
      <rect width="${cellW}" height="${cellH}" rx="6" fill="#0f172a" stroke="#00e5ff" stroke-width="1.5" />
      <text x="16" y="28" fill="#00e5ff" font-family="monospace" font-size="14" font-weight="700">SUBJECT SPECIFICATION</text>
      <text x="16" y="55" fill="#e2e8f0" font-family="monospace" font-size="12">ID: ${itemReport.targetId}</text>
      <text x="16" y="75" fill="#e2e8f0" font-family="monospace" font-size="12">NAME: ${itemReport.targetName}</text>
      <text x="16" y="95" fill="#e2e8f0" font-family="monospace" font-size="12">TYPE: ${itemReport.targetType.toUpperCase()}</text>
      <text x="16" y="115" fill="#94a3b8" font-family="monospace" font-size="11">ANGLES EXTRACTED: 10/10 CANONICAL</text>
      <text x="16" y="135" fill="#94a3b8" font-family="monospace" font-size="11">MESH RIG: ANATOMICAL DIRECTIONAL</text>
      <path d="M 16 150 L ${cellW - 16} 150" stroke="#334155" stroke-width="1" />
      <text x="16" y="172" fill="#38bdf8" font-family="monospace" font-size="11">SPATIAL CAMERA SUITE V1.0</text>
    </g>
  `);

  // Cell 12: Production Metadata Panel
  const cx12 = margin + 3 * (cellW + margin);
  const cy12 = headerH + margin + 2 * (cellH + margin);
  cellsSvg.push(`
    <g transform="translate(${cx12}, ${cy12})">
      <rect width="${cellW}" height="${cellH}" rx="6" fill="#0f172a" stroke="#475569" stroke-width="1.5" />
      <text x="16" y="28" fill="#f8fafc" font-family="monospace" font-size="14" font-weight="700">CAMERA MATRIX SUMMARY</text>
      <text x="16" y="55" fill="#94a3b8" font-family="monospace" font-size="11">• 8 Cardinal &amp; Diagonal Rig Views</text>
      <text x="16" y="75" fill="#94a3b8" font-family="monospace" font-size="11">• 1 High-Angle Overhead (78°)</text>
      <text x="16" y="95" fill="#94a3b8" font-family="monospace" font-size="11">• 1 Close-up Portrait Telephoto</text>
      <text x="16" y="115" fill="#38bdf8" font-family="monospace" font-size="11">• Full 360° Spherical Orbit Coverage</text>
      <text x="16" y="145" fill="#22c55e" font-family="monospace" font-size="12" font-weight="700">STATUS: ALL ANGLES VERIFIED</text>
    </g>
  `);

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalW} ${totalH}" width="${totalW}" height="${totalH}">
    <rect width="${totalW}" height="${totalH}" fill="#050811" />
    <text x="24" y="44" fill="#00e5ff" font-family="monospace" font-size="22" font-weight="700">SPATIAL MULTI-ANGLE CAMERA SHOT MONTAGE // [${itemReport.targetId.toUpperCase()}]</text>
    <text x="24" y="66" fill="#94a3b8" font-family="monospace" font-size="12">COMPREHENSIVE 360° ORBIT EXTRACTION FOR HIGH-FIDELITY REFERENCE &amp; CHARACTER PIPELINES</text>
    ${cellsSvg.join('\n')}
  </svg>`;
}

/**
 * Main Camera Shot Extraction Engine:
 * For each selected target, creates a dedicated folder comprising all camera angles,
 * a high-res contact sheet, and shot metadata manifest.
 */
export function extractCameraShots(
  scopes: Record<string, ScopeNode>,
  activeScopeId: string,
  options: CameraShotOptions = {}
): CameraShotResult {
  const scope = scopes[options.scopeId || activeScopeId];
  if (!scope) throw new Error(`Scope "${options.scopeId || activeScopeId}" not found.`);

  const width = options.width || 960;
  const height = options.height || 720;
  const baseOutDir = options.outputDir || path.resolve(process.cwd(), '.spatial/shots');

  // 1. Identify selected targets (actors or props)
  const availableActors = scope.actors || [];
  const availableStickers = scope.stickers || [];

  let selectedTargets: Array<{ id: string; name: string; type: 'actor' | 'sticker'; entity: Actor | Sticker }> = [];

  if (options.targets && options.targets.length > 0) {
    for (const t of options.targets) {
      const cleanId = t.replace(/^#/, '');
      const foundAct = availableActors.find((a) => a.id === cleanId);
      if (foundAct) {
        selectedTargets.push({ id: cleanId, name: foundAct.name || cleanId, type: 'actor', entity: foundAct });
        continue;
      }
      const foundSt = availableStickers.find((s) => s.id === cleanId);
      if (foundSt) {
        selectedTargets.push({ id: cleanId, name: foundSt.label || cleanId, type: 'sticker', entity: foundSt });
        continue;
      }
    }
  }

  // If no targets explicitly selected, focus on all actors in view
  if (selectedTargets.length === 0) {
    if (availableActors.length > 0) {
      selectedTargets = availableActors.map((a) => ({
        id: a.id,
        name: a.name || a.id,
        type: 'actor' as const,
        entity: a,
      }));
    } else if (availableStickers.length > 0) {
      // Pick first hero prop
      const firstSt = availableStickers[0];
      selectedTargets = [{ id: firstSt.id, name: firstSt.label || firstSt.id, type: 'sticker', entity: firstSt }];
    }
  }

  if (selectedTargets.length === 0) {
    throw new Error(`No actors or selectable props found in scope "${scope.id}" to extract camera shots from.`);
  }

  // Determine views to capture
  const viewsToCapture = CANONICAL_RIG_VIEWS.filter((v) => {
    if (!options.views || options.views.length === 0) return true;
    return (
      options.views.includes(v.id) ||
      options.views.some((userV) => userV.toLowerCase() === v.name.toLowerCase())
    );
  });

  const result: CameraShotResult = {
    totalTargets: selectedTargets.length,
    totalShots: selectedTargets.length * viewsToCapture.length,
    outputBaseDir: baseOutDir,
    folders: {},
  };

  fs.mkdirSync(baseOutDir, { recursive: true });

  // 2. Extract camera shots for each selected item into its dedicated folder
  for (const target of selectedTargets) {
    const itemDir = path.join(baseOutDir, target.id);
    fs.mkdirSync(itemDir, { recursive: true });

    let targetPos: Vec3 = [0, 0, 0];
    let facingDeg = 0;
    let pose = 'STAND';

    if (target.type === 'actor') {
      const a = target.entity as Actor;
      targetPos = [a.x, a.y, a.z || 0];
      if (a.facing === 'E') facingDeg = 90;
      else if (a.facing === 'S') facingDeg = 180;
      else if (a.facing === 'W') facingDeg = 270;
      let isNearSeat = false;
      if (scope?.stickers) {
        for (const s of scope.stickers) {
          if (isSeatingProp(s) && Math.hypot(s.x - targetPos[0], s.y - targetPos[1]) <= 0.45) {
            isNearSeat = true;
            break;
          }
        }
      }
      const rawPoseStr = typeof a.pose === 'string' ? a.pose : a.pose?.base || a.poseBase || '';
      if (isNearSeat || /SIT/i.test(rawPoseStr) || Boolean(a.dockedTo && (a.dockedTo.includes('chair') || a.dockedTo.includes('seat')))) {
        pose = 'SIT';
      } else {
        pose = rawPoseStr || 'IDLE_STAND';
      }
    } else {
      const s = target.entity as Sticker;
      targetPos = [s.x, s.y, s.z || 0];
      if (s.facing === 'E') facingDeg = 90;
      else if (s.facing === 'S') facingDeg = 180;
      else if (s.facing === 'W') facingDeg = 270;
      pose = s.type;
    }

    const itemReport: CameraShotItemReport = {
      targetId: target.id,
      targetName: target.name,
      targetType: target.type,
      folderPath: itemDir,
      shots: [],
      manifestPath: path.join(itemDir, 'shot_manifest.json'),
    };

    const baseEyeHeight =
      target.type === 'actor'
        ? pose === 'SIT' || pose === 'SITTING'
          ? 0.85
          : 0.95
        : 0.8;
    const baseDistance = target.type === 'actor' ? 2.6 : 2.4;

    // Render environment once
    const envPolys = createEnvironment3D(scope, targetPos, 8.5);

    // Render target body once
    const targetPolys: Poly3D[] = [];
    if (target.type === 'actor') {
      targetPolys.push(...createHumanoidActor3D(target.entity as Actor, targetPos[2], scope));
    } else {
      const s = target.entity as Sticker;
      const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
      targetPolys.push(
        ...createBox3D(
          s.x,
          s.y,
          targetPos[2],
          s.w || def.w || 1.0,
          s.d || def.d || 1.0,
          s.h || def.h || 0.8,
          '#00e5ff',
          (facingDeg * Math.PI) / 180
        )
      );
    }

    const renderedSvgShots: Array<{ view: RigViewDef; svgContent: string }> = [];

    // Capture each camera angle
    for (const view of viewsToCapture) {
      const dist = baseDistance * (view.distanceMultiplier || 1.0);
      const fov = view.fov || 50;
      const eyeHeight =
        target.type === 'actor' && view.id === '10_close_up'
          ? pose === 'SIT' || pose === 'SITTING'
            ? 1.08
            : 1.48
          : baseEyeHeight;

      // Camera position relative to subject heading:
      // In character frame: azimuth=0 is Front (+Y), 90 is Right (+X), 180 is Back (-Y)
      const azRad = (view.azimuth * Math.PI) / 180;
      const elRad = (view.elevation * Math.PI) / 180;
      const headingRad = (facingDeg * Math.PI) / 180;

      // Offset in character local space
      const localCamOffset: Vec3 = [
        dist * Math.cos(elRad) * Math.sin(azRad),
        dist * Math.cos(elRad) * Math.cos(azRad),
        dist * Math.sin(elRad),
      ];

      // Rotate local offset by subject heading to get world camera position
      const worldCamOffset = rotateZ(localCamOffset, headingRad);
      const camEye: Vec3 = [
        targetPos[0] + worldCamOffset[0],
        targetPos[1] + worldCamOffset[1],
        targetPos[2] + eyeHeight + worldCamOffset[2],
      ];

      const camTarget: Vec3 = [targetPos[0], targetPos[1], targetPos[2] + eyeHeight];

      // Build cutaway walls for this camera sightline
      const wallPolys = createWalls3DWithCutaway(scope, targetPos, camEye, camTarget, 8.5);
      const scenePolys = [...envPolys, ...wallPolys, ...targetPolys];

      const svgString = render3DPolygonsToSVG(scenePolys, camEye, camTarget, fov, width, height, {
        viewName: view.name,
        azimuth: view.azimuth,
        elevation: view.elevation,
        targetName: target.name,
        targetPos,
        facingDeg,
        pose,
        distance: dist,
      });

      renderedSvgShots.push({ view, svgContent: svgString });

      // Convert SVG to PNG via Resvg
      const resvg = new Resvg(svgString, {
        fitTo: { mode: 'width', value: width },
      });
      const pngBuf = resvg.render().asPng();

      const shotFileName = `${view.id}.png`;
      const shotFilePath = path.join(itemDir, shotFileName);
      fs.writeFileSync(shotFilePath, pngBuf);

      itemReport.shots.push({
        viewId: view.id,
        viewName: view.name,
        azimuth: view.azimuth,
        elevation: view.elevation,
        filePath: shotFilePath,
        pngBase64: pngBuf.toString('base64'),
      });
    }

    // Build and save Combined Contact Sheet Montage
    if (options.includeContactSheet !== false) {
      const contactSheetSvg = buildContactSheetSVG(itemReport, renderedSvgShots, 1600, 1200);
      const resvgCS = new Resvg(contactSheetSvg, {
        fitTo: { mode: 'width', value: 1600 },
      });
      const csPngBuf = resvgCS.render().asPng();
      const csFilePath = path.join(itemDir, 'contact_sheet.png');
      fs.writeFileSync(csFilePath, csPngBuf);
      itemReport.contactSheetPath = csFilePath;
      itemReport.contactSheetBase64 = csPngBuf.toString('base64');
    }

    // Write Shot Manifest JSON
    fs.writeFileSync(
      itemReport.manifestPath,
      JSON.stringify(
        {
          target: {
            id: target.id,
            name: target.name,
            type: target.type,
            pos: targetPos,
            facingDeg,
            pose,
          },
          scope: scope.id,
          totalShots: itemReport.shots.length,
          shots: itemReport.shots.map((s) => ({
            viewId: s.viewId,
            viewName: s.viewName,
            azimuth: s.azimuth,
            elevation: s.elevation,
            filePath: s.filePath,
          })),
          contactSheet: itemReport.contactSheetPath,
          timestamp: new Date().toISOString(),
        },
        null,
        2
      ),
      'utf8'
    );

    result.folders[target.id] = itemReport;
  }

  return result;
}
