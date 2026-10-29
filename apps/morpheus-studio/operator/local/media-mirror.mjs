// Local-only mirror of generated pictures: a finished chat tool result (or the project's Morpheus Wire media list) is inspected for
// media ids, each picture is fetched through its delivery link and stored as a real file under
// %USERPROFILE%\Morpheus Studio\<project>\{cover,cast,locations,props,storyboard,sources}\<readable-name>.<ext> via db.storage.upload
// (sqlite-db.mjs + media-store.mjs). Nothing here throws into a chat turn: a failure logs one {"media_mirror":"fail",...} line.
//   mirrorToolResult({ db, project_id, tool, args, structured, fetchDelivery, log }) -> { mirrored, skipped, failed }
//   backfillProject({ db, project_id, listMedia, fetchDelivery, log })               -> { found, mirrored, skipped, failed }
//   createMediaMirror({ db, callTool, log }) -> { onToolResult, backfill, registerRoutes }   (the server wiring; callTool = mediaTools().call)
// fetchDelivery(media_id) -> { bytes, type } | null.   Idempotent: the object key is local/<project>/<media id>.
import { deliveryUrlOf, fetchImageCapped } from '../fetch-image.mjs';

const MEDIA_ID = /^media_[0-9a-f]{32}$/;
const PROJECT_ID = /^[A-Za-z0-9_-]{1,160}$/;
const MAX_DEPTH = 7;
const MAX_IDS = 40;
const NODE_KIND = [[/^(character|cast)_/, 'cast'], [/^(location|place)_/, 'locations'], [/^prop_/, 'props'], [/^time_point_/, 'storyboard']];
const WORD_KIND = [[/cast|character/i, 'cast'], [/location|place|setting/i, 'locations'], [/prop/i, 'props'], [/storyboard|frame/i, 'storyboard'], [/cover/i, 'cover']];
const WAVE_KIND = { cover: 'cover', storyboards: 'storyboard' };
const defaultLog = line => console.log(JSON.stringify(line));
const str = v => (typeof v === 'string' && v.trim() ? v.trim() : null);
const inflight = new Set();

/** The hints one object carries about its picture: name, node, role, time point, kind, state. */
const hintsOf = o => ({
  name: str(o.name) ?? str(o.label) ?? str(o.title) ?? str(o.filename) ?? str(o.original_name),
  node: str(o.node) ?? str(o.node_id) ?? str(o.of_node) ?? str(o.linked_node),
  role: str(o.role), time_point: str(o.time_point), state: str(o.state),
  kind: str(o.node_kind) ?? str(o.kind) ?? str(o.type),
  mime: str(o.mime_type),
});
const merge = (parent, own) => Object.fromEntries(Object.keys(own).map(k => [k, own[k] ?? parent[k] ?? null]));

/** Every media id in a tool result with the hints around it (children inherit their parent's). The first sighting of an id wins. */
export function collectMedia(value, base = {}, found = new Map(), depth = 0) {
  if (depth > MAX_DEPTH || found.size >= MAX_IDS || !value || typeof value !== 'object') return found;
  if (Array.isArray(value)) { for (const v of value) collectMedia(v, base, found, depth + 1); return found; }
  const here = merge(base, hintsOf(value));
  for (const key of ['media_id', 'cover_media_id', 'id']) {
    const id = value[key];
    if (typeof id === 'string' && MEDIA_ID.test(id) && !found.has(id)) found.set(id, here);
  }
  for (const v of Object.values(value)) if (v && typeof v === 'object') collectMedia(v, here, found, depth + 1);
  return found;
}

/** The folder a picture belongs in: its node id, then its own kind words, then its role, then the tool; else sources. */
export function kindFor(hint, tool, args = {}) {
  if (hint.node) for (const [re, kind] of NODE_KIND) if (re.test(hint.node)) return kind;
  if (hint.kind) for (const [re, kind] of WORD_KIND) if (re.test(hint.kind)) return kind;
  if (hint.time_point || hint.role === 'frame') return 'storyboard';
  if (hint.role === 'cover' || hint.role === 'style_ref') return 'cover';
  if (tool === 'cover') return 'cover';
  if (tool === 'states') return 'cast';
  if ((tool === 'wave' || tool === 'review') && WAVE_KIND[args.wave]) return WAVE_KIND[args.wave];
  return 'sources';
}

/** A readable file stem: frame-03, the subject (julie), the subject and its look (julie-night), cover, story-look. */
export function nameFor(hint, kind, media_id) {
  const subject = hint.name ?? (hint.node ? hint.node.replace(/^[a-z]+_/, '').replace(/_[0-9a-f]{8,}$/, '') : null);
  if (kind === 'storyboard') {
    const n = /(\d+)$/.exec(hint.time_point ?? hint.node ?? '');
    if (n) return 'frame-' + String(Number(n[1])).padStart(2, '0');
  }
  if (hint.role === 'style_ref') return 'story-look';
  if (kind === 'cover') return subject && hint.role !== 'cover' ? 'cover-' + subject : 'cover';
  const base = subject ?? 'media-' + media_id.slice(6, 14);
  return hint.role === 'state' && hint.state && hint.state !== base ? base + '-' + hint.state : base;
}

const exists = async (db, key) => db.storage.download(key).then(bytes => Boolean(bytes), () => false);

async function mirrorOne({ db, project_id, media_id, hint, tool, args, fetchDelivery, log }) {
  const key = `local/${project_id}/${media_id}`;
  if (inflight.has(key)) return 'skipped';
  inflight.add(key);
  try {
    if (await exists(db, key)) return 'skipped';
    if (hint.mime && !/^image\//i.test(hint.mime)) return 'skipped';
    const got = await fetchDelivery(media_id);
    if (!got?.bytes?.length) { log({ media_mirror: 'skip', project_id, media_id, reason: 'no_image_bytes' }); return 'skipped'; }
    const kind = kindFor(hint, tool, args);
    await db.storage.upload(key, got.bytes, got.type || hint.mime || 'image/png', { name: nameFor(hint, kind, media_id), kind, project_id });
    return 'mirrored';
  } catch (error) {
    log({ media_mirror: 'fail', project_id, media_id, tool, error: String(error?.message ?? error).slice(0, 200) });
    return 'failed';
  } finally { inflight.delete(key); }
}

/** Mirror the pictures a finished tool result produced. Never throws. */
export async function mirrorToolResult({ db, project_id, tool, args = {}, structured, fetchDelivery, log = defaultLog } = {}) {
  const tally = { mirrored: 0, skipped: 0, failed: 0 };
  try {
    if (!db?.storage || typeof fetchDelivery !== 'function' || !PROJECT_ID.test(String(project_id ?? ''))) return tally;
    if (tool === 'media' && (args?.action === 'list' || args?.action === 'delivery')) return tally;   // lists are the backfill's job
    const found = collectMedia(structured, hintsOf(args && typeof args === 'object' ? args : {}));
    if (typeof args?.media_id === 'string' && MEDIA_ID.test(args.media_id) && !found.has(args.media_id)) found.set(args.media_id, hintsOf(args));
    for (const [media_id, hint] of found) tally[await mirrorOne({ db, project_id, media_id, hint, tool, args, fetchDelivery, log })]++;
  } catch (error) {
    log({ media_mirror: 'fail', project_id, tool, error: String(error?.message ?? error).slice(0, 200) });
    tally.failed++;
  }
  return tally;
}

/** Mirror every picture of the project that Morpheus Wire lists (media generated before the mirror existed). Never throws. */
export async function backfillProject({ db, project_id, listMedia, fetchDelivery, log = defaultLog } = {}) {
  const tally = { found: 0, mirrored: 0, skipped: 0, failed: 0 };
  try {
    if (!db?.storage || typeof listMedia !== 'function' || typeof fetchDelivery !== 'function' || !PROJECT_ID.test(String(project_id ?? ''))) throw new Error('backfill_invalid');
    for (const row of await listMedia(project_id)) {
      if (!row || typeof row !== 'object' || !MEDIA_ID.test(String(row.media_id ?? ''))) continue;
      tally.found++;
      tally[await mirrorOne({ db, project_id, media_id: row.media_id, hint: hintsOf(row), tool: 'backfill', args: {}, fetchDelivery, log })]++;
    }
  } catch (error) {
    log({ media_mirror: 'fail', project_id, tool: 'backfill', error: String(error?.message ?? error).slice(0, 200) });
    tally.failed++;
  }
  return tally;
}

const firstHttps = v => {
  if (typeof v === 'string') return /^https:\/\//.test(v) ? v : null;
  if (v && typeof v === 'object') for (const x of Object.values(v)) { const hit = firstHttps(x); if (hit) return hit; }
  return null;
};
const dataOf = r => r?.structuredContent ?? (() => { try { return JSON.parse(r?.content?.[0]?.text ?? 'null'); } catch { return null; } })() ?? {};

/** The server wiring. callTool(native, args) is mediaTools(person, mcp).call. */
export function createMediaMirror({ db, callTool, log = defaultLog } = {}) {
  const fetchFor = project_id => async media_id => {
    const result = await callTool('get_media_delivery', { project_id, media_id });
    return fetchImageCapped(deliveryUrlOf(result) || firstHttps(result?.structuredContent) || firstHttps(result?._meta));
  };
  const listFor = async project_id => {
    const rows = [];
    for (let offset = 0; offset < 5000; offset += 100) {
      const page = dataOf(await callTool('list_media', { project_id, limit: 100, offset })).media || [];
      rows.push(...page);
      if (page.length < 100) break;
    }
    return rows;
  };
  const backfill = project_id => backfillProject({ db, project_id, listMedia: listFor, fetchDelivery: fetchFor(project_id), log });
  return {
    /** studio-mcp's onToolResult: fire and forget. */
    onToolResult({ project, tool, args, structured }) {
      void mirrorToolResult({ db, project_id: project, tool, args, structured, fetchDelivery: fetchFor(project), log });
    },
    backfill,
    /** POST /studio-api/local/media/backfill { project_id } (loopback only; the launch gate already covers /studio-api). */
    registerRoutes(app, fromThisMachine) {
      app.post('/studio-api/local/media/backfill', async (req, res) => {
        if (!fromThisMachine(req)) return res.status(401).json({ error: 'unauthorized' });
        const project_id = req.body?.project_id;
        if (!PROJECT_ID.test(String(project_id ?? ''))) return res.status(400).json({ error: 'project_id_required' });
        res.json({ project_id, ...(await backfill(project_id)) });
      });
    },
  };
}
