import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const PACKAGE_ROOT = path.resolve(fileURLToPath(new URL('../..', import.meta.url)));

/**
 * Animation library: body animations for the cast mannequin, generated with Meshy and kept here
 * for good (Meshy deletes API results after 3 days). Clips live in public/animations/<ID>.glb with
 * public/animations/index.json, so the studio plays them by pose name (<Pose base="BOW">), and the
 * CLI (spx anim), the MCP server (spatial_animation) and any other tool read the same index.
 *
 * Sources
 *   meshy_library   one of Meshy's ~600 preset actions (idles, sitting, dances, bows, pick-ups...)
 *   meshy_prompt    a Text to Motion clip from a written prompt, for moves the presets lack
 *
 * Every clip is retargeted onto one Meshy rig of public/models/standin.glb, so all of them play on the
 * same skeleton. The rig expires with Meshy's retention and is redone on demand.
 */

const API = 'https://api.meshy.ai/openapi/v1';
/** The sculpted body every actor wears, before rigging */
export const RIG_MODEL = 'public/models/standin.glb';
const CLIP_ID = /^[A-Z][A-Z0-9_]{1,47}$/;
const POLL_MS = 3000;
const TASK_TIMEOUT_MS = 15 * 60_000;

export type ClipSource = 'meshy_library' | 'meshy_prompt';

export interface AnimationClipEntry {
  /** Pose name scenes use: <Pose base="DANCE_SLEEVE"> */
  id: string;
  label: string;
  source: ClipSource;
  /** Plays on repeat (idles, dances) or once and holds its last frame (bow, sit down) */
  loop: boolean;
  /** Published path the studio fetches, relative to public/ */
  file: string;
  category?: string;
  meshyActionId?: number;
  meshyName?: string;
  prompt?: string;
  durationS?: number;
  taskId: string;
  createdAt: string;
}

export interface AnimationIndex {
  version: 1;
  /**
   * Meshy rig of the cast mannequin every clip is retargeted onto. `body` is that rigged character
   * (its own skeleton, not the source model's), which the studio wears whenever it plays library clips.
   */
  rig: { taskId: string; model: string; body: string; createdAt: string; expiresAt: number } | null;
  clips: Record<string, AnimationClipEntry>;
}

export interface LibraryAction {
  action_id: number;
  name: string;
  key?: string;
  category: string;
  sub_category?: string;
  preview_url?: string;
}

export const animationsDir = (root: string) => path.join(root, 'public', 'animations');
const indexPath = (root: string) => path.join(animationsDir(root), 'index.json');

export function loadAnimationIndex(root: string): AnimationIndex {

  let p = indexPath(root);
  if (!fs.existsSync(p)) p = path.join(PACKAGE_ROOT, 'public', 'animations', 'index.json');
  if (!fs.existsSync(p)) return { version: 1, rig: null, clips: {} };
  const raw = JSON.parse(fs.readFileSync(p, 'utf8')) as AnimationIndex;
  return { version: 1, rig: raw.rig ?? null, clips: raw.clips ?? {} };
}

function saveAnimationIndex(root: string, index: AnimationIndex) {
  fs.mkdirSync(animationsDir(root), { recursive: true });
  const sorted = Object.fromEntries(Object.entries(index.clips).sort(([a], [b]) => a.localeCompare(b)));
  fs.writeFileSync(indexPath(root), JSON.stringify({ ...index, clips: sorted }, null, 2) + '\n');
}

/** The Meshy key from MESHY_API_KEY (or MESHY_API); never logged or written anywhere */
function meshyKey(): string {
  const key = process.env.MESHY_API_KEY || process.env.MESHY_API;
  if (!key) throw new Error('No Meshy key: set MESHY_API_KEY (or MESHY_API) in the environment that runs spx.');
  return key.trim();
}

async function meshy<T>(method: 'GET' | 'POST', route: string, body?: unknown): Promise<T> {
  for (let attempt = 0; ; attempt++) {
    const res = await fetch(`${API}${route}`, {
      method,
      headers: { Authorization: `Bearer ${meshyKey()}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(120_000),
    });
    if (res.status === 429 && attempt < 6) {
      const wait = Number(res.headers.get('retry-after')) || 5 * (attempt + 1);
      await new Promise((r) => setTimeout(r, wait * 1000));
      continue;
    }
    const text = await res.text();
    if (!res.ok) throw new Error(`Meshy ${method} ${route} answered ${res.status}: ${text.slice(0, 300)}`);
    return JSON.parse(text) as T;
  }
}

interface MeshyTask {
  id: string;
  status: 'PENDING' | 'IN_PROGRESS' | 'SUCCEEDED' | 'FAILED' | 'CANCELED';
  progress: number;
  expires_at?: number;
  task_error?: { message?: string } | null;
  result?: Record<string, any>;
}

async function waitForTask(kind: 'rigging' | 'animations' | 'text-to-motion', id: string): Promise<MeshyTask> {
  const deadline = Date.now() + TASK_TIMEOUT_MS;
  for (;;) {
    const task = await meshy<MeshyTask>('GET', `/${kind}/${id}`);
    if (task.status === 'SUCCEEDED') return task;
    if (task.status === 'FAILED' || task.status === 'CANCELED') {
      throw new Error(`Meshy ${kind} task ${id} ${task.status.toLowerCase()}: ${task.task_error?.message || 'no reason given'}`);
    }
    if (Date.now() > deadline) throw new Error(`Meshy ${kind} task ${id} still ${task.status} after ${TASK_TIMEOUT_MS / 60_000} min`);
    await new Promise((r) => setTimeout(r, POLL_MS));
  }
}

async function download(url: string, to: string) {
  const res = await fetch(url, { signal: AbortSignal.timeout(300_000) });
  if (!res.ok) throw new Error(`Downloading ${path.basename(to)} failed: HTTP ${res.status}`);
  fs.mkdirSync(path.dirname(to), { recursive: true });
  fs.writeFileSync(to, Buffer.from(await res.arrayBuffer()));
}

/** Search Meshy's preset actions (free: costs no credits) */
export async function searchLibrary(query?: string, category?: string): Promise<LibraryAction[]> {
  const q = new URLSearchParams();
  if (query) q.set('search', query);
  if (category) q.set('category', category);
  const out = await meshy<LibraryAction[] | { result?: LibraryAction[] }>('GET', `/animations/library${q.size ? `?${q}` : ''}`);
  return Array.isArray(out) ? out : out.result ?? [];
}

/** The live rig for the cast mannequin, rigging it again when Meshy has expired the last one (5 credits) */
/**
 * What a clip file needs: its motion and the bones it moves. Meshy's clip files also carry a whole copy of the body,
 * which the studio never reads from them: it wears the one rigged body.
 */
export function stripClipGlb(glb: Buffer): Buffer {
  const jsonLength = glb.readUInt32LE(12);
  const json = JSON.parse(glb.subarray(20, 20 + jsonLength).toString());
  const bin = glb.subarray(20 + jsonLength + 8);
  const keep = new Map<number, number>();
  const accessors: unknown[] = [];
  const bufferViews: unknown[] = [];
  const chunks: Buffer[] = [];
  let offset = 0;
  const carry = (index: number) => {
    const known = keep.get(index);
    if (known !== undefined) return known;
    const a = json.accessors[index];
    const v = json.bufferViews[a.bufferView];
    const bytes = bin.subarray(v.byteOffset ?? 0, (v.byteOffset ?? 0) + v.byteLength);
    const pad = Buffer.alloc((4 - (bytes.length % 4)) % 4);
    bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: bytes.length });
    accessors.push({ ...a, bufferView: bufferViews.length - 1 });
    chunks.push(bytes, pad);
    offset += bytes.length + pad.length;
    keep.set(index, accessors.length - 1);
    return accessors.length - 1;
  };
  const animations = (json.animations ?? []).map((clip: any) => ({
    ...clip,
    samplers: clip.samplers.map((s: any) => ({ ...s, input: carry(s.input), output: carry(s.output) })),
  }));
  const nodes = (json.nodes ?? []).map(({ mesh: _mesh, skin: _skin, ...node }: any) => node);
  const out = Buffer.from(JSON.stringify({ asset: json.asset, scene: json.scene, scenes: json.scenes, nodes, animations, accessors, bufferViews, buffers: [{ byteLength: offset }] }));
  const jsonChunk = Buffer.concat([out, Buffer.alloc((4 - (out.length % 4)) % 4, 0x20)]);
  const binChunk = Buffer.concat(chunks);
  const head = Buffer.alloc(12);
  head.write('glTF');
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(12 + 8 + jsonChunk.length + 8 + binChunk.length, 8);
  const jsonHead = Buffer.alloc(8);
  jsonHead.writeUInt32LE(jsonChunk.length, 0);
  jsonHead.write('JSON', 4);
  const binHead = Buffer.alloc(8);
  binHead.writeUInt32LE(binChunk.length, 0);
  binHead.write('BIN\0', 4);
  return Buffer.concat([head, jsonHead, jsonChunk, binHead, binChunk]);
}

const keepMotionOnly = (file: string) => fs.writeFileSync(file, stripClipGlb(fs.readFileSync(file)));

export async function ensureRig(root: string, opts: { force?: boolean } = {}): Promise<string> {
  const index = loadAnimationIndex(root);
  const model = RIG_MODEL;
  const body = 'animations/rig/mannequin_rigged.glb';
  const live = index.rig && index.rig.expiresAt - Date.now() > 60 * 60_000;
  if (!opts.force && live && fs.existsSync(path.join(root, 'public', body))) return index.rig!.taskId;
  let taskId = !opts.force && live ? index.rig!.taskId : '';
  if (!taskId) {
    const glb = fs.readFileSync(path.join(root, model));
    taskId = (await meshy<{ result: string }>('POST', '/rigging', { model_url: `data:model/gltf-binary;base64,${glb.toString('base64')}`, height_meters: 1.7 })).result;
  }
  const task = await waitForTask('rigging', taskId);
  const r = task.result ?? {};
  if (!r.rigged_character_glb_url) throw new Error(`Meshy rig ${taskId} finished without a rigged character GLB`);
  await download(r.rigged_character_glb_url, path.join(root, 'public', body));
  // Meshy rigs come with a walk and a run on the same skeleton: they become WALK and RUN
  const now = new Date().toISOString();
  const basics: Array<[string, string | undefined, string]> = [
    ['WALK', r.basic_animations?.walking_glb_url, 'Walking (rig basic)'],
    ['RUN', r.basic_animations?.running_glb_url, 'Running (rig basic)'],
  ];
  for (const [id, url, label] of basics) {
    if (!url) continue;
    const file = `animations/${id}.glb`;
    await download(url, path.join(root, 'public', file));
    keepMotionOnly(path.join(root, 'public', file));
    index.clips[id] = { id, label, source: 'meshy_library', loop: true, file, category: 'WalkAndRun', taskId, createdAt: now };
  }
  index.rig = { taskId, model, body, createdAt: now, expiresAt: task.expires_at ?? Date.now() + 3 * 86_400_000 };
  saveAnimationIndex(root, index);
  return taskId;
}

export interface ClipRequest {
  id: string;
  label?: string;
  loop?: boolean;
  /** A Meshy preset action id */
  actionId?: number;
  /** Or a written move for Text to Motion, with its length in seconds (2 to 10) */
  prompt?: string;
  duration?: number;
}

function checkRequest(r: ClipRequest) {
  if (!CLIP_ID.test(r.id)) throw new Error(`Clip id "${r.id}" must be UPPER_SNAKE_CASE (it is the pose name scenes use).`);
  if ((r.actionId == null) === !r.prompt) throw new Error(`Clip ${r.id} needs exactly one of actionId or prompt.`);
  if (r.prompt && (r.prompt.length > 400 || !r.duration || r.duration < 2 || r.duration > 10 || (r.duration * 2) % 1 !== 0)) {
    throw new Error(`Clip ${r.id}: a prompt is at most 400 characters with a duration of 2 to 10 s in 0.5 s steps.`);
  }
}

/** Generate one clip onto the mannequin rig, store its GLB and record it in the index */
export async function generateClip(root: string, req: ClipRequest, rigTaskId?: string): Promise<AnimationClipEntry> {
  checkRequest(req);
  const rig = rigTaskId ?? (await ensureRig(root));
  let motionTaskId: string | undefined;
  if (req.prompt) {
    const { result } = await meshy<{ result: string }>('POST', '/text-to-motion', { prompt: req.prompt, mode: 'prime', duration: req.duration });
    motionTaskId = (await waitForTask('text-to-motion', result)).id;
  }
  const body: Record<string, unknown> = { rig_task_id: rig, ...(motionTaskId ? { motion_task_id: motionTaskId } : { action_id: req.actionId }) };
  // The studio plays scenes at 24 fps; presets come resampled to match (prompted clips have no FBX to resample)
  if (!motionTaskId) body.post_process = { operation_type: 'change_fps', fps: 24 };
  const { result: taskId } = await meshy<{ result: string }>('POST', '/animations', body);
  const task = await waitForTask('animations', taskId);
  const url = task.result?.animation_glb_url;
  if (!url) throw new Error(`Meshy animation ${taskId} for ${req.id} finished without a GLB`);
  const file = `animations/${req.id}.glb`;
  await download(url, path.join(root, 'public', file));
  keepMotionOnly(path.join(root, 'public', file));

  let meshyName: string | undefined;
  let category: string | undefined;
  if (req.actionId != null) {
    const hit = (await searchLibrary().catch(() => [])).find((a) => a.action_id === req.actionId);
    meshyName = hit?.name;
    category = hit?.category;
  }
  const entry: AnimationClipEntry = {
    id: req.id,
    label: req.label ?? meshyName ?? req.prompt ?? req.id,
    source: motionTaskId ? 'meshy_prompt' : 'meshy_library',
    loop: req.loop ?? false,
    file,
    category,
    meshyActionId: req.actionId,
    meshyName,
    prompt: req.prompt,
    durationS: req.duration,
    taskId,
    createdAt: new Date().toISOString(),
  };
  // Re-read so concurrent generations never drop each other's entries
  const index = loadAnimationIndex(root);
  index.clips[req.id] = entry;
  saveAnimationIndex(root, index);
  return entry;
}

/** Generate several clips, a few at a time (Meshy allows 10 tasks in flight on Pro) */
export async function generateClips(root: string, reqs: ClipRequest[], concurrency = 4) {
  reqs.forEach(checkRequest);
  const rig = await ensureRig(root);
  const done: AnimationClipEntry[] = [];
  const failed: Array<{ id: string; error: string }> = [];
  const queue = [...reqs];
  await Promise.all(
    Array.from({ length: Math.min(concurrency, queue.length) }, async () => {
      for (let r = queue.shift(); r; r = queue.shift()) {
        try {
          done.push(await generateClip(root, r, rig));
        } catch (err) {
          failed.push({ id: r.id, error: (err as Error).message });
        }
      }
    })
  );
  return { done, failed };
}

export function formatAnimationIndex(index: AnimationIndex): string {
  const clips = Object.values(index.clips);
  if (!clips.length) return 'No animations yet. Add one: spx anim add <ID> --action <meshy action id> | --prompt "<move>" --duration <s>';
  return clips
    .map((c) => {
      const from = c.source === 'meshy_prompt' ? `prompt: ${c.prompt}` : c.meshyActionId != null ? `#${c.meshyActionId} ${c.meshyName ?? ''}` : c.label;
      return `${c.id.padEnd(22)} ${c.loop ? 'loop' : 'once'}  ${from}`;
    })
    .join('\n');
}
