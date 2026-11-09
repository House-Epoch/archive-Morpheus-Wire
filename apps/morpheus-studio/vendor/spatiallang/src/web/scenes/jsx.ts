/**
 * <Scene> JSX parser and printer (round-trips through SceneSchema).
 * Reuses the engine's JSX front end (parseJSXSnippet) read-only.
 */
import { parseJSXSnippet, type ParsedJSXElement } from '../../core/parser.js';
import { SceneSchema, type Action, type Override, type Scene, type SceneShot } from './schema.js';

const OVERRIDE_TAGS: Record<string, Override['field']> = { Door: 'state', Light: 'on', Prop: 'at', Env: 'timeOfDay', Variant: 'variant' };

function toOverride(el: ParsedJSXElement): Override | null {
  const field = OVERRIDE_TAGS[el.tag];
  if (!field) return null;
  const p = el.props;
  const value =
    field === 'state'
      ? String(p.state ?? 'OPEN')
      : field === 'on'
        ? p.on !== false && p.off !== true
        : field === 'at'
          ? p.at
          : field === 'timeOfDay'
            ? Number(p.timeOfDay)
            : String(p.id);
  return { ref: String(p.ref ?? (field === 'timeOfDay' ? '@env' : '')), field, value, from: p.from, until: p.until };
}

function toAction(el: ParsedJSXElement): Action | null {
  const p = el.props;
  const t = Number(p.t ?? 0);
  switch (el.tag) {
    case 'Walk':
      return {
        kind: 'walk',
        actor: String(p.actor),
        to: p.to,
        via: p.via,
        z: p.z !== undefined ? Number(p.z) : undefined,
        arc: p.arc !== undefined ? Number(p.arc) : undefined,
        bank: p.bank !== undefined ? Number(p.bank) : undefined,
        damping: p.damping !== undefined ? Number(p.damping) : undefined,
        t,
        end: p.end,
        speed: p.speed,
      };
    case 'Fly':
      return {
        kind: 'fly',
        actor: p.actor ? String(p.actor) : undefined,
        ref: p.ref || p.of || p.vehicle ? String(p.ref || p.of || p.vehicle) : undefined,
        from: p.from,
        to: p.to,
        via: p.via,
        z: p.z !== undefined ? Number(p.z) : undefined,
        arc: p.arc !== undefined ? Number(p.arc) : undefined,
        bank: p.bank !== undefined ? Number(p.bank) : undefined,
        damping: p.damping !== undefined ? Number(p.damping) : undefined,
        t,
        end: p.end !== undefined ? Number(p.end) : undefined,
        dur: p.dur !== undefined ? Number(p.dur) : undefined,
        speed: p.speed !== undefined ? Number(p.speed) : undefined,
      };
    case 'Pose':
      return { kind: 'pose', actor: String(p.actor), base: String(p.base ?? 'IDLE_STAND'), on: p.on, t, dur: p.dur };
    case 'Gaze':
      return { kind: 'gaze', actor: String(p.actor), at: String(p.at), t, until: p.until };
    case 'Move':
      return {
        kind: 'move',
        ref: String(p.ref || p.of),
        to: p.to,
        via: p.via,
        z: p.z !== undefined ? Number(p.z) : undefined,
        arc: p.arc !== undefined ? Number(p.arc) : undefined,
        bank: p.bank !== undefined ? Number(p.bank) : undefined,
        damping: p.damping !== undefined ? Number(p.damping) : undefined,
        t,
        dur: Number(p.dur ?? 1),
      };
    default:
      return null;
  }
}

function toShot(el: ParsedJSXElement): SceneShot | null {
  if (el.tag !== 'Shot' && el.tag !== 'Cut') return null;
  const p = el.props;
  return {
    t: Number(p.t ?? 0),
    camera: p.camera,
    rig: p.rig,
    aim: p.aim,
    type: p.type,
    on: p.on,
    over: p.over,
    with: p.with,
    side: p.side,
    dist: p.dist,
    height: p.height,
    lens: p.lens,
    push: p.push,
    orbit: p.orbit,
    follow: p.follow,
    view: p.view,
    distance: p.distance,
    fov: p.fov,
    label: p.label,
  };
}

/** Parse one or more <Scene> elements */
export function parseSceneJSX(src: string): Scene[] {
  const out: Scene[] = [];
  for (const el of parseJSXSnippet(src)) {
    if (el.tag !== 'Scene') continue;
    const p = el.props;
    const raw: any = {
      id: p.id,
      title: p.title,
      at: p.at,
      duration: Number(p.duration),
      fps: p.fps,
      after: p.after,
      next: p.next,
      cast: [],
      overrides: [],
      beats: [],
    };
    for (const ch of el.children) {
      if (ch.tag === 'Cast') {
        for (const a of ch.children.filter((c) => c.tag === 'Actor')) {
          const q = a.props;
          raw.cast.push({
            id: q.id,
            name: q.name,
            type: q.type,
            calloutId: q.calloutId,
            descriptor: q.descriptor || q.prompt,
            ref: q.ref,
            at: q.at,
            z: q.z,
            facing: q.facing,
            pose: q.pose,
          });
        }
      } else if (ch.tag === 'Set') {
        for (const o of ch.children) {
          const ov = toOverride(o);
          if (ov) raw.overrides.push(ov);
        }
      } else if (ch.tag === 'Beat') {
        const beat: any = { t: Number(ch.props.t ?? 0), label: ch.props.label, actions: [], shots: [], overrides: [] };
        for (const c of ch.children) {
          const a = toAction(c);
          if (a) beat.actions.push(a);
          const s = toShot(c);
          if (s) beat.shots.push(s);
          const o = toOverride(c);
          if (o) beat.overrides.push(o);
        }
        raw.beats.push(beat);
      }
    }
    out.push(SceneSchema.parse(strip(raw)));
  }
  return out;
}

/** Drop undefined keys so the printer and deep-equal see one canonical shape */
export function strip<T>(v: T): T {
  if (Array.isArray(v)) return v.map(strip) as any;
  if (v && typeof v === 'object') {
    const o: any = {};
    for (const [k, x] of Object.entries(v)) if (x !== undefined) o[k] = strip(x);
    return o;
  }
  return v;
}

const val = (v: unknown) => (typeof v === 'string' ? JSON.stringify(v) : `{${JSON.stringify(v)}}`);
function attrs(pairs: Array<[string, unknown, unknown?]>): string {
  return pairs
    .filter(([, v, def]) => v !== undefined && v !== def)
    .map(([k, v]) => (v === true && k !== 'on' ? ` ${k}` : ` ${k}=${val(v)}`))
    .join('');
}

function printOverride(o: Override): string {
  const tag = Object.entries(OVERRIDE_TAGS).find(([, f]) => f === o.field)![0];
  const valueAttr: Array<[string, unknown]> =
    o.field === 'state'
      ? [['state', o.value]]
      : o.field === 'on'
        ? [['on', o.value]]
        : o.field === 'at'
          ? [['at', o.value]]
          : o.field === 'timeOfDay'
            ? [['timeOfDay', o.value]]
            : [['id', o.value]];
  return `<${tag}${attrs([['ref', o.ref === '@env' ? undefined : o.ref], ...valueAttr, ['from', o.from], ['until', o.until]])} />`;
}

function printAction(a: Action): string {
  switch (a.kind) {
    case 'walk':
      return `<Walk${attrs([['actor', a.actor], ['to', a.to], ['via', a.via], ['z', a.z], ['arc', a.arc], ['bank', a.bank], ['damping', a.damping], ['t', a.t, 0], ['end', a.end], ['speed', a.speed]])} />`;
    case 'fly':
      return `<Fly${attrs([['actor', a.actor], ['ref', a.ref], ['from', a.from], ['to', a.to], ['via', a.via], ['z', a.z], ['arc', a.arc], ['bank', a.bank], ['damping', a.damping], ['t', a.t, 0], ['end', a.end], ['dur', a.dur], ['speed', a.speed]])} />`;
    case 'pose':
      return `<Pose${attrs([['actor', a.actor], ['base', a.base], ['on', a.on], ['t', a.t, 0], ['dur', a.dur]])} />`;
    case 'gaze':
      return `<Gaze${attrs([['actor', a.actor], ['at', a.at], ['t', a.t, 0], ['until', a.until]])} />`;
    case 'move':
      return `<Move${attrs([['ref', a.ref], ['to', a.to], ['via', a.via], ['z', a.z], ['arc', a.arc], ['bank', a.bank], ['damping', a.damping], ['t', a.t, 0], ['dur', a.dur, 1]])} />`;
  }
}

export function printSceneJSX(scene: Scene): string {
  const L: string[] = [];
  L.push(
    `<Scene${attrs([['id', scene.id], ['title', scene.title], ['at', scene.at], ['duration', scene.duration], ['fps', scene.fps, 30], ['after', scene.after], ['next', scene.next]])}>`,
  );
  if (scene.cast.length) {
    L.push('  <Cast>');
    for (const c of scene.cast)
      L.push(
        `    <Actor${attrs([['id', c.id], ['name', c.name], ['type', c.type, 'ACTOR_PERSON'], ['calloutId', c.calloutId], ['descriptor', c.descriptor], ['ref', c.ref], ['at', c.at], ['z', c.z], ['facing', c.facing], ['pose', c.pose, 'IDLE_STAND']])} />`,
      );
    L.push('  </Cast>');
  }
  if (scene.overrides.length) {
    L.push('  <Set>');
    for (const o of scene.overrides) L.push(`    ${printOverride(o)}`);
    L.push('  </Set>');
  }
  for (const b of scene.beats) {
    L.push(`  <Beat${attrs([['t', b.t], ['label', b.label]])}>`);
    for (const s of b.shots)
      L.push(
        `    <Shot${attrs([['camera', s.camera], ['rig', s.rig], ['aim', s.aim], ['type', s.type], ['on', s.on], ['over', s.over], ['with', s.with], ['side', s.side], ['dist', s.dist], ['height', s.height], ['lens', s.lens], ['push', s.push], ['orbit', s.orbit], ['follow', s.follow], ['view', s.view], ['distance', s.distance], ['fov', s.fov], ['t', s.t, 0], ['label', s.label]])} />`,
      );
    for (const a of b.actions) L.push(`    ${printAction(a)}`);
    for (const o of b.overrides) L.push(`    ${printOverride(o)}`);
    L.push('  </Beat>');
  }
  L.push('</Scene>');
  return L.join('\n');
}

/**
 * Two-way sync helper: updates an existing `<Shot>` cut at time `t` (or targeting `rigId`)
 * or inserts a new `<Shot rig={rigId} aim={aim} />` into the matching `<Beat>` of a Scene JSX string.
 */
export function upsertSceneRigShot(
  sceneJsx: string,
  patch: { t?: number; at?: number; rigId?: string; rig?: string; aim?: string; label?: string },
): string {
  const scenes = parseSceneJSX(sceneJsx);
  if (!scenes.length) return sceneJsx;
  const scene = scenes[0];
  const rawT = patch.t ?? patch.at ?? 0;
  const rigId = patch.rigId ?? patch.rig ?? 'cam';
  const targetT = Math.max(0, Math.min(scene.duration, Math.round(rawT * 100) / 100));

  // First check if a shot already references this rigId or sits within 0.25s of targetT
  for (const b of scene.beats) {
    for (const s of b.shots) {
      const absT = b.t + s.t;
      if (s.rig === rigId || Math.abs(absT - targetT) <= 0.25) {
        s.rig = rigId;
        s.aim = patch.aim;
        if (patch.label) s.label = patch.label;
        delete s.camera;
        delete s.type;
        delete s.follow;
        return printSceneJSX(scene);
      }
    }
  }

  // Otherwise attach to the closest beat at or before targetT, or create a new beat
  let beat = [...scene.beats].reverse().find((b) => Math.abs(b.t - targetT) <= 0.25);
  if (beat) {
    beat.shots.push({
      t: 0,
      rig: rigId,
      aim: patch.aim,
      label: patch.label,
    });
  } else {
    scene.beats.push({
      t: targetT,
      label: patch.label || rigId,
      actions: [],
      shots: [{ t: 0, rig: rigId, aim: patch.aim, label: patch.label }],
      overrides: [],
    });
    scene.beats.sort((a, b) => a.t - b.t);
  }
  return printSceneJSX(scene);
}
