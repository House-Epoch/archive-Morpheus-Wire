import { applyTransform } from '../core/nesting.js';
import type { Sticker } from '../core/schema.js';
import { placeName, type Scopes, type WorldModel } from './world.js';
import type { Shot } from './viewport3d.js';

/**
 * Camera views around a subject: nine presets on a sphere (eight around it, one overhead), each a
 * follow rig that can be pushed in or pulled out, plus the saved camera pins in view.
 */

/** Walls come away for any camera; furniture only for someone flying around the studio, never in a shot */
export function cameraMayHide(occluder: { isWall?: boolean }, camera: { shotKind: string; capturing: boolean }): boolean {
  if (occluder.isWall) return true;
  return !camera.capturing && (camera.shotKind === 'orbit' || camera.shotKind === 'fly');
}

export interface RigView {
  name: string;
  /** Degrees around the subject from its front, clockwise toward its right */
  azimuth: number;
  /** Degrees above the subject's eye line */
  elevation: number;
}

export const RIG_VIEWS: RigView[] = [
  { name: 'Front', azimuth: 0, elevation: 12 },
  { name: 'Front right', azimuth: 45, elevation: 18 },
  { name: 'Right', azimuth: 90, elevation: 12 },
  { name: 'Back right', azimuth: 135, elevation: 18 },
  { name: 'Chase', azimuth: 180, elevation: 15 },
  { name: 'Back left', azimuth: 225, elevation: 18 },
  { name: 'Left', azimuth: 270, elevation: 12 },
  { name: 'Front left', azimuth: 315, elevation: 18 },
  { name: 'Overhead', azimuth: 180, elevation: 78 },
];

export type SubjectKind = 'person' | 'vehicle' | 'animal' | 'plant' | 'object';

/** The opening view: people are followed from behind, things are framed from the front right */
export const defaultView = (kind: SubjectKind) => (kind === 'person' || kind === 'vehicle' || kind === 'animal' ? 4 : 1);

export const defaultDistance = (kind: SubjectKind, size = 1) =>
  kind === 'person' ? 4.2 : kind === 'vehicle' ? Math.max(6, size * 2.4) : Math.max(2.5, size * 2.4);

/** Follow offset [behind, right, above] for a view at a distance; `eye` is the subject's look height */
export function viewOffset(view: RigView, distance: number, eye: number): [number, number, number] {
  const a = (view.azimuth * Math.PI) / 180;
  const e = (view.elevation * Math.PI) / 180;
  const r = (v: number) => Math.round(v * 100) / 100;
  return [r(-distance * Math.cos(e) * Math.cos(a)), r(distance * Math.cos(e) * Math.sin(a)), r(eye + distance * Math.sin(e))];
}

export function stickerKind(s: Pick<Sticker, 'type' | 'label' | 'id'>): SubjectKind {
  const t = `${s.type} ${s.label ?? ''} ${s.id}`.toUpperCase();
  if (/ACTOR_(DOG|CAT)|ANIMAL|HORSE|OX\b|MULE/.test(t)) return 'animal';
  if (/ACTOR|PERSON|GUARD|EXECUTIVE|COURTESAN|MERCHANT\b/.test(t) && !/COUNTER|STALL|SHELF|CHEST/.test(t)) return 'person';
  if (/VEHICLE|SEDAN|CART|WAGON|CARRIAGE|BOAT|SAMPAN|BARGE|SHIP|PALANQUIN|RICKSHAW|CAR\b/.test(t)) return 'vehicle';
  if (/TREE|BUSH|PLANT|PALM|FLOWER|REED|BAMBOO/.test(t)) return 'plant';
  return 'object';
}

export interface Subject {
  key: string;
  name: string;
  kind: SubjectKind;
}

/** People, animals and vehicles placed in this place and inside it (scene cast comes from the scene) */
export function subjectsIn(scopes: Scopes, model: WorldModel): Subject[] {
  const out: Subject[] = [];
  for (const c of [model.composed.find((e) => e.scope.id === model.active.id)!, ...model.descendants]) {
    if (!c?.scope) continue;
    for (const s of c.scope.stickers || []) {
      const kind = stickerKind(s);
      out.push({ key: `${c.scope.id}#${s.id}`, name: s.label || s.id.replace(/_/g, ' '), kind });
    }
    for (const a of c.scope.actors || []) {
      out.push({ key: `${c.scope.id}#${a.id}`, name: a.name || a.id.replace(/_/g, ' '), kind: 'person' });
    }
    for (const f of c.scope.frames || []) {
      out.push({ key: `${c.scope.id}#${f.id}`, name: f.label || f.id.replace(/_/g, ' '), kind: 'object' });
    }
    const scopeSlug = c.scope.id.split('/').filter(Boolean).pop() || 'world';
    out.push({ key: `${c.scope.id}#${scopeSlug}`, name: c.scope.title || scopeSlug.replace(/_/g, ' '), kind: 'object' });
    out.push({ key: `${c.scope.id}#overview`, name: `${c.scope.title || scopeSlug} overview`, kind: 'object' });
  }
  return out;
}

/** Scene cast members are keyed `actor:<cast id>`; placed things are `<scope path>#<sticker id>` */
const castName = (key: string) => {
  const id = key.slice('actor:'.length).replace(/_/g, ' ');
  return id.charAt(0).toUpperCase() + id.slice(1);
};

export function subjectName(scopes: Scopes, key: string): string {
  if (key.startsWith('actor:')) return castName(key);
  const [scopeId, id] = key.split('#');
  const s = scopes[scopeId]?.stickers.find((st) => st.id === id);
  return s?.label || id?.replace(/_/g, ' ') || key;
}

export function subjectKind(scopes: Scopes, key: string): SubjectKind {
  if (key.startsWith('actor:')) return 'person';
  const [scopeId, id] = key.split('#');
  const s = scopes[scopeId]?.stickers.find((st) => st.id === id);
  return s ? stickerKind(s) : 'object';
}

export interface SavedCamera {
  /** Pin id within its scope */
  id: string;
  scopeId: string;
  label: string;
  place: string;
  /** The subject a follow camera rides with */
  follow?: string;
  shot: Shot;
}

/** Saved camera pins in this place and everything inside it, expressed in this place's coordinates */
export function savedCameras(scopes: Scopes, model: WorldModel): SavedCamera[] {
  const out: SavedCamera[] = [];
  const entries = [model.composed.find((c) => c.scope.id === model.active.id)!, ...model.descendants].filter(Boolean);
  for (const { scope, transform: t } of entries) {
    for (const pin of scope.lights || []) {
      if (pin.type !== 'CAMERA_VIEW' && pin.type !== 'CAMERA_PIN') continue;
      const label = pin.label || pin.id.replace(/_/g, ' ');
      const place = placeName(scopes, scope.id);
      if (pin.follow && pin.followOffset) {
        // Older pins name the visitor directly; cast members are keyed actor:<id>
        const follow = pin.follow === 'visitor' ? 'actor:visitor' : pin.follow;
        out.push({ id: pin.id, scopeId: scope.id, label, place, follow, shot: { kind: 'follow', subject: follow, offset: pin.followOffset, fov: pin.fov ?? 60 } });
        continue;
      }
      const [x, y] = applyTransform(t, pin.x, pin.y);
      // Turn the view direction with the place: forward in plan is (-sin yaw, -cos yaw)
      const yawRad = ((pin.yaw ?? 180) * Math.PI) / 180;
      const [fx, fy] = [-Math.sin(yawRad), -Math.cos(yawRad)];
      const yaw = (Math.atan2(-(t.a * fx + t.c * fy), -(t.b * fx + t.d * fy)) * 180) / Math.PI;
      out.push({
        id: pin.id,
        scopeId: scope.id,
        label,
        place,
        shot: { kind: 'fixed', x, y, z: (pin.elevationZ ?? pin.z ?? 1.65) + t.z, yaw, pitch: pin.pitch ?? -10, fov: pin.fov ?? 60 },
      });
    }
  }
  return out;
}

/** The next free pin id like cam_3 in a scope */
export function nextCameraId(scopes: Scopes, scopeId: string): string {
  const used = new Set((scopes[scopeId]?.lights || []).map((l) => l.id));
  let n = 1;
  while (used.has(`cam_${n}`)) n++;
  return `cam_${n}`;
}
