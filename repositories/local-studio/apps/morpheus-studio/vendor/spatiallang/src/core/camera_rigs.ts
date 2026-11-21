/**
 * Camera rigs: cameras a director (a person or an agent) places in a scope and keys over scene time.
 *
 *   tripod    one fixed spot; pan, tilt and lens can be keyed over time (moving a tripod moves every key)
 *   dolly     rides a straight track from key to key, easing in and out at each mark like a grip move
 *   fly       a free camera that glides through its keys on a smooth curve (crane, drone, steadicam)
 *   tracking  sits on a fixed tripod spot and continuously pans/tilts to track its `aim` target
 *   follow    rides with its `aim` target at configurable distance, height, side offset, and damping
 *   orbital   orbits smoothly around its `aim` target at configurable radius, angular speed, and elevation
 *
 * A key is a full camera pose at a scene time. Poses are in the rig's scope coordinates:
 * x right, y down the plan (depth), z height above the floor, yaw/pitch in degrees (YXZ: yaw 0
 * looks north / -y, positive yaw turns left; pitch below 0 looks down), fov = vertical degrees.
 *
 * Pure module: no file system, safe for the browser, the CLI and the MCP server.
 */
import { z } from 'zod';

export const RIG_TYPES = ['tripod', 'dolly', 'fly', 'tracking', 'follow', 'orbital'] as const;
export type RigType = (typeof RIG_TYPES)[number];

export const RigKeySchema = z.object({
  t: z.number().min(0),
  x: z.number(),
  y: z.number(),
  z: z.number(),
  yaw: z.number(),
  pitch: z.number().min(-89).max(89),
  fov: z.number().min(8).max(120).default(50),
  /**
   * What this key aims at, overriding yaw/pitch: "<cast id>:<part>" (parts: head, face, chest,
   * hips, hands, lhand, rhand, feet, body), or a placed thing "#id" / "/scope#id". Between two keys
   * with different aims the camera slides from one target to the other.
   */
  aim: z.string().optional(),
});
export type RigKey = z.infer<typeof RigKeySchema>;

export const CameraRigSchema = z.object({
  id: z.string().regex(/^[A-Za-z0-9_-]+$/, 'Rig ids use letters, digits, _ and - only'),
  label: z.string().optional(),
  type: z.enum(RIG_TYPES),
  /** The scope whose coordinates the keys are in */
  scopeId: z.string(),
  /** The scene whose clock drives the keys; omitted = the camera exists in every scene of this scope */
  scene: z.string().optional(),
  keys: z.array(RigKeySchema).min(1),
  /** Default aim for keys without their own (see RigKey.aim) */
  aim: z.string().optional(),
  /** Follow camera parameters (used when type === 'follow') */
  followDistance: z.number().min(0.4).max(80).optional(),
  followHeight: z.number().min(-10).max(40).optional(),
  followSide: z.number().min(-20).max(20).optional(),
  damping: z.number().min(0.01).max(1.0).optional(),
  /** Orbital camera parameters (used when type === 'orbital') */
  orbitRadius: z.number().min(0.5).max(80).optional(),
  orbitSpeed: z.number().min(-180).max(180).optional(),
  orbitElevation: z.number().min(-60).max(85).optional(),
});
export type CameraRig = z.infer<typeof CameraRigSchema>;

export interface ResolvedAimTarget {
  x: number;
  y: number;
  z: number;
  yaw?: number;
}
export type RigTargetPoint = ResolvedAimTarget;

export type AimTargetResolver = (aim: string, t: number) => ResolvedAimTarget | null;

/** The targets a rig aims between at time t, and how far along it is (eased) */
export function aimAt(rig: CameraRig, t: number): { from?: string; to?: string; w: number } {
  const keys = sortedKeys(rig);
  let i = 0;
  while (i + 1 < keys.length && keys[i + 1].t <= t) i++;
  const k0 = keys[i];
  const k1 = keys[i + 1];
  const from = k0.aim ?? rig.aim;
  if (!k1 || t <= k0.t) return { from, to: from, w: 0 };
  const u = Math.min(1, Math.max(0, (t - k0.t) / (k1.t - k0.t)));
  return { from, to: k1.aim ?? rig.aim, w: u * u * (3 - 2 * u) };
}

export const RigFileSchema = z.object({
  version: z.literal(1).default(1),
  rigs: z.array(CameraRigSchema).default([]),
});

/** Full-frame focal lengths a director thinks in, as vertical field of view (36x24 mm gate) */
export const LENSES = [18, 24, 35, 50, 85, 135].map((mm) => ({
  mm,
  fov: round(2 * Math.atan(12 / mm) * (180 / Math.PI), 1),
}));
export const lensFor = (fov: number) => LENSES.reduce((a, b) => (Math.abs(b.fov - fov) < Math.abs(a.fov - fov) ? b : a));

function round(v: number, places = 2) {
  const f = 10 ** places;
  return Math.round(v * f) / f;
}

const lerp = (a: number, b: number, u: number) => a + (b - a) * u;
/** Shortest-arc angle blend in degrees */
const lerpAngle = (a: number, b: number, u: number) => a + ((((b - a) % 360) + 540) % 360 - 180) * u;
const smooth = (u: number) => u * u * (3 - 2 * u);
const catmull = (p0: number, p1: number, p2: number, p3: number, u: number) =>
  0.5 * (2 * p1 + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u * u * u);

export const sortedKeys = (rig: Pick<CameraRig, 'keys'>) => [...rig.keys].sort((a, b) => a.t - b.t);

/** Computes plan yaw/pitch (degrees) from camera `(cx, cy, cz)` looking at `(tx, ty, tz)` */
export function lookAnglesToTarget(
  cx: number,
  cy: number,
  cz: number,
  tx: number,
  ty: number,
  tz: number,
): { yaw: number; pitch: number } {
  const dx = tx - cx;
  const dy = ty - cy;
  const dz = tz - cz;
  const horiz = Math.hypot(dx, dy);
  const yaw = (Math.atan2(-dx, -dy) * 180) / Math.PI;
  const pitch = Math.max(-89, Math.min(89, (Math.atan2(dz, Math.max(1e-4, horiz)) * 180) / Math.PI));
  return { yaw: round(yaw, 2), pitch: round(pitch, 2) };
}

/** Resolves blended target position at time `t` when `targetResolver` is supplied */
function resolveAimPoint(rig: CameraRig, t: number, targetResolver?: AimTargetResolver): ResolvedAimTarget | null {
  if (!targetResolver) return null;
  const { from, to, w } = aimAt(rig, t);
  const a = from ? targetResolver(from, t) : null;
  const b = to && to !== from ? targetResolver(to, t) : a;
  if (a && b) {
    return {
      x: lerp(a.x, b.x, w),
      y: lerp(a.y, b.y, w),
      z: lerp(a.z, b.z, w),
      yaw: a.yaw !== undefined && b.yaw !== undefined ? lerpAngle(a.yaw, b.yaw, w) : a.yaw ?? b.yaw,
    };
  }
  return a ?? b ?? null;
}

/** The camera pose of a rig at scene time t (held at the first/last key outside the keyed range) */
export function evalRig(rig: CameraRig, t: number, targetResolver?: AimTargetResolver): RigKey {
  const keys = sortedKeys(rig);
  const first = keys[0];
  const last = keys[keys.length - 1];
  const isFixedSpot = rig.type === 'tripod' || rig.type === 'tracking';
  const anchor = isFixedSpot ? first : null;
  const pin = (k: RigKey): RigKey => (anchor ? { ...k, x: anchor.x, y: anchor.y, z: anchor.z } : k);

  // Interpolate base keyframe pose first
  let basePose: RigKey;
  if (keys.length === 1 || t <= first.t) {
    basePose = pin({ ...first, t });
  } else if (t >= last.t) {
    basePose = pin({ ...last, t });
  } else {
    let i = 0;
    while (i < keys.length - 2 && t > keys[i + 1].t) i++;
    const a = keys[i];
    const b = keys[i + 1];
    const span = b.t - a.t;
    const u = span > 1e-6 ? (t - a.t) / span : 1;

    if (rig.type === 'fly') {
      const p0 = keys[Math.max(0, i - 1)];
      const p3 = keys[Math.min(keys.length - 1, i + 2)];
      basePose = {
        t,
        x: catmull(p0.x, a.x, b.x, p3.x, u),
        y: catmull(p0.y, a.y, b.y, p3.y, u),
        z: catmull(p0.z, a.z, b.z, p3.z, u),
        yaw: lerpAngle(a.yaw, b.yaw, u),
        pitch: lerp(a.pitch, b.pitch, u),
        fov: lerp(a.fov, b.fov, u),
      };
    } else {
      const e = smooth(u);
      basePose = pin({
        t,
        x: lerp(a.x, b.x, e),
        y: lerp(a.y, b.y, e),
        z: lerp(a.z, b.z, e),
        yaw: lerpAngle(a.yaw, b.yaw, e),
        pitch: lerp(a.pitch, b.pitch, e),
        fov: lerp(a.fov, b.fov, e),
      });
    }
  }

  const target = resolveAimPoint(rig, t, targetResolver);

  if (rig.type === 'orbital') {
    const radius = rig.orbitRadius ?? 4.0;
    const speedDeg = rig.orbitSpeed ?? 25;
    const elevDeg = rig.orbitElevation ?? Math.max(-45, Math.min(75, -first.pitch || 18));
    const elevRad = (elevDeg * Math.PI) / 180;
    const firstYr = (first.yaw * Math.PI) / 180;
    const cx = target ? target.x : first.x - Math.sin(firstYr) * radius * Math.cos(elevRad);
    const cy = target ? target.y : first.y - Math.cos(firstYr) * radius * Math.cos(elevRad);
    const cz = target ? target.z : first.z - radius * Math.sin(elevRad);

    const angleDeg = first.yaw + (t - first.t) * speedDeg;
    const angleRad = (angleDeg * Math.PI) / 180;
    const horizR = radius * Math.cos(elevRad);
    const x = cx + Math.sin(angleRad) * horizR;
    const y = cy + Math.cos(angleRad) * horizR;
    const z = Math.max(0.2, cz + radius * Math.sin(elevRad));
    const angles = lookAnglesToTarget(x, y, z, cx, cy, cz);
    return {
      ...basePose,
      t,
      x: round(x, 3),
      y: round(y, 3),
      z: round(z, 3),
      yaw: angles.yaw,
      pitch: angles.pitch,
    };
  }

  if (rig.type === 'follow' && target) {
    const dist = rig.followDistance ?? 3.5;
    const height = rig.followHeight ?? 1.4;
    const side = rig.followSide ?? 0;
    const refYaw = target.yaw ?? basePose.yaw;
    const yr = (refYaw * Math.PI) / 180;
    const x = target.x + Math.sin(yr) * dist + Math.cos(yr) * side;
    const y = target.y + Math.cos(yr) * dist - Math.sin(yr) * side;
    const z = Math.max(0.2, target.z + height);
    const angles = lookAnglesToTarget(x, y, z, target.x, target.y, target.z);
    return {
      ...basePose,
      t,
      x: round(x, 3),
      y: round(y, 3),
      z: round(z, 3),
      yaw: angles.yaw,
      pitch: angles.pitch,
    };
  }

  if (target) {
    const angles = lookAnglesToTarget(basePose.x, basePose.y, basePose.z, target.x, target.y, target.z);
    return {
      ...basePose,
      yaw: angles.yaw,
      pitch: angles.pitch,
    };
  }

  return basePose;
}

/** Keys closer together than this (seconds) are the same key */
export const KEY_SNAP = 0.05;

/** Add a key, or replace the one at the same time. Keying a tripod/tracking camera somewhere new moves its spot. */
export function setRigKey(rig: CameraRig, key: RigKey): CameraRig {
  const k = RigKeySchema.parse({
    t: round(key.t, 3),
    x: round(key.x),
    y: round(key.y),
    z: round(key.z),
    yaw: round(key.yaw, 1),
    pitch: round(Math.max(-89, Math.min(89, key.pitch)), 1),
    fov: round(key.fov, 1),
    aim: key.aim,
  });
  let keys = rig.keys.filter((o) => Math.abs(o.t - k.t) >= KEY_SNAP);
  keys.push(k);
  if (rig.type === 'tripod' || rig.type === 'tracking') {
    keys = keys.map((o) => ({ ...o, x: k.x, y: k.y, z: k.z }));
  }
  return { ...rig, keys: sortedKeys({ keys }) };
}

/** Remove the key at time t; the last key of a rig is never removed (a camera needs a pose) */
export function removeRigKey(rig: CameraRig, t: number): CameraRig {
  const keys = rig.keys.filter((o) => Math.abs(o.t - t) >= KEY_SNAP);
  return keys.length ? { ...rig, keys } : rig;
}

/** Change how a rig moves; a tripod or tracking rig collapses to the first key's spot */
export function setRigType(rig: CameraRig, type: RigType): CameraRig {
  const next: CameraRig = { ...rig, type };
  if (type === 'follow') {
    next.followDistance = next.followDistance ?? 3.5;
    next.followHeight = next.followHeight ?? 1.4;
    next.followSide = next.followSide ?? 0;
    next.damping = next.damping ?? 0.22;
  } else if (type === 'orbital') {
    next.orbitRadius = next.orbitRadius ?? 4.0;
    next.orbitSpeed = next.orbitSpeed ?? 25;
    next.orbitElevation = next.orbitElevation ?? 18;
  }
  if (type !== 'tripod' && type !== 'tracking') return next;
  const [a] = sortedKeys(rig);
  return { ...next, keys: rig.keys.map((k) => ({ ...k, x: a.x, y: a.y, z: a.z })) };
}

/** A fresh rig id not used by any rig in the list: cam_1, cam_2, ... */
export function nextRigId(rigs: Pick<CameraRig, 'id'>[]): string {
  const used = new Set(rigs.map((r) => r.id));
  let n = rigs.length + 1;
  while (used.has(`cam_${n}`)) n++;
  return `cam_${n}`;
}

export interface MotionSummary {
  duration: number;
  /** Camera travel in scope metres [x, y, z] */
  translation: [number, number, number];
  distance: number;
  /** Camera-relative travel: forward (+ = toward where it looks), right, up */
  local: { forward: number; right: number; up: number };
  yawDelta: number;
  pitchDelta: number;
  fovDelta: number;
  /** Plain camera-operator language for video models: "slow dolly in, pan left 18°" */
  motion: string;
}

/** What the camera does between its first and last key, in words a video model understands */
export function summarizeRig(rig: CameraRig): MotionSummary {
  const keys = sortedKeys(rig);
  const t0 = keys[0].t;
  const t1 = keys.length > 1 ? keys[keys.length - 1].t : t0 + 4;
  const a = evalRig(rig, t0);
  const b = evalRig(rig, t1);
  const duration = round(b.t - a.t);
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const dz = b.z - a.z;
  const yr = (a.yaw * Math.PI) / 180;
  const forward = dx * -Math.sin(yr) + dy * -Math.cos(yr);
  const right = dx * Math.cos(yr) + dy * -Math.sin(yr);
  const yawDelta = round(((((b.yaw - a.yaw) % 360) + 540) % 360) - 180, 1);
  const pitchDelta = round(b.pitch - a.pitch, 1);
  const fovDelta = round(b.fov - a.fov, 1);
  const distance = round(Math.hypot(dx, dy, dz));

  if (rig.type === 'orbital') {
    const dir = (rig.orbitSpeed ?? 25) >= 0 ? 'CCW' : 'CW';
    return {
      duration,
      translation: [round(dx), round(dy), round(dz)],
      distance,
      local: { forward: round(forward), right: round(right), up: round(dz) },
      yawDelta,
      pitchDelta,
      fovDelta,
      motion: `smooth orbital arc (${dir}, r=${rig.orbitRadius ?? 4}m${rig.aim ? ` around ${rig.aim}` : ''})`,
    };
  }
  if (rig.type === 'follow') {
    return {
      duration,
      translation: [round(dx), round(dy), round(dz)],
      distance,
      local: { forward: round(forward), right: round(right), up: round(dz) },
      yawDelta,
      pitchDelta,
      fovDelta,
      motion: `tracking follow shot (${rig.followDistance ?? 3.5}m behind${rig.aim ? ` ${rig.aim}` : ''})`,
    };
  }
  if (rig.type === 'tracking') {
    return {
      duration,
      translation: [0, 0, 0],
      distance: 0,
      local: { forward: 0, right: 0, up: 0 },
      yawDelta,
      pitchDelta,
      fovDelta,
      motion: `locked-base tracking pan${rig.aim ? ` on ${rig.aim}` : ''}`,
    };
  }

  const parts: string[] = [];
  const moveWord = rig.type === 'fly' ? { f: 'fly in', b: 'fly back' } : { f: 'dolly in', b: 'dolly out' };
  if (Math.abs(forward) > 0.15) parts.push(forward > 0 ? moveWord.f : moveWord.b);
  if (Math.abs(right) > 0.15) parts.push(`truck ${right > 0 ? 'right' : 'left'}`);
  if (Math.abs(dz) > 0.15) parts.push(`${rig.type === 'fly' ? 'crane' : 'pedestal'} ${dz > 0 ? 'up' : 'down'}`);
  if (Math.abs(yawDelta) >= 2) parts.push(`pan ${yawDelta > 0 ? 'left' : 'right'} ${Math.abs(Math.round(yawDelta))}°`);
  if (Math.abs(pitchDelta) >= 2) parts.push(`tilt ${pitchDelta > 0 ? 'up' : 'down'} ${Math.abs(Math.round(pitchDelta))}°`);
  if (Math.abs(fovDelta) >= 1) parts.push(fovDelta < 0 ? 'zoom in' : 'zoom out');

  let motion: string;
  if (!parts.length) motion = 'static locked-off shot';
  else {
    const speed = duration > 0 ? distance / duration : 0;
    const pace = distance < 0.15 ? '' : speed < 0.5 ? 'slow ' : speed < 1.5 ? 'steady ' : 'fast ';
    motion = `${pace}${parts.join(', ')}`;
  }
  return {
    duration,
    translation: [round(dx), round(dy), round(dz)],
    distance,
    local: { forward: round(forward), right: round(right), up: round(dz) },
    yawDelta,
    pitchDelta,
    fovDelta,
    motion,
  };
}

/** Per-frame camera poses across the keyed range, for camera-conditioned video models */
export function rigTrajectory(
  rig: CameraRig,
  fps = 24,
  targetResolver?: AimTargetResolver,
): { fps: number; frames: RigKey[]; summary: MotionSummary } {
  const keys = sortedKeys(rig);
  const t0 = keys[0].t;
  const t1 = keys.length > 1 ? keys[keys.length - 1].t : rig.type === 'orbital' || rig.type === 'follow' ? t0 + 4 : t0;
  const count = Math.max(1, Math.round((t1 - t0) * fps) + 1);
  const frames: RigKey[] = [];
  for (let i = 0; i < count; i++) {
    const p = evalRig(rig, count === 1 ? t0 : t0 + ((t1 - t0) * i) / (count - 1), targetResolver);
    frames.push({
      t: round(p.t, 3),
      x: round(p.x, 3),
      y: round(p.y, 3),
      z: round(p.z, 3),
      yaw: round(p.yaw, 2),
      pitch: round(p.pitch, 2),
      fov: round(p.fov, 2),
    });
  }
  return { fps, frames, summary: summarizeRig(rig) };
}

export type RigAction = 'list' | 'add' | 'key' | 'type' | 'rm' | 'rm-key';

export interface RigActionInput {
  action: string;
  id?: string;
  type?: string;
  scope: string;
  scene?: string;
  label?: string;
  /** Rig-wide aim (see CameraRig.aim) */
  aim?: string;
  followDistance?: number;
  followHeight?: number;
  followSide?: number;
  damping?: number;
  orbitRadius?: number;
  orbitSpeed?: number;
  orbitElevation?: number;
  /** A full pose; `add` needs one (its first key), `key` needs one */
  key?: RigKey;
  /** Time of the key to remove (rm-key) */
  at?: number;
}

/** One rig edit shared by the CLI and MCP: returns the new rig list or throws a plain message */
export function applyRigAction(rigs: CameraRig[], o: RigActionInput): CameraRig[] {
  const find = () => {
    const r = rigs.find((x) => x.id === o.id);
    if (!r) throw new Error(`No camera rig "${o.id}". Rigs: ${rigs.map((x) => x.id).join(', ') || 'none'}`);
    return r;
  };
  const type = (t = 'dolly'): RigType => {
    if (!(RIG_TYPES as readonly string[]).includes(t)) throw new Error(`Camera type must be ${RIG_TYPES.join(', ')}`);
    return t as RigType;
  };
  switch (o.action as RigAction) {
    case 'list':
      return rigs;
    case 'add': {
      if (!o.key) throw new Error('add needs a first key pose (t, x, y, z, yaw, pitch, fov)');
      const id = o.id ?? nextRigId(rigs);
      if (rigs.some((r) => r.id === id)) throw new Error(`Camera rig "${id}" already exists`);
      const base = CameraRigSchema.parse({
        id,
        label: o.label,
        type: type(o.type),
        scopeId: o.scope,
        scene: o.scene,
        keys: [o.key],
        aim: o.aim,
        followDistance: o.followDistance,
        followHeight: o.followHeight,
        followSide: o.followSide,
        damping: o.damping,
        orbitRadius: o.orbitRadius,
        orbitSpeed: o.orbitSpeed,
        orbitElevation: o.orbitElevation,
      });
      return [...rigs, setRigKey(base, o.key)];
    }
    case 'key': {
      if (!o.key) throw new Error('key needs a pose (t, x, y, z, yaw, pitch, fov)');
      const r = find();
      return rigs.map((x) => (x === r ? setRigKey(r, o.key!) : x));
    }
    case 'type': {
      const r = find();
      return rigs.map((x) => (x === r ? setRigType(r, type(o.type)) : x));
    }
    case 'rm': {
      find();
      return rigs.filter((x) => x.id !== o.id);
    }
    case 'rm-key': {
      const r = find();
      if (o.at === undefined) throw new Error('rm-key needs the key time (at)');
      return rigs.map((x) => (x === r ? removeRigKey(r, o.at!) : x));
    }
    default:
      throw new Error(`Unknown rig action "${o.action}". Use list, add, key, type, rm or rm-key.`);
  }
}

/** Rigs as readable lines: id, type, place/scene, keys and what the camera does */
export function formatRigs(rigs: CameraRig[]): string {
  if (!rigs.length) return 'No camera rigs yet.';
  return rigs
    .map((r) => {
      const keys = sortedKeys(r)
        .map((k) => `    t=${k.t}s pos=[${k.x}, ${k.y}, ${k.z}] yaw=${k.yaw} pitch=${k.pitch} fov=${k.fov} (${lensFor(k.fov).mm}mm)`)
        .join('\n');
      const motion = r.keys.length > 1 || r.type === 'orbital' || r.type === 'follow' || r.type === 'tracking' ? ` — ${summarizeRig(r).motion}` : '';
      return `• ${r.id}${r.label ? ` "${r.label}"` : ''} [${r.type}] in ${r.scopeId}${r.scene ? ` scene ${r.scene}` : ''}${motion}\n${keys}`;
    })
    .join('\n');
}
