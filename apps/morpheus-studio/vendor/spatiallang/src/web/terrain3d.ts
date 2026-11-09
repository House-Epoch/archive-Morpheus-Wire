import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import type { ScopeNode, Zone } from '../core/schema.js';
import {
  biomeAt,
  biomeColor,
  borderPoint,
  brushRegionStyle,
  hash01,
  isWaterBiome,
  routeStyle,
  zoneStyle,
  type ScatterKind,
} from './surfaces.js';

/**
 * The macro layer of a world in 3D: biome terrain (water sinks, highlands rise, built-up ground
 * stays flat), painted areas (including semantic foliage/rock/surface paintbrushes), zones with
 * their scatter, mountain ridges on impassable world edges, and routes coloured by kind.
 */

const WATER = '#6f93ad';
type Rect = { x0: number; y0: number; x1: number; y1: number };

/** How high a biome stands, before smoothing; scaled up a little for very large worlds */
function elevationOf(biome: string, scale: number): number {
  const b = biome.toUpperCase();
  if (/DEEP|OCEAN|SEA/.test(b)) return -2.6 * scale;
  if (isWaterBiome(b)) return -1.6 * scale;
  if (/ALPINE|SNOW|GLACIER|MOUNTAIN|PEAK/.test(b)) return 9 * scale;
  if (/HILL|HIGHLAND|RIDGE/.test(b)) return 3 * scale;
  if (/PINE|FOREST|WOOD|TAIGA/.test(b)) return 1.6 * scale;
  if (/DUNE|DESERT/.test(b)) return 0.8 * scale;
  return 0;
}

export interface Terrain {
  group: THREE.Group;
  heightAt: (x: number, y: number) => number;
}

/** Biome terrain for a world. Ground under built content (`flat`) is kept at 0. */
export function buildTerrain(scope: ScopeNode, flat: Rect[]): Terrain {
  const regions = scope.regions || [];
  const big = Math.max(scope.w, scope.d);
  const scale = Math.min(4, Math.max(1, big / 120));
  const n = Math.round(Math.min(140, Math.max(24, big / (big > 400 ? 10 : 2))));
  const nx = Math.max(2, Math.round((n * scope.w) / big));
  const ny = Math.max(2, Math.round((n * scope.d) / big));
  const dx = scope.w / nx;
  const dy = scope.d / ny;
  const idx = (i: number, j: number) => j * (nx + 1) + i;

  const biomes: string[] = [];
  const H = new Float32Array((nx + 1) * (ny + 1));
  for (let j = 0; j <= ny; j++)
    for (let i = 0; i <= nx; i++) {
      const b = biomeAt(scope, regions, i * dx, j * dy);
      biomes[idx(i, j)] = b;
      H[idx(i, j)] = elevationOf(b, scale);
    }
  const margin = Math.max(4, big / 60);
  const isFlat = (x: number, y: number) =>
    flat.some((r) => x >= r.x0 - margin && x <= r.x1 + margin && y >= r.y0 - margin && y <= r.y1 + margin);
  // Smooth the steps between biomes into slopes, keeping built-up ground level
  for (let pass = 0; pass < 4; pass++) {
    const next = H.slice();
    for (let j = 0; j <= ny; j++)
      for (let i = 0; i <= nx; i++) {
        if (isFlat(i * dx, j * dy)) {
          next[idx(i, j)] = 0;
          continue;
        }
        let sum = 0;
        let cnt = 0;
        for (let v = -1; v <= 1; v++)
          for (let u = -1; u <= 1; u++) {
            const a = i + u;
            const b = j + v;
            if (a < 0 || b < 0 || a > nx || b > ny) continue;
            sum += H[idx(a, b)];
            cnt++;
          }
        next[idx(i, j)] = sum / cnt;
      }
    H.set(next);
  }

  const pos: number[] = [];
  const col: number[] = [];
  const c = new THREE.Color();
  for (let j = 0; j <= ny; j++)
    for (let i = 0; i <= nx; i++) {
      const h = H[idx(i, j)];
      pos.push(i * dx, h, j * dy);
      c.set(h < -0.3 ? '#8a9a8f' : biomeColor(biomes[idx(i, j)]));
      if (h > 4 * scale) c.lerp(new THREE.Color('#e3e5e7'), Math.min(0.7, (h - 4 * scale) / (6 * scale)));
      col.push(c.r, c.g, c.b);
    }
  const index: number[] = [];
  for (let j = 0; j < ny; j++)
    for (let i = 0; i < nx; i++) {
      const a = idx(i, j);
      const b = idx(i + 1, j);
      const cc = idx(i, j + 1);
      const d = idx(i + 1, j + 1);
      index.push(a, cc, b, b, cc, d);
    }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  geo.setIndex(index);
  geo.computeVertexNormals();
  const ground = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1 }));
  ground.receiveShadow = true;

  const group = new THREE.Group();
  group.add(ground);
  // Sea level: a water sheet that shows wherever the ground dips under it
  if (H.some((h) => h < -0.3)) {
    const sea = new THREE.Mesh(
      new THREE.PlaneGeometry(scope.w, scope.d).rotateX(-Math.PI / 2).translate(scope.w / 2, -0.25, scope.d / 2),
      new THREE.MeshStandardMaterial({ color: WATER, roughness: 0.25, metalness: 0.1, transparent: true, opacity: 0.94 }),
    );
    sea.receiveShadow = true;
    group.add(sea);
  }

  const heightAt = (x: number, y: number) => {
    const fx = Math.min(nx, Math.max(0, x / dx));
    const fy = Math.min(ny, Math.max(0, y / dy));
    const i = Math.min(nx - 1, Math.floor(fx));
    const j = Math.min(ny - 1, Math.floor(fy));
    const u = fx - i;
    const v = fy - j;
    return (
      H[idx(i, j)] * (1 - u) * (1 - v) +
      H[idx(i + 1, j)] * u * (1 - v) +
      H[idx(i, j + 1)] * (1 - u) * v +
      H[idx(i + 1, j + 1)] * u * v
    );
  };
  return { group, heightAt };
}

/** Ground rectangles taken by built content, so scatter and terrain leave them alone */
export function builtRects(scope: ScopeNode): Rect[] {
  const rects: Rect[] = (scope.frames || []).map((f) => ({ x0: f.x, y0: f.y, x1: f.x + f.w, y1: f.y + f.d }));
  for (const rt of scope.routes || []) {
    for (let k = 0; k < rt.points.length - 1; k++) {
      const [x1, y1] = rt.points[k];
      const [x2, y2] = rt.points[k + 1];
      const w = (rt.width ?? 3) / 2 + 1;
      rects.push({
        x0: Math.min(x1, x2) - w,
        y0: Math.min(y1, y2) - w,
        x1: Math.max(x1, x2) + w,
        y1: Math.max(y1, y2) + w,
      });
    }
  }
  return rects;
}

const flatShape = (pts: Array<[number, number]>) => new THREE.Shape(pts.map(([x, y]) => new THREE.Vector2(x, y)));
/** Shape in plan (x, y) laid flat on the ground at height y0 (shape y -> three z) */
const layFlat = (shape: THREE.Shape, y0: number) => new THREE.ShapeGeometry(shape).rotateX(Math.PI / 2).translate(0, y0, 0);

export function zoneOutline(z: Zone): Array<[number, number]> {
  if (z.shape === 'polygon' && z.polygon?.length) return z.polygon as Array<[number, number]>;
  if (z.shape === 'circle') {
    const r = z.r ?? 8;
    return Array.from({ length: 32 }, (_, k) => [
      z.x + Math.cos((k / 32) * Math.PI * 2) * r,
      z.y + Math.sin((k / 32) * Math.PI * 2) * r,
    ]);
  }
  const w = z.w ?? 8;
  const d = z.d ?? 6;
  return [
    [z.x, z.y],
    [z.x + w, z.y],
    [z.x + w, z.y + d],
    [z.x, z.y + d],
  ];
}

function inside(pts: Array<[number, number]>, x: number, y: number): boolean {
  let hit = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i];
    const [xj, yj] = pts[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi || 1e-9) + xi) hit = !hit;
  }
  return hit;
}

/** Finalizes an InstancedMesh with accurate bounding sphere so Three.js frustum culling works */
function makeCulledInstancedMesh(
  geo: THREE.BufferGeometry,
  material: THREE.Material,
  matrices: THREE.Matrix4[],
  lodTier: 'macro' | 'medium' | 'fine',
  castShadow = true,
): THREE.InstancedMesh {
  const inst = new THREE.InstancedMesh(geo, material, matrices.length);
  for (let k = 0; k < matrices.length; k++) inst.setMatrixAt(k, matrices[k]);
  inst.instanceMatrix.needsUpdate = true;
  inst.computeBoundingBox();
  inst.computeBoundingSphere();
  inst.frustumCulled = true;
  inst.castShadow = castShadow;
  inst.receiveShadow = true;
  inst.userData.scatterLOD = lodTier;
  return inst;
}

/** Painted areas, zones (tint + scatter), world-edge ridges and routes for one scope */
export function buildMacro(
  scope: ScopeNode,
  heightAt: (x: number, y: number) => number,
  mat: (color: string, rough?: number, metal?: number) => THREE.Material,
): THREE.Group {
  const group = new THREE.Group();
  const big = Math.max(scope.w, scope.d);
  const flat = builtRects(scope);
  const clear = (x: number, y: number) => !flat.some((r) => x >= r.x0 && x <= r.x1 && y >= r.y0 && y <= r.y1);

  const trunks: THREE.Matrix4[] = [];
  const crowns: Array<{ m: THREE.Matrix4; round: boolean }> = [];
  const shrubs: THREE.Matrix4[] = [];
  const rocks: THREE.Matrix4[] = [];
  const grassBlades: THREE.Matrix4[] = [];
  const furrows: THREE.BufferGeometry[] = [];

  const scatterInPolygon = (
    outline: Array<[number, number]>,
    scatter: ScatterKind,
    density: number,
    seedBase: number,
  ) => {
    if (scatter === 'none') return;
    const xs = outline.map((p) => p[0]);
    const ys = outline.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const area = Math.max(1, (x1 - x0) * (y1 - y0));
    const cy = heightAt((x0 + x1) / 2, (y0 + y1) / 2);

    if (scatter === 'trees' || scatter === 'orchard') {
      const spacing = Math.min(14, Math.max(3, Math.sqrt(area / 260)));
      for (let y = y0 + spacing / 2; y < y1; y += spacing)
        for (let x = x0 + spacing / 2; x < x1; x += spacing) {
          const seed = seedBase * 7919 + Math.round(x * 13 + y * 31);
          if (scatter === 'trees' && hash01(seed) > density) continue;
          const jx = scatter === 'trees' ? (hash01(seed + 1) - 0.5) * spacing * 0.8 : 0;
          const jy = scatter === 'trees' ? (hash01(seed + 2) - 0.5) * spacing * 0.8 : 0;
          const px = x + jx;
          const py = y + jy;
          if (!inside(outline, px, py) || !clear(px, py)) continue;
          const h =
            Math.min(12, Math.max(3, spacing * (scatter === 'orchard' ? 0.55 : 0.95))) *
            (0.8 + hash01(seed + 3) * 0.4);
          const base = heightAt(px, py);
          trunks.push(
            new THREE.Matrix4().compose(
              new THREE.Vector3(px, base + h * 0.2, py),
              new THREE.Quaternion(),
              new THREE.Vector3(h * 0.05, h * 0.4, h * 0.05),
            ),
          );
          crowns.push({
            m: new THREE.Matrix4().compose(
              new THREE.Vector3(px, base + h * 0.62, py),
              new THREE.Quaternion(),
              new THREE.Vector3(h * 0.32, h * 0.6, h * 0.32),
            ),
            round: scatter === 'orchard',
          });
          if (trunks.length >= 2500) return;
        }
    } else if (scatter === 'shrubs' || scatter === 'scrub') {
      const spacing = Math.min(5.0, Math.max(1.3, Math.sqrt(area / (scatter === 'shrubs' ? 320 : 180))));
      for (let y = y0 + spacing / 2; y < y1; y += spacing)
        for (let x = x0 + spacing / 2; x < x1; x += spacing) {
          const seed = seedBase * 6151 + Math.round(x * 19 + y * 37);
          if (hash01(seed) > density) continue;
          const px = x + (hash01(seed + 1) - 0.5) * spacing * 0.85;
          const py = y + (hash01(seed + 2) - 0.5) * spacing * 0.85;
          if (!inside(outline, px, py) || !clear(px, py)) continue;
          const r = (scatter === 'shrubs' ? 0.65 : 0.45) * (0.7 + hash01(seed + 3) * 0.65);
          const h = r * (0.75 + hash01(seed + 4) * 0.45);
          const base = heightAt(px, py);
          shrubs.push(
            new THREE.Matrix4().compose(
              new THREE.Vector3(px, base + h * 0.45, py),
              new THREE.Quaternion(),
              new THREE.Vector3(r, h, r),
            ),
          );
          if (shrubs.length >= 2500) return;
        }
    } else if (scatter === 'rocks' || scatter === 'snow') {
      const spacing = Math.min(6.0, Math.max(1.6, Math.sqrt(area / 220)));
      for (let y = y0 + spacing / 2; y < y1; y += spacing)
        for (let x = x0 + spacing / 2; x < x1; x += spacing) {
          const seed = seedBase * 4999 + Math.round(x * 23 + y * 41);
          if (hash01(seed) > density) continue;
          const px = x + (hash01(seed + 1) - 0.5) * spacing * 0.85;
          const py = y + (hash01(seed + 2) - 0.5) * spacing * 0.85;
          if (!inside(outline, px, py) || !clear(px, py)) continue;
          const rx = (0.35 + hash01(seed + 3) * 0.65) * (scatter === 'snow' ? 1.4 : 1.0);
          const ry = (0.25 + hash01(seed + 4) * 0.45) * (scatter === 'snow' ? 0.55 : 0.85);
          const rz = (0.35 + hash01(seed + 5) * 0.65) * (scatter === 'snow' ? 1.4 : 1.0);
          const rot = new THREE.Quaternion().setFromEuler(
            new THREE.Euler(
              (hash01(seed + 6) - 0.5) * 0.4,
              hash01(seed + 7) * Math.PI * 2,
              (hash01(seed + 8) - 0.5) * 0.4,
            ),
          );
          const base = heightAt(px, py);
          rocks.push(new THREE.Matrix4().compose(new THREE.Vector3(px, base + ry * 0.4, py), rot, new THREE.Vector3(rx, ry, rz)));
          if (rocks.length >= 2000) return;
        }
    } else if (scatter === 'grass') {
      const spacing = Math.min(3.2, Math.max(0.95, Math.sqrt(area / 450)));
      for (let y = y0 + spacing / 2; y < y1; y += spacing)
        for (let x = x0 + spacing / 2; x < x1; x += spacing) {
          const seed = seedBase * 3571 + Math.round(x * 29 + y * 43);
          if (hash01(seed) > density) continue;
          const px = x + (hash01(seed + 1) - 0.5) * spacing * 0.85;
          const py = y + (hash01(seed + 2) - 0.5) * spacing * 0.85;
          if (!inside(outline, px, py) || !clear(px, py)) continue;
          const h = 0.35 + hash01(seed + 3) * 0.4;
          const w = 0.22 + hash01(seed + 4) * 0.18;
          const base = heightAt(px, py);
          grassBlades.push(
            new THREE.Matrix4().compose(
              new THREE.Vector3(px, base + h * 0.5, py),
              new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), hash01(seed + 5) * Math.PI),
              new THREE.Vector3(w, h, w),
            ),
          );
          if (grassBlades.length >= 3000) return;
        }
    } else if (scatter === 'crops') {
      const alongX = x1 - x0 >= y1 - y0;
      const span = alongX ? y1 - y0 : x1 - x0;
      const gap = Math.max(1.5, span / Math.min(60, Math.max(8, span / 3)));
      for (let k = gap / 2; k < span; k += gap) {
        const geo = alongX
          ? new THREE.BoxGeometry(x1 - x0 - gap, 0.18, gap * 0.45).translate((x0 + x1) / 2, cy + 0.1, y0 + k)
          : new THREE.BoxGeometry(gap * 0.45, 0.18, y1 - y0 - gap).translate(x0 + k, cy + 0.1, (y0 + y1) / 2);
        furrows.push(geo);
      }
    }
  };

  // Painted brush regions (including semantic paintbrushes)
  const painted = new Map<string, THREE.BufferGeometry[]>();
  (scope.brushRegions || []).forEach((b, bi) => {
    if ((b.polygon?.length ?? 0) < 3) return;
    const style = brushRegionStyle(b);
    const water = /water|ocean|river|sea|lake|pond/i.test(b.brush || b.fill);
    const key = `${style.fill}|${style.roughness}|${style.metalness}`;
    if (!painted.has(key)) painted.set(key, []);
    const outline = b.polygon as Array<[number, number]>;
    painted.get(key)!.push(layFlat(flatShape(outline), water ? 0.02 : b.elevationZ || 0.035));
    if (style.scatter !== 'none') {
      const density = Number(b.density ?? 0.72);
      const seed = Number(b.seed ?? bi + 1);
      scatterInPolygon(outline, style.scatter, density, seed);
    }
  });
  painted.forEach((geos, key) => {
    const [c, r, m] = key.split('|');
    const mesh = new THREE.Mesh(mergeGeometries(geos), mat(c, Number(r), Number(m)));
    mesh.receiveShadow = true;
    group.add(mesh);
  });

  // Zones: a tinted range, plus what grows or stands in it
  (scope.zones || []).forEach((z, zi) => {
    const style = zoneStyle(z);
    const outline = zoneOutline(z);
    const xs = outline.map((p) => p[0]);
    const ys = outline.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const cy = heightAt((x0 + x1) / 2, (y0 + y1) / 2);
    const patch = new THREE.Mesh(
      layFlat(flatShape(outline), cy + 0.03),
      mat(style.fill, style.roughness ?? 1, style.metalness ?? 0),
    );
    patch.receiveShadow = true;
    group.add(patch);
    const density = Number(z.density ?? (z as any).pcg?.density ?? (z as any).pcgDensity ?? 0.65);
    const seed = Number(z.seed ?? zi + 101);
    scatterInPolygon(outline, style.scatter, density, seed);
  });

  if (trunks.length) {
    group.add(makeCulledInstancedMesh(new THREE.CylinderGeometry(1, 1, 1, 5), mat('#6b5a48', 1), trunks, 'macro', true));
    const cones = crowns.filter((c) => !c.round).map((c) => c.m);
    const balls = crowns.filter((c) => c.round).map((c) => c.m);
    if (cones.length) {
      group.add(makeCulledInstancedMesh(new THREE.ConeGeometry(1, 1, 7), mat('#5f7d58', 1), cones, 'macro', true));
    }
    if (balls.length) {
      group.add(makeCulledInstancedMesh(new THREE.IcosahedronGeometry(0.6, 0), mat('#7c955f', 1), balls, 'macro', true));
    }
  }
  if (shrubs.length) {
    group.add(makeCulledInstancedMesh(new THREE.DodecahedronGeometry(0.85, 0), mat('#587650', 0.95), shrubs, 'medium', true));
  }
  if (rocks.length) {
    group.add(makeCulledInstancedMesh(new THREE.DodecahedronGeometry(0.9, 0), mat('#858078', 0.9, 0.05), rocks, 'medium', true));
  }
  if (grassBlades.length) {
    group.add(makeCulledInstancedMesh(new THREE.ConeGeometry(0.6, 1, 4), mat('#7e9660', 0.95), grassBlades, 'fine', false));
  }
  if (furrows.length) {
    const mesh = new THREE.Mesh(mergeGeometries(furrows), mat('#a3a865', 1));
    furrows.forEach((g) => g.dispose());
    mesh.receiveShadow = true;
    group.add(mesh);
  }

  // World edges: impassable borders become ridges (with a pass at a chokepoint), water barriers a channel
  const regions = scope.regions || [];
  const ridge: THREE.BufferGeometry[] = [];
  const channel: THREE.BufferGeometry[] = [];
  for (const e of scope.worldEdges || []) {
    if (e.access !== 'INACCESSIBLE' && e.access !== 'CHOKEPOINT') continue;
    const a = regions.find((r) => r.id === e.from);
    const b = regions.find((r) => r.id === e.to);
    if (!a || !b) continue;
    const [bx, by] = borderPoint(a, b);
    const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
    const [nx, ny] = [-(b.y - a.y) / len, (b.x - a.x) / len];
    const half = Math.min(a.r ?? 15, b.r ?? 15) * 0.85;
    if (/water|river|ocean|sea|lake/i.test(`${e.barrier ?? ''}`)) {
      const w = Math.max(3, (e.width as number | undefined) ?? half * 0.12);
      channel.push(new THREE.BoxGeometry(2 * half, 0.1, w).rotateY(-Math.atan2(ny, nx)).translate(bx, 0.02, by));
      continue;
    }
    const peaks = 11;
    const rad = Math.max(2, (2 * half) / peaks);
    for (let k = 0; k < peaks; k++) {
      const u = -half + (k + 0.5) * ((2 * half) / peaks);
      if (e.access === 'CHOKEPOINT' && Math.abs(u) < half * 0.16) continue;
      const tall = (e.peakZ ?? Math.min(big / 12, rad * 2.2)) * (0.75 + hash01(k * 17 + bx) * 0.5);
      const px = bx + nx * u;
      const py = by + ny * u;
      ridge.push(new THREE.ConeGeometry(rad * 1.3, tall, 6).translate(px, heightAt(px, py) + tall / 2, py));
    }
  }
  if (ridge.length) {
    const mesh = new THREE.Mesh(mergeGeometries(ridge), mat('#8d877e', 1));
    ridge.forEach((g) => g.dispose());
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
  }
  if (channel.length) group.add(new THREE.Mesh(mergeGeometries(channel), mat(WATER, 0.25, 0.1)));

  // Routes by kind, with a kerb or verge under the surface
  const surfaces = new Map<string, THREE.BufferGeometry[]>();
  const put = (key: string, g: THREE.BufferGeometry) => {
    if (!surfaces.has(key)) surfaces.set(key, []);
    surfaces.get(key)!.push(g);
  };
  for (const rt of scope.routes || []) {
    const style = routeStyle(rt.kind, (rt as any).fill);
    for (let i = 0; i < rt.points.length - 1; i++) {
      const [x1, z1] = rt.points[i];
      const [x2, z2] = rt.points[i + 1];
      const len = Math.hypot(x2 - x1, z2 - z1);
      if (len < 0.01) continue;
      const ang = -Math.atan2(z2 - z1, x2 - x1);
      const [mx, mz] = [(x1 + x2) / 2, (z1 + z2) / 2];
      const y = heightAt(mx, mz);
      const w = Math.max(rt.width ?? 3, 0.8);
      put(`${style.edge}|1|0`, new THREE.BoxGeometry(len + w * 0.15, 0.05, w * 1.15).rotateY(ang).translate(mx, y + 0.03, mz));
      put(`${style.color}|0.95|0`, new THREE.BoxGeometry(len, 0.06, w).rotateY(ang).translate(mx, y + 0.045, mz));
    }
  }
  surfaces.forEach((geos, key) => {
    const [c, r, m] = key.split('|');
    const mesh = new THREE.Mesh(mergeGeometries(geos), mat(c, Number(r), Number(m)));
    geos.forEach((g) => g.dispose());
    mesh.receiveShadow = true;
    group.add(mesh);
  });
  return group;
}
