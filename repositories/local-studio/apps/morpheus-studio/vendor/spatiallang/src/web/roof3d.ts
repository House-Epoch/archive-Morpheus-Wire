import * as THREE from 'three';
import type { Roof } from '../core/schema.js';

interface Rect {
  x: number;
  y: number;
  w: number;
  d: number;
}

/**
 * Roof surfaces over a plan rectangle, with eaves at `eaveZ` (three.js y). The ridge runs along
 * the longer side unless the roof sets it. Built as plain triangles; use a double-sided material.
 */
export function roofGeometry(rect: Rect, roof: Roof, eaveZ: number): THREE.BufferGeometry {
  const o = roof.overhang ?? 0.5;
  const x0 = rect.x - o;
  const y0 = rect.y - o;
  const W = rect.w + 2 * o;
  const D = rect.d + 2 * o;
  const alongX = roof.ridge === 'x' || (roof.ridge !== 'y' && W >= D);

  // Work in (u along the ridge, v across it), then map back to plan x/y
  const L = alongX ? W : D;
  const S = alongX ? D : W;
  const P = (u: number, v: number, h: number): [number, number, number] =>
    alongX ? [x0 + u, h, y0 + v] : [x0 + v, h, y0 + u];

  const tris: number[] = [];
  const tri = (...pts: Array<[number, number, number]>) => pts.forEach((p) => tris.push(...p));
  const quad = (a: [number, number, number], b: [number, number, number], c: [number, number, number], d: [number, number, number]) => {
    tri(a, b, c);
    tri(a, c, d);
  };

  if (roof.type === 'flat') {
    const top = eaveZ + 0.25;
    quad(P(0, 0, top), P(L, 0, top), P(L, S, top), P(0, S, top));
    // Low parapet so a flat roof still reads as a roof
    const lip = top + 0.45;
    quad(P(0, 0, top), P(L, 0, top), P(L, 0, lip), P(0, 0, lip));
    quad(P(0, S, top), P(L, S, top), P(L, S, lip), P(0, S, lip));
    quad(P(0, 0, top), P(0, S, top), P(0, S, lip), P(0, 0, lip));
    quad(P(L, 0, top), P(L, S, top), P(L, S, lip), P(L, 0, lip));
  } else {
    const rise = (S / 2) * Math.tan(THREE.MathUtils.degToRad(Math.min(60, Math.max(5, roof.pitch ?? 30))));
    const top = eaveZ + rise;
    const mid = S / 2;
    // How far the ridge stops short of each end: none for a gable, half the span for a hip
    const inset = roof.type === 'gable' ? 0 : roof.type === 'hip' ? Math.min(mid, L / 2) : Math.min(mid, L / 2) * 0.5;
    const r0 = inset;
    const r1 = L - inset;
    quad(P(0, 0, eaveZ), P(L, 0, eaveZ), P(r1, mid, top), P(r0, mid, top));
    quad(P(0, S, eaveZ), P(L, S, eaveZ), P(r1, mid, top), P(r0, mid, top));
    if (inset > 0) {
      tri(P(0, 0, eaveZ), P(r0, mid, top), P(0, S, eaveZ));
      tri(P(L, 0, eaveZ), P(r1, mid, top), P(L, S, eaveZ));
    }
    if (roof.type !== 'hip') {
      // Gable ends: the full end wall for a gable, the small upper gable of a hip-and-gable
      const g = roof.type === 'gable' ? 0 : inset;
      const gz = roof.type === 'gable' ? eaveZ : eaveZ + rise * 0.5;
      const half = roof.type === 'gable' ? mid : mid * 0.5;
      tri(P(g, mid - half, gz), P(g, mid + half, gz), P(r0, mid, top));
      tri(P(L - g, mid - half, gz), P(L - g, mid + half, gz), P(r1, mid, top));
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(tris, 3));
  geo.computeVertexNormals();
  return geo;
}
