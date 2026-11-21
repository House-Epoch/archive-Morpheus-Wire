/**
 * The Scene model (promoted from EXP-007).
 *
 * Frozen-world contract
 *   - The world (scopes) is a static state with no clock. Nothing in a Scene is ever written into it.
 *   - A Scene is a self-contained recording: where (anchor scope), who (cast), what moves (actions),
 *     what looks different while it plays (overrides), how it is filmed (shots), and how long it lasts.
 *   - Playing a Scene = evaluating `sceneStateAt(baked, t)`, a pure function. Stopping it needs no
 *     revert step because the world never changed; the studio just stops drawing the overlay.
 *
 * Refs (one string form for places, props, portals, pins and actors)
 *   "/world/luxian/pavilion/f3#mei_suite"   absolute scope path + element id
 *   "f3#mei_suite"                            relative to the scene's `at` scope
 *   "#mei_tea_seat1"                          element in the `at` scope itself
 *   "mei" / "visitor"                         a cast member (no '#')
 */
import { z } from 'zod';

export const Vec2 = z.tuple([z.number(), z.number()]);
export const Vec3 = z.tuple([z.number(), z.number(), z.number()]);
/** A place: a ref string, [x, y], or [x, y, z] in the scene's anchor coordinates */
export const PlaceRef = z.union([z.string(), Vec2, Vec3]);

export const CastMemberSchema = z.object({
  id: z.string(),
  name: z.string().optional(),
  type: z.string().default('ACTOR_PERSON'),
  /** Static callout tag override (`A001`..`Z999`) */
  calloutId: z.string().optional(),
  /** Prompt/legend descriptor (e.g. "Marco wearing a blue linen coat") */
  descriptor: z.string().optional(),
  /** A world <Actor> this cast member stands in for (otherwise the actor exists only in the scene) */
  ref: z.string().optional(),
  /** Entry position: a place ref, [x,y], [x,y,z], or "@after" = where this actor ended in the scene's `after` scene */
  at: PlaceRef.optional(),
  /** Entry floor/flight height in anchor coordinates when `at` is [x,y] */
  z: z.number().optional(),
  facing: z.enum(['N', 'S', 'E', 'W']).optional(),
  pose: z.string().default('IDLE_STAND'),
});

/** Scene-local change to how the world looks while the scene plays. Never written to the world. */
export const OverrideSchema = z.object({
  ref: z.string(),
  /** state (portal OPEN/CLOSED/LOCKED), on (light pin), at (prop position), variant, timeOfDay */
  field: z.enum(['state', 'on', 'at', 'variant', 'timeOfDay']),
  value: z.any(),
  /** Seconds; defaults to the whole scene (or from its beat to the end) */
  from: z.number().optional(),
  until: z.number().optional(),
});

export const ActionSchema = z.discriminatedUnion('kind', [
  z.object({
    kind: z.literal('walk'),
    actor: z.string(),
    to: PlaceRef,
    via: z.array(PlaceRef).optional(),
    z: z.number().optional(),
    arc: z.number().optional(),
    bank: z.number().optional(),
    damping: z.number().optional(),
    t: z.number(),
    /** End time; omitted = arrive at walking speed */
    end: z.number().optional(),
    speed: z.number().optional(),
  }),
  z.object({
    kind: z.literal('fly'),
    /** Actor id (`actor`) or vehicle/prop ref (`ref`) that flies from start to end */
    actor: z.string().optional(),
    ref: z.string().optional(),
    from: PlaceRef.optional(),
    to: PlaceRef,
    via: z.array(PlaceRef).optional(),
    z: z.number().optional(),
    /** Parabolic apex lift in metres at midpoint (0 = direct 3D ramp) */
    arc: z.number().optional(),
    /** Maximum roll bank angle in degrees on turns */
    bank: z.number().optional(),
    /** Hover / ease damping factor (0..1) */
    damping: z.number().optional(),
    t: z.number(),
    end: z.number().optional(),
    dur: z.number().optional(),
    speed: z.number().optional(),
  }),
  z.object({
    kind: z.literal('pose'),
    actor: z.string(),
    base: z.string(),
    /** Socket target (sit on a chair, lean on a rail): the actor snaps to it */
    on: z.string().optional(),
    t: z.number(),
    dur: z.number().optional(),
  }),
  z.object({ kind: z.literal('gaze'), actor: z.string(), at: z.string(), t: z.number(), until: z.number().optional() }),
  z.object({
    kind: z.literal('move'),
    /** A prop (sticker) ref; its world copy stays put, the scene draws it moving */
    ref: z.string(),
    to: PlaceRef,
    via: z.array(PlaceRef).optional(),
    z: z.number().optional(),
    arc: z.number().optional(),
    bank: z.number().optional(),
    damping: z.number().optional(),
    t: z.number(),
    dur: z.number().default(1),
  }),
]);

export const ShotSchema = z.object({
  t: z.number(),
  /** Saved camera pin (fixed or follow) */
  camera: z.string().optional(),
  /** Camera rig id (.spatial/cameras.json): look through its keyed tripod, dolly, fly, tracking, follow, or orbital move */
  rig: z.string().optional(),
  /** With rig: what the camera centres on for this cut, "<cast id>:<part>" (face, head, chest, hands...) or "#id" */
  aim: z.string().optional(),
  /**
   * A shot the engine frames for you, no coordinates: ecu | cu | mcu | medium | full | wide | establishing
   * (on = who or what), ots (over = whose shoulder, on = who), profile (on), two (on + with), top (on)
   */
  type: z.enum(['ecu', 'cu', 'mcu', 'medium', 'full', 'wide', 'establishing', 'ots', 'profile', 'two', 'top']).optional(),
  on: z.string().optional(),
  over: z.string().optional(),
  with: z.string().optional(),
  /** Degrees around the subject from its front (+ = toward its right) */
  side: z.number().optional(),
  /** Metres from the subject (overrides the shot size) */
  dist: z.number().optional(),
  /** Camera height above the aimed part, metres */
  height: z.number().optional(),
  /** Lens in mm (35 = natural, 50 = tighter, 24 = wide) */
  lens: z.number().optional(),
  /** Slow move across the cut: push = fraction to dolly in (0.15 = 15 %), orbit = degrees to arc */
  push: z.number().optional(),
  orbit: z.number().optional(),
  /** Rig shot: follow a cast member from one of the nine rig views */
  follow: z.string().optional(),
  view: z.string().optional(),
  distance: z.number().optional(),
  fov: z.number().optional(),
  label: z.string().optional(),
});

export const BeatSchema = z.object({
  t: z.number(),
  label: z.string().optional(),
  /** Times inside a beat are relative to the beat */
  actions: z.array(ActionSchema).default([]),
  shots: z.array(ShotSchema).default([]),
  overrides: z.array(OverrideSchema).default([]),
});

export const SceneSchema = z.object({
  id: z.string(),
  title: z.string().optional(),
  /** Anchor scope: all [x,y] and baked paths are in its coordinates */
  at: z.string(),
  duration: z.number(),
  fps: z.number().default(30),
  /** Story chaining: this scene starts where `after` ended; `next` is what plays when it ends */
  after: z.string().optional(),
  next: z.string().optional(),
  cast: z.array(CastMemberSchema).default([]),
  /** Scene-wide overrides */
  overrides: z.array(OverrideSchema).default([]),
  beats: z.array(BeatSchema).default([]),
});

export type CastMember = z.infer<typeof CastMemberSchema>;
export type Override = z.infer<typeof OverrideSchema>;
export type Action = z.infer<typeof ActionSchema>;
export type SceneShot = z.infer<typeof ShotSchema>;
export type Beat = z.infer<typeof BeatSchema>;
export type Scene = z.infer<typeof SceneSchema>;
export type Place = z.infer<typeof PlaceRef>;

/** Beats flattened to absolute seconds, in time order (stable: authoring order breaks ties) */
export function flattenScene(scene: Scene) {
  const actions: Action[] = [];
  const shots: SceneShot[] = [];
  const overrides: Override[] = [...scene.overrides];
  for (const b of scene.beats) {
    for (const a of b.actions) {
      const abs: any = { ...a, t: a.t + b.t };
      if ((a.kind === 'walk' || a.kind === 'fly') && a.end != null) abs.end = a.end + b.t;
      if (a.kind === 'gaze' && a.until != null) abs.until = a.until + b.t;
      actions.push(abs);
    }
    for (const s of b.shots) shots.push({ ...s, t: s.t + b.t, label: s.label ?? b.label });
    for (const o of b.overrides) overrides.push({ ...o, from: (o.from ?? 0) + b.t, until: o.until != null ? o.until + b.t : undefined });
  }
  const byT = <T extends { t: number }>(xs: T[]) => xs.map((x, i) => ({ x, i })).sort((a, b) => a.x.t - b.x.t || a.i - b.i).map((e) => e.x);
  return { actions: byT(actions), shots: byT(shots), overrides };
}
