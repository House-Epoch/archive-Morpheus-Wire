// A location's world: Luna writes it in SpatialLang, sees pictures of its own work, and revises until it says
// it is finished. Code only moves things between Luna and the service; whether the world is right is Luna's call.
// One world per place, stored by us and reused by every board there. Blind: all story content comes from the graph.

import { gunzipSync, gzipSync } from 'node:zlib';
import { createHash } from 'node:crypto';
import sharp from 'sharp';
import { storeDerived, bytesOf } from '../compose/service.js';
import { linkMedia } from './links.js';
import { EXPLORATION_SLOT } from './exploration-import.js';
import { touchWavePreparation } from './wave-preparation-status.js';

// 1K: about a storyboard cell. Pictures carry number labels only; the legend goes into prompts as text.
const SIZE = { width: 1024, height: 576 };
const TOP_RIG = 'top_view';
const TOP_FOV = 40;
const EYE_HEIGHT = 1.6;
const LOOK_HEIGHT = 1;
const FROM_CORNER = 0.08;
const FROM_END = 0.07;
export const WORLD_ROUNDS = 14;
const RIG = 'room_view';
const GUIDES = ['worlds', 'jsx', 'stickers', 'materials'];

const coded = (code, message, details) => Object.assign(new Error(message), { code, ...(details ? { details } : {}) });
const MAX_LINT_DIAGNOSTIC = 1200;
const stableJson = (value, seen = new Set()) => {
  if (value === null) return 'null';
  if (typeof value === 'string' || typeof value === 'boolean') return JSON.stringify(value);
  if (typeof value === 'number' && Number.isFinite(value)) return JSON.stringify(value);
  if (typeof value !== 'object' || seen.has(value)) return null;
  if (Array.isArray(value)) {
    seen.add(value);
    const parts = value.map(item => stableJson(item, seen));
    seen.delete(value);
    return parts.some(part => part === null) ? null : '[' + parts.join(',') + ']';
  }
  const proto = Object.getPrototypeOf(value);
  if (proto !== Object.prototype && proto !== null) return null;
  seen.add(value);
  const parts = [];
  for (const key of Object.keys(value).sort()) {
    const part = stableJson(value[key], seen);
    if (part === null) { seen.delete(value); return null; }
    parts.push(JSON.stringify(key) + ':' + part);
  }
  seen.delete(value);
  return '{' + parts.join(',') + '}';
};
const sha256 = value => createHash('sha256').update(value).digest('hex');
const lintDiagnosticOf = text => {
  const source = String(text ?? '');
  const errors = lintErrors(source);
  const codes = [...new Set([...source.matchAll(/\[ERROR:([A-Z][A-Z0-9_]{0,63})\]/g)].map(match => match[1]))];
  if (errors < 1 || !codes.length) return null;
  return { count: errors, diagnostic: `Lint Status: ${errors} Errors; codes: ${codes.join(', ')}` };
};
const lintFailureOf = (jsx, lint, round) => ({
  phase: 'world_apply',
  round,
  candidate_sha256: sha256(jsx),
  diagnostic: lint.diagnostic.slice(0, MAX_LINT_DIAGNOSTIC),
  diagnostic_truncated: lint.diagnostic.length > MAX_LINT_DIAGNOSTIC,
});
const terminalLintFailure = Symbol('terminal_lint_failure');
const terminalWorldFailure = error => error?.[terminalLintFailure] === true;
const textPart = (text) => ({ type: 'input_text', text });
const imagePart = (bytes, mimeType = 'image/png') => ({ type: 'input_image', detail: 'high', image_url: `data:${mimeType};base64,${bytes.toString('base64')}` });
const lastJsx = (text) => [...text.matchAll(/```(?:jsx)?\s*\n([\s\S]*?)```/g)].at(-1)?.[1]?.trim() ?? null;
const saysDone = (text) => /^\s*DONE\s*$/m.test(text);
const cameraIn = (text) => {
  const m = text.match(/^\s*CAMERA\s+(-?[\d.]+)\s+(-?[\d.]+)\s*$/m);
  return m ? { x: Number(m[1]), y: Number(m[2]) } : null;
};
const lintErrors = (text) => Number(text.match(/Lint Status:\s*(\d+) Errors/)?.[1] ?? 0);
const lintLines = (text) => text.split('\n').filter((l) => /Lint Status|\[ERROR|\[WARN/.test(l)).join('\n');

// A camera at eye height inside the room, looking at its middle. Yaw 0 looks north and positive turns left.
// The room a place is seen from: the largest inner frame holding objects, or the place itself. Geometry only, never what the room means.
function roomOf({ frames = [], stickers = [] }) {
  const things = stickers.filter((s) => !s.stackedOn);
  const holds = (f, t) => t.x >= f.x && t.x <= f.x + f.w && t.y >= f.y && t.y <= f.y + f.d;
  const within = (f) => frames.filter((o) => o !== f && o.x >= f.x && o.y >= f.y && o.x + o.w <= f.x + f.w && o.y + o.d <= f.y + f.d);
  // Nobody stands on water. Ground with no walls can have buildings on it and still be where people are; a walled shell cannot.
  const standable = frames.filter((f) => !String(f.fill).includes('water'));
  const open = (f) => !within(f).length || f.stroke === 'none';
  const loose = (f) => things.filter((t) => holds(f, t) && !within(f).some((o) => holds(o, t)));
  const rooms = standable.filter((f) => open(f) && loose(f).length).sort((a, b) => b.w * b.d - a.w * a.d);
  const room = rooms[0] ?? standable.find((f) => loose(f).length) ?? frames.find((f) => things.some((t) => holds(f, t)));
  return room ? { room, inside: loose(room).length ? loose(room) : things.filter((t) => holds(room, t)) } : null;
}

// At the end of the room's length away from its objects, so they are in view, looking along the length.
function roomEnd({ room, inside }) {
  const middle = { x: room.x + room.w / 2, y: room.y + room.d / 2 };
  const alongX = room.w > room.d;
  const axis = alongX ? 'x' : 'y', start = room[axis], length = alongX ? room.w : room.d;
  const mean = inside.reduce((sum, t) => sum + t[axis], 0) / inside.length;
  const margin = Math.max(0.6, length * FROM_END);
  const at = mean > middle[axis] ? start + margin : start + length - margin;
  return { from: { ...middle, [axis]: at }, middle };
}

export function insideView(place, at) {
  const { w, d } = place;
  const found = roomOf(place);
  const end = found ? roomEnd(found) : null;
  const x = at?.x ?? end?.from.x ?? w * FROM_CORNER;
  const y = at?.y ?? end?.from.y ?? d * FROM_CORNER;
  const middle = end?.middle ?? { x: w / 2, y: d / 2 };
  const dx = middle.x - x, dy = middle.y - y;
  return {
    t: 0, x, y, z: EYE_HEIGHT,
    yaw: Math.atan2(-dx, -dy) * 180 / Math.PI,
    pitch: Math.atan2(LOOK_HEIGHT - EYE_HEIGHT, Math.hypot(dx, dy)) * 180 / Math.PI,
    fov: 62,
  };
}

// Objects with nothing for the image model to read: no form and no round shape of their own.
const ROUND = ['cylinder', 'cone', 'sphere'];
export const plainObjects = (room) => (room?.stickers ?? []).filter((s) => s.type === 'CUSTOM' && !s.meta?.form && !ROUND.includes(s.meta?.shape3d)).map((s) => s.id);

const instructionsFor = (scope, guides) => `You build one location as a small 3D world for film pre-visualisation, in SpatialLang JSX.
Build the place as a complete, rational, working architectural space: include everything the story names at real sizes along with the functional rooms, doors and storage fixtures that make the building make sense in real life. Think for yourself as an architect and production designer: ask where each room sits in the floorplan, what adjoining rooms or service areas a place like this requires, and where items that are out in a scene live or get put away when not in use (closets, cabinets, shelves, racks, back rooms). Use only the materials and sticker types in the guides. The image model paints from these shapes, so every object should look like what it is. Use a built-in type whenever one is close, sized to fit, with your own label: any table is a table type. When none is close use CUSTOM with a form and material from the guide, meta={{ form: "counter", material: "dark_wood" }}: an object with no form draws as a plain block. Every object names its material. Anything that hangs or is mounted takes z, its height in metres above the floor. Build it as a real, working place that people use every day: every thing stands, rests or hangs where it would be in a place like this, on what would hold it and at the height it would be, so the place works the way people use it. A place can hold rooms of its own: its sub_locations, each with the scene looks of what happens there, plus any implied functional or service rooms the building needs so appliances, storage and back-of-house work live where they belong. Build each as its own room with its own job, set apart where a real one would be and joined the way the story moves between them, so every room works as that room and nothing that does one room's work stands in another. An open-air place has no room to lean on: build its ground, its edges and barriers, the fronts along it, what lies beyond it and what stands in the open, across the whole place.
Every prop, door and window gets a short stable id. Every prop gets a label and a descriptor saying what it really is, because those words are what the image model will read. A door or window takes label and descriptor too.
Write to the scope ${scope}. Do not build people into the place.
Answer with one \`\`\`jsx block holding the whole place as a <Scope>. After each write you get the linter's report. Fix every error. A NEST_UNBOUND warning is expected here.
Once it lints clean you get two pictures of your work: from above, and from a person's eye height inside the room. Each item carries a tag, and you get a list of what each tag is. Compare them with the location. Is anything missing, in the wrong place, or blocking the action? Then look at it as a production designer would: is there anything here a person would never see in a real place like this? Does every room do its own job, and only its own? Fix it. Check every size against real life, in metres: a hand-held thing is about 0.2 m across, not 1 m. If the story says a wall is glass or stone, use the nearest material. These are plain stand-in shapes, so do not chase surface detail. Most places need one or two looks.
If something is wrong, answer with a new \`\`\`jsx block. If only the inside view is blocked, answer with a line CAMERA x y, in the room's metres, to stand somewhere better. When you are satisfied, answer with the single word DONE on its own line.

GUIDES
${guides}`;

// Straight down over the room's middle, far enough to fit it in a 16:9 frame with a margin. Pitch stops at 89 in SpatialLang.
export function straightDownView({ w, d }) {
  const fit = Math.max(d, (w * SIZE.height) / SIZE.width);
  return { t: 0, x: w / 2, y: d / 2, z: (fit / 2 / Math.tan((TOP_FOV / 2) * Math.PI / 180)) * 1.08, yaw: 0, pitch: -89, fov: TOP_FOV };
}

// The two pictures of a place as it stands in the job, with what the writer needs to read them.
export async function worldShots(client, jobId, scope, camera) {
  const room = (await client.bundle(jobId)).scopes[scope];
  const shoot = async (id, key, size) => {
    await client.tool(jobId, 'spatial_camera_rig', { action: 'rm', id });
    await client.tool(jobId, 'spatial_camera_rig', { action: 'add', id, type: 'tripod', scope, key });
    await client.tool(jobId, 'spatial_render', { target: `rig:${id}`, scope, ...size, between: 0 });
    const files = await client.files(jobId, `rig_${id}/`);
    const of = (test) => files.find((f) => test(f.path))?.path;
    const read = async (name) => (name ? (await client.file(jobId, name)).bytes : null);
    const legend = await read(of((n) => n.endsWith('legend.txt')));
    const clean = await read(of((n) => /_clean\.png$/.test(n)));
    return { tagged: await read(of((n) => /\.png$/.test(n) && !/_clean|contact/.test(n))), clean, legend: legend ? legend.toString() : '' };
  };
  const top = await shoot(TOP_RIG, straightDownView(room), SIZE);
  const view = await shoot(RIG, insideView(room, camera), SIZE);
  return { look: { top: top.tagged, view: view.tagged }, top: top.clean ?? top.tagged, view: view.clean ?? view.tagged, legend: top.legend || view.legend, legends: { top: top.legend, view: view.legend }, plain: plainObjects(room), extent: `The place is ${room.w} by ${room.d} metres and holds ${room.stickers?.length ?? 0} objects.` };
}

// What the writer starts from, whoever the writer is: Luna here, or an outside agent (tools/custom-spatial.js).
export async function openWorld(client, jobId, { location, scope, reference }) {
  const guides = (await Promise.all(GUIDES.map((topic) => client.tool(jobId, 'spatial_guide', { topic })))).map((g) => g.text).join('\n\n');
  const content = [textPart(`THE LOCATION\n${JSON.stringify(location, null, 1)}`)];
  if (reference) content.push(textPart('A reference picture of this location. Let it inform the layout.'), imagePart(reference.bytes, reference.mimeType));
  return { instructions: instructionsFor(scope, guides), content };
}

export const newWorldState = () => ({ camera: null, lintRounds: 0, lookRounds: 0, looked: false, lastLintFailure: null });

// One turn: the writer's answer goes in, and what it is told next comes out, with the pictures when it got a look. { finished: true } when it says DONE.
export async function worldTurn({ client, jobId, scope, state, text, round = null }) {
  const jsx = lastJsx(text);
  if (!jsx && saysDone(text) && state.looked) return { finished: true };
  const moved = !jsx && state.looked ? cameraIn(text) : null;
  if (!jsx && !moved) return { content: [textPart('Answer with a ```jsx block, or DONE on its own line once you have seen the pictures and are satisfied.')] };
  if (jsx) {
    const applied = await client.tool(jobId, 'spatial_apply', { scope, jsx, mode: 'replace' });
    const lint = lintDiagnosticOf(applied.text);
    if (applied.error || lintErrors(applied.text) > 0) {
      if (!applied.error && lint) {
        state.lintRounds++;
        state.lastLintFailure = lintFailureOf(jsx, lint, round ?? state.lintRounds);
      } else {
        state.applyFailures = (state.applyFailures ?? 0) + 1;
      }
      return { content: [textPart(`The write has problems. Fix them and send the whole place again.\n${applied.error ?? lintLines(applied.text)}`)] };
    }
  }
  if (moved) state.camera = moved;
  state.lookRounds++;
  const shots = await worldShots(client, jobId, scope, state.camera);
  state.looked = true;
  return { shots, content: worldLook(shots) };
}

// What the writer is told with a look at the place.
export function worldLook(shots) {
  const plain = shots.plain.length ? `\nThese objects still draw as plain blocks, so give each a form: ${shots.plain.join(', ')}` : '';
  return [textPart(`From above, then from inside the room. What each tag is:\n${shots.legend}\n${shots.extent}${plain}`), imagePart(shots.look.top), imagePart(shots.look.view)];
}

export async function runWorldLoop({ client, luna, location, scope, reference, stopAfterRounds = WORLD_ROUNDS, log = () => {} }) {
  const jobId = await client.create();
  try {
    const opened = await openWorld(client, jobId, { location, scope, reference });
    const state = newWorldState();
    let previous, shots = null, rounds = 0, finished = false, content = opened.content;
    while (rounds < stopAfterRounds) {
      rounds++;
      const reply = await luna.write({ instructions: opened.instructions, content, previous });
      previous = reply.id;
      const turn = await worldTurn({ client, jobId, scope, state, text: reply.text, round: rounds });
      if (state.lastLintFailure?.round === rounds) {
        log({ event: 'spatial_world_lint_rejected', scope, ...state.lastLintFailure });
      }
      if (turn.finished) { finished = true; break; }
      if (turn.shots) shots = turn.shots;
      content = turn.content;
    }
    log({ event: 'spatial_world_loop', scope, rounds, lintRounds: state.lintRounds, lookRounds: state.lookRounds, finished,
      ...(state.lastLintFailure ? { lastLint: state.lastLintFailure } : {}) });
    if (!shots) {
      const lintExhausted = state.lintRounds === rounds && state.lintRounds > 0;
      const error = coded('world_not_made', `No clean world after ${rounds} rounds.`, {
        phase: lintExhausted ? 'world_apply' : 'world_loop',
        terminal_reason: lintExhausted ? 'lint_exhausted' : 'no_clean_world',
        ...(lintExhausted ? { reason: 'SpatialLang lint rejected every candidate through the world build rounds.' } : {}),
        rounds,
        lint_rounds: state.lintRounds,
        ...(state.lastLintFailure ? { last_lint: state.lastLintFailure } : {}),
      });
      if (lintExhausted) error[terminalLintFailure] = true;
      throw error;
    }
    return { ...shots, camera: state.camera, bundle: await client.bundle(jobId), rounds, lintRounds: state.lintRounds, lookRounds: state.lookRounds, finished };
  } finally {
    await client.remove(jobId).catch(() => {});
  }
}

// The legend stored with a place's grounding, as lines of "A001 = What it is", or '' when it has none.
export function legendLines(text) {
  return String(text || '').split('\n').filter((l) => /^[A-Z]\d{3}/.test(l)).join('\n');
}

// The media store takes only pictures, video and audio, so a world or scene is kept as a lossless PNG holding its JSON.
const PACK_WIDTH = 512;
export async function packJson(value) {
  const zipped = gzipSync(Buffer.from(JSON.stringify(value)));
  const body = Buffer.concat([Buffer.alloc(4), zipped]);
  body.writeUInt32BE(zipped.length, 0);
  const height = Math.max(1, Math.ceil(body.length / (PACK_WIDTH * 3)));
  const raw = Buffer.alloc(PACK_WIDTH * height * 3);
  body.copy(raw);
  return sharp(raw, { raw: { width: PACK_WIDTH, height, channels: 3 } }).png().toBuffer();
}
export async function unpackJson(png) {
  const { data } = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  return JSON.parse(gunzipSync(data.subarray(4, 4 + data.readUInt32BE(0))).toString());
}

export const WORLD_SLOTS = Object.freeze({ top: 'grounding_top_down', view: 'grounding_perspective', bundle: 'spatial_world' });

// Which projects may use worlds: every project when unset, else a comma list, so it can be proven on one first.
export function spatialProjects(env) {
  const list = String(env.SPATIAL_PROJECTS || '').split(',').map((s) => s.trim()).filter(Boolean);
  return list.length ? new Set(list) : null;
}

// The staging loops' round caps are workflow parameters (Phase 6): how many writer rounds a world or a scene build may
// take before it must stop, set by the deployment, with small defaults — never an open-ended self-judged loop.
export function spatialRounds(env) {
  const cap = (v, dflt) => { const n = Number(v); return Number.isFinite(n) && n >= 1 ? Math.floor(n) : dflt; };
  return { world: cap(env.SPATIAL_WORLD_ROUNDS, 8), scene: cap(env.SPATIAL_SCENE_ROUNDS, 5) };
}

// A world is a derived cache of its location's graph slice (Phase 6): this fingerprint of the slice it was built from is
// stamped on the stored world, and a later build whose graph slice fingerprints differently has a stale world. The
// comparison is over the build inputs only — the graph's words for the place and its picked reference picture — so it
// judges nothing about the place; it only notices that what the world was made from has changed.
export function worldGraphBasis({ project_id, workspace_id, location, reference }) {
  const serialized = stableJson({
    project_id, workspace_id: workspace_id ?? null, location: location ?? null,
    reference_sha256: reference?.bytes ? sha256(reference.bytes) : null, world_process: WORLD_PROCESS,
  });
  return typeof serialized === 'string' ? sha256(serialized) : null;
}

// Whether the place's stored world still matches the graph as it now stands, without building anything: a world with
// no stored fingerprint (stored before fingerprints, or placed by hand) counts as matching, as in ensureLocationWorld.
export async function worldGraphCurrent(ctx, { project_id, workspace_id, node }) {
  const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links ?? [];
  const storedBasis = links.find((l) => l.slot === WORLD_SLOTS.top && !l.is_stale)?.association_meta?.graph_basis ?? null;
  if (!storedBasis) return true;
  const { location, reference } = await worldInputs(ctx, { project_id, workspace_id, node, links });
  const basis = worldGraphBasis({ project_id, workspace_id, location, reference });
  return !basis || basis === storedBasis;
}

// One Luna call on OpenAI's Responses API, continuing from the last answer. Medium effort by default, a setting.
export function lunaWriter(env, fetchImpl = globalThis.fetch, log = () => {}) {
  if (!env.OPENAI_API_KEY) return null;
  const model = env.SPATIAL_WRITER_MODEL || 'gpt-6-luna';
  const effort = env.SPATIAL_WRITER_EFFORT || 'medium';
  const url = (env.OPENAI_BASE_URL || 'https://api.openai.com/v1') + '/responses';
  return {
    async write({ instructions, content, previous }) {
      let last = 'no attempt';
      for (let attempt = 1; attempt <= 4; attempt++) {
        try {
          const r = await fetchImpl(url, {
            method: 'POST',
            headers: { authorization: 'Bearer ' + env.OPENAI_API_KEY, 'content-type': 'application/json' },
            signal: AbortSignal.timeout(600000),
            body: JSON.stringify({ model, reasoning: { effort }, instructions, ...(previous ? { previous_response_id: previous } : {}), input: [{ role: 'user', content }] }),
          });
          const data = await r.json();
          if (r.ok) {
            log({ event: 'spatial_writer_call', model, effort, usage: data.usage ?? null });
            const text = (data.output ?? []).filter((o) => o.type === 'message').flatMap((o) => o.content ?? []).filter((c) => c.type === 'output_text').map((c) => c.text).join('');
            return { text, id: data.id };
          }
          last = 'status ' + r.status;
        } catch (error) {
          last = error?.name === 'TimeoutError' ? 'timeout' : 'network';
        }
        log({ event: 'spatial_writer_retry', attempt, reason: last });
        if (attempt < 4) await new Promise((res) => setTimeout(res, 3000 * attempt));
      }
      throw coded('world_writer_unavailable', 'The world writer could not be reached: ' + last);
    },
  };
}

export const runningWorlds = new Map();

// Raise this when a change to how places are built should reach worlds already stored: the next item there builds the place again.
// A world stored before versions counts as 1. 2: each room of a place is its own room doing its own job (Nik 2026-11-05: the bar's
// kitchen and dining room ran together).
export const WORLD_PROCESS = 3;
export const hasFreshWorld = (links) => links.some((l) => l.slot === WORLD_SLOTS.top && !l.is_stale);
export const hasCurrentWorld = (links) => links.some((l) => l.slot === WORLD_SLOTS.top && !l.is_stale && (l.association_meta?.made_with ?? 1) >= WORLD_PROCESS);

// What a writer needs to build this place: the graph's words and the picked reference picture, if any.
export async function worldInputs(ctx, { project_id, workspace_id, node, links }) {
  const answer = await ctx.storyAtom.graphFields(ctx.owner, { project_id, workspace_id, node });
  const picked = links.find((l) => l.role === 'reference' && l.slot === EXPLORATION_SLOT && l.rebase === true && !l.is_stale);
  const reference = picked ? { bytes: await bytesOf(ctx, project_id, picked.media_id, { tagged: false }), mimeType: 'image/png' } : undefined;
  return { location: answer?.location ?? answer, reference };
}

// Store a finished world and link its two shots as the place's grounding. The same for every writer.
export async function storeWorld(ctx, { project_id, workspace_id, node, made }) {
  const store = (bytes, filename, mime_type, kind) => storeDerived(ctx, project_id, { bytes, filename, mime_type, kind });
  const stored = {
    top: await store(made.top, 'world_top_down.png', 'image/png', 'morpheus.spatial_render/v1'),
    view: await store(made.view, 'world_inside.png', 'image/png', 'morpheus.spatial_render/v1'),
    bundle: await storeDerived(ctx, project_id, { bytes: await packJson(made.bundle), filename: 'world_bundle.png', mime_type: 'image/png', kind: 'morpheus.spatial_world/v1', internal: true }),
  };
  for (const [part, media_id] of Object.entries(stored)) {
    await linkMedia(ctx, project_id, { node, media_id, role: 'board', slot: WORLD_SLOTS[part], workspace_id: workspace_id ?? null, association_meta: { legend: made.legends?.[part] ?? made.legend, made_with: WORLD_PROCESS, ...(made.graph_basis ? { graph_basis: made.graph_basis } : {}), ...(part === 'view' && made.camera ? { camera: made.camera } : {}) } }, { idempotency_key: ('world-' + part + '-' + media_id).slice(0, 100) });
  }
  ctx.log?.({ event: 'spatial_world_made', node, rounds: made.rounds, lookRounds: made.lookRounds, finished: made.finished });
  return stored;
}

// A shot that cannot be read is not judged here: painting from it fails on its own.
async function isOffShape(ctx, project_id, link) {
  try {
    const { width, height } = await sharp(await bytesOf(ctx, project_id, link.media_id, { tagged: false })).metadata();
    return Math.abs(width / height - SIZE.width / SIZE.height) > 0.02;
  } catch {
    return false;
  }
}

// Every render is 16:9. A shot stored before that is taken again from the place's stored world, so nothing is painted from another shape.
// The camera the writer chose goes with it. Older worlds did not store one: those take the default view. What was painted from the old shot is
// offered by a rebuild wave through its process version (waves.js PROCESS_VERSIONS), not by a stale mark, since the geometry is the same.
async function reshootOffShape(ctx, { project_id, workspace_id, node, links }) {
  const shots = links.filter((l) => (l.slot === WORLD_SLOTS.top || l.slot === WORLD_SLOTS.view) && !l.is_stale && l.media_id);
  const off = [];
  for (const l of shots) if (await isOffShape(ctx, project_id, l)) off.push(l);
  if (!off.length) return null;
  const world = links.find((l) => l.slot === WORLD_SLOTS.bundle && !l.is_stale);
  if (!world) throw coded('world_off_shape', `A render of ${node} is not 16:9 and its world is not stored to shoot it again.`);
  const job = await ctx.spatial.create(await unpackJson(await bytesOf(ctx, project_id, world.media_id, { tagged: false })));
  try {
    const camera = links.find((l) => l.slot === WORLD_SLOTS.view && !l.is_stale)?.association_meta?.camera ?? null;
    const made = await worldShots(ctx.spatial, job, '/world/' + node, camera);
    for (const part of ['top', 'view']) {
      if (!off.some((l) => l.slot === WORLD_SLOTS[part])) continue;
      const media_id = await storeDerived(ctx, project_id, { bytes: made[part], filename: part === 'top' ? 'world_top_down.png' : 'world_inside.png', mime_type: 'image/png', kind: 'morpheus.spatial_render/v1' });
      await linkMedia(ctx, project_id, { node, media_id, role: 'board', slot: WORLD_SLOTS[part], workspace_id: workspace_id ?? null, association_meta: { legend: made.legends?.[part] ?? made.legend, ...(part === 'view' && camera ? { camera } : {}) } }, { idempotency_key: ('world-' + part + '-' + media_id).slice(0, 100) });
    }
    await ctx.repo.media(ctx.owner, 'mark_stale', { project_id, idempotency_key: ('reshot-' + off[0].media_id).slice(0, 100), items: off.map((l) => ({ node, media_id: l.media_id, reason: 'This render was not 16:9. It was shot again from the same world.' })) });
    ctx.log?.({ event: 'spatial_world_reshot', node, slots: off.map((l) => l.slot) });
    return { reshot: off.map((l) => l.slot) };
  } finally {
    await ctx.spatial.remove(job).catch(() => {});
  }
}

// Before a location's first picture: build its world once, store it, and link its two shots as that location's grounding.
// Does nothing when worlds are off, or the place already has a current world whose shots are 16:9. A world from an older process is
// built again and the old one retired, so scenes stage again in the new one. A world whose graph slice has changed since it was
// built (its stored fingerprint no longer matches the graph) is likewise built again from the new slice and retired. A failure is flagged and stops the item, which stays
// retryable: it never falls back to the text path. Concurrent items for one place share the one run.
export async function ensureLocationWorld(ctx, { project_id, workspace_id, node }) {
  if (!ctx.spatial || !ctx.worldWriter || !node) return null;
  if (ctx.worldProjects && !ctx.worldProjects.has(project_id)) return null;
  const key = project_id + '|' + node;
  if (runningWorlds.has(key)) return runningWorlds.get(key);
  let failureKey = null;
  let cachedFailure = false;
  const run = (async () => {
    const links = (await ctx.repo.media(ctx.owner, 'node_links', { project_id, node })).links ?? [];
    const { location, reference } = await worldInputs(ctx, { project_id, workspace_id, node, links });
    // The world is a derived cache of the graph slice above (Phase 6): a stored world whose slice fingerprint no longer
    // matches the graph as it now stands is stale, however new its process is, and the place is built again from the new
    // slice. A world stored before fingerprints were kept counts as matching.
    const graphBasis = worldGraphBasis({ project_id, workspace_id, location, reference });
    const storedBasis = links.find((l) => l.slot === WORLD_SLOTS.top && !l.is_stale)?.association_meta?.graph_basis ?? null;
    const graphStale = Boolean(graphBasis && storedBasis && storedBasis !== graphBasis);
    if (hasCurrentWorld(links) && !graphStale) return reshootOffShape(ctx, { project_id, workspace_id, node, links });
    const parent = location?.node;
    const revision = links.filter(l => Object.values(WORLD_SLOTS).includes(l.slot)).map(l => ({
      slot: l.slot, media_id: l.media_id ?? null, stale: Boolean(l.is_stale), made_with: l.association_meta?.made_with ?? null,
    })).sort((a, b) => a.slot.localeCompare(b.slot) || String(a.media_id).localeCompare(String(b.media_id)));
    let basis = null;
    try {
      const serialized = stableJson({
        project_id, workspace_id: workspace_id ?? null, parent,
        location,
        reference_sha256: reference?.bytes ? sha256(reference.bytes) : null,
        revision, world_process: WORLD_PROCESS, phase: 'world_build',
      });
      if (typeof serialized === 'string' && parent) basis = sha256(serialized);
    } catch { basis = null; }
    const prep = ctx.wavePreparation;
    const failures = prep?.worldFailures instanceof Map ? prep.worldFailures : null;
    if (failures && basis && parent && prep.scope?.owner === ctx.owner && prep.scope?.project_id === project_id
      && prep.scope?.workspace_id === workspace_id && prep.scope?.wave_id) {
      failureKey = [ctx.owner, project_id, workspace_id ?? '', prep.scope.wave_id, parent, WORLD_PROCESS, basis, 'world_build'].join('|');
      const prior = failures.get(failureKey);
      if (prior) {
        cachedFailure = true;
        throw coded(prior.code, prior.message, prior.details);
      }
    }
    const made = await runWorldLoop({ client: ctx.spatial, luna: ctx.worldWriter, location, scope: '/world/' + node, reference, stopAfterRounds: ctx.worldRounds ?? WORLD_ROUNDS, log: (l) => { touchWavePreparation(ctx.wavePreparation); ctx.log?.({ ...l, node }); } });
    const stored = await storeWorld(ctx, { project_id, workspace_id, node, made: { ...made, ...(graphBasis ? { graph_basis: graphBasis } : {}) } });
    const older = links.filter((l) => Object.values(WORLD_SLOTS).includes(l.slot) && !l.is_stale && l.media_id);
    if (older.length) await ctx.repo.media(ctx.owner, 'mark_stale', { project_id, idempotency_key: ('rebuilt-' + stored.bundle).slice(0, 100), items: older.map((l) => ({ node, media_id: l.media_id, reason: graphStale ? 'The place changed in the story graph. Its world was built again from the new graph.' : 'This world was built by an older process. The place was built again.' })) });
    return stored;
  })().catch(async (error) => {
    if (failureKey && terminalWorldFailure(error)) {
      ctx.wavePreparation.worldFailures.set(failureKey, {
        code: error.code,
        message: error.message,
        details: error.details,
      });
    }
    const details = terminalWorldFailure(error) ? error.details : undefined;
    if (!cachedFailure) {
      ctx.log?.({ event: 'spatial_world_failed', node, code: error.code ?? error.message, ...(details ? { details } : {}) });
      await ctx.storyAtom.raiseFlag(ctx.owner, { project_id, kind: 'provider_failure', node, message: 'The 3D world of ' + node + ' could not be made (' + (error.code ?? 'failed') + '). Try again.' }).catch(() => {});
    }
    throw error;
  }).finally(() => runningWorlds.delete(key));
  runningWorlds.set(key, run);
  return run;
}
