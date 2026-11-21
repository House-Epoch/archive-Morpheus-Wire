import * as THREE from 'three';

/** A person standing in the way of a tag, as an upright capsule from feet to head */
export interface PersonCapsule {
  feet: THREE.Vector3;
  head: THREE.Vector3;
}

export const DOOR_H = 2.1;
export const SILL_H = 0.9;
const PERSON_RADIUS = 0.24;
/** Something this close in front of a point is resting on it, not hiding it */
const NEAR_TOLERANCE = 0.35;
/** Across an item, centre first, so a tag only leaves the middle when the middle is covered */
const SAMPLE_ACROSS = [0.5, 0.2, 0.8, 0.05, 0.95, 0.01, 0.99];
const SAMPLE_UP = [0.5, 0.95, 0.1];

export function personBlocksRay(from: THREE.Vector3, to: THREE.Vector3, person: PersonCapsule): boolean {
  const toTarget = to.clone().sub(from);
  const dist = toTarget.length();
  if (dist <= NEAR_TOLERANCE) return false;
  const ray = new THREE.Ray(from, toTarget.divideScalar(dist));
  const onRay = new THREE.Vector3();
  const gapSq = ray.distanceSqToSegment(person.feet, person.head, onRay);
  return gapSq <= PERSON_RADIUS * PERSON_RADIUS && onRay.distanceTo(from) < dist - NEAR_TOLERANCE;
}

/** Points through an item's box, for finding a part of it the camera can see */
export function sampleBox(box: THREE.Box3): THREE.Vector3[] {
  const size = box.getSize(new THREE.Vector3());
  const points: Array<{ p: THREE.Vector3; rank: number }> = [];
  SAMPLE_ACROSS.forEach((fx, ix) => {
    SAMPLE_ACROSS.forEach((fz, iz) => {
      SAMPLE_UP.forEach((fy, iy) => {
        points.push({
          p: new THREE.Vector3(box.min.x + size.x * fx, box.min.y + size.y * fy, box.min.z + size.z * fz),
          rank: Math.max(ix, iz) * 10 + iy,
        });
      });
    });
  });
  return points.sort((a, b) => a.rank - b.rank).map((s) => s.p);
}

/** The first point that is in frame and not hidden; in-frame is checked first since it costs no raycast */
export function firstClearPoint(
  points: THREE.Vector3[],
  inFrame: (p: THREE.Vector3) => boolean,
  blocked: (p: THREE.Vector3) => boolean,
  maxRaycasts = 40,
): THREE.Vector3 | null {
  let tried = 0;
  for (const p of points) {
    if (!inFrame(p)) continue;
    if (!blocked(p)) return p;
    if (++tried >= maxRaycasts) return null;
  }
  return null;
}

interface PortalShape {
  edge: string;
  offset: number;
  width?: number;
  type: string;
  elevationZ?: number;
  heightZ?: number;
}

/** The opening of a door or window, in its frame's plan coordinates, as a thin box in the wall */
export function portalBox(f: { x: number; y: number; w: number; d: number }, p: PortalShape): THREE.Box3 {
  const half = (p.width || 1) / 2;
  const y0 = p.elevationZ ?? (/WINDOW/.test(p.type) ? SILL_H : 0);
  const y1 = p.heightZ != null ? y0 + p.heightZ : Math.max(DOOR_H, y0 + 1);
  const along = p.edge === 'N' || p.edge === 'S';
  const line = along ? (p.edge === 'N' ? f.y : f.y + f.d) : p.edge === 'W' ? f.x : f.x + f.w;
  const start = (along ? f.x : f.y) + p.offset;
  return along
    ? new THREE.Box3(new THREE.Vector3(start - half, y0, line - 0.04), new THREE.Vector3(start + half, y1, line + 0.04))
    : new THREE.Box3(new THREE.Vector3(line - 0.04, y0, start - half), new THREE.Vector3(line + 0.04, y1, start + half));
}

/** What a door or window's tag says: its label, else its id in words, and what kind of opening it is */
export function portalTagText(p: { id: string; type: string; label?: string; descriptor?: string }): { label: string; desc: string } {
  const words = p.id.replace(/_/g, ' ').trim();
  return {
    label: p.label || words.charAt(0).toUpperCase() + words.slice(1),
    desc: p.descriptor || (/WINDOW/.test(p.type) ? 'window' : 'door'),
  };
}
