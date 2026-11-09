// Local handlers for the cloud-write guard's REDIRECT table (cloud-write-guard.mjs, D12) and local read surface:
// media and node links are written to and read from the person's own machine (studio.sqlite3 + project media folder),
// never the cloud database or morpheus-cloud-mcp.
//   createMwLocalMedia({ db, log }) -> { saveMedia(args), linkNodeMedia(args), readMedia(name, args, opts), asMcpClient(opts) }
//   db: the sqlite db adapter (sqlite-db.mjs). Bytes go through db.storage: a file in the D9 folder (%USERPROFILE%\Morpheus Studio\
//   <project>\<kind>\, or MORPHEUS_STUDIO_MEDIA) and a studio_objects row with rel_path, under the key local/<project>/<media_id>
//   (the key media-mirror.mjs uses). Metadata and node links are rows in studio_rows (tables local_media, node_media_links).
//
// saveMedia(args) dispatches on what the guard passes:
//   args.bytes (Uint8Array)   -> store: a new media_id, the file, a local_media row. Idempotent per { project_id, idempotency_key }.
//                                Returns { media_id, width, height, status: 'ready' }. This is the direct path: see the media.mjs note.
//   args.media_id, no bytes   -> finalize_media_upload, or import_exploration_image: the media must already be stored locally (a
//                                local_media row, or an object under the same key). With args.node the link is recorded too (role
//                                exploration_base). Returns { media_id, status: 'ready', width, height }.
//   neither                   -> reserve_media_upload: refused with code local_upload_needs_bytes. The reserve args carry no bytes and
//                                the cloud signed URL cannot be used, so the bytes must reach saveMedia directly (media.mjs uploadMedia).
// linkNodeMedia(args) records { project_id, node, media_id, role, time_point } in node_media_links (a unique key per link, so a repeat
// is a no-op) and returns { linked: true, node, media_id }. The media must be stored locally first.
// Every refusal is thrown with a code only (no paths, no argument content); the guard turns a throw into local_write_failed.
import { randomBytes } from 'node:crypto';
import { imageSize } from '../media.mjs';
import { MW_READ_TOOLS, MW_WRITE_TOOLS } from './cloud-write-guard.mjs';

const MEDIA_ID = /^media_[0-9a-f]{32}$/;
const PROJECT_ID = /^[A-Za-z0-9_-]{1,160}$/;
// The record kind a picture is filed under (media-store.mjs MEDIA_KINDS). Anything else files under sources.
const KIND_OF = Object.freeze({ cast: 'cast', location: 'locations', locations: 'locations', prop: 'props', props: 'props', cover: 'cover', storyboard: 'storyboard', video: 'video', exports: 'exports' });
const defaultLog = line => console.log(JSON.stringify(line));
const fail = (code, status = 400) => Object.assign(new Error(code), { code, status });
const text = (v, max = 200) => (typeof v === 'string' && v.trim() && v.length <= max ? v.trim() : null);
const keyOf = (project, media_id) => 'local/' + project + '/' + media_id;
const ready = (row) => ({ media_id: row.media_id, width: row.width ?? null, height: row.height ?? null, status: 'ready' });
const mcpReply = (payload, meta = null) => ({
  content: [{ type: 'text', text: JSON.stringify(payload) }],
  structuredContent: payload,
  ...(meta ? { _meta: meta } : {}),
});

const ALL_MW_TOOLS = Object.freeze([...new Set([...MW_WRITE_TOOLS, ...MW_READ_TOOLS])].map(name => Object.freeze({
  name,
  description: `Local Morpheus media tool (${name})`,
  inputSchema: { type: 'object', properties: {} },
})));

export function createMwLocalMedia({ db, storage = db?.storage, onLink = null, log = defaultLog } = {}) {
  if (!db || !storage) throw fail('local_media_db_missing', 500);
  const emit = action => log({ ts: new Date().toISOString(), event: 'mw_local_media', action });

  const projectOf = args => {
    const p = args?.project_id;
    if (typeof p !== 'string' || !PROJECT_ID.test(p)) throw fail('bad_project');
    return p;
  };

  // A stored media item: its local_media row, else an object under the same key (media-mirror.mjs). Null when neither exists.
  async function storedMedia(project, media_id) {
    const [row] = await db.select('local_media', { project_id: project, media_id });
    if (row) return row;
    const bytes = await storage.download(keyOf(project, media_id));
    return bytes ? { media_id, project_id: project, width: null, height: null } : null;
  }

  async function recordLink(fields) {
    const row = {
      project_id: fields.project,
      node: fields.node,
      media_id: fields.media_id,
      role: fields.role,
      time_point: fields.time_point ?? null,
      label: fields.label ?? null,
      workspace_id: fields.workspace_id ?? null,
      rebase: fields.rebase === true,
      updated_at: new Date().toISOString(),
    };
    await db.upsert('node_media_links', row, ['project_id', 'node', 'media_id', 'role', 'time_point']);
    if (typeof onLink === 'function') await onLink({ project_id: row.project_id, node: row.node, media_id: row.media_id, role: row.role === 'exploration_base' ? 'reference' : row.role, time_point: row.time_point, workspace_id: row.workspace_id, rebase: row.rebase }).catch(() => {});
    emit('linked');
    return { linked: true, node: row.node, media_id: row.media_id };
  }

  async function store(args) {
    const project = projectOf(args);
    const bytes = args.bytes;
    if (!bytes.length) throw fail('bad_bytes');
    const mime = text(args.mime_type, 100);
    const filename = text(args.filename, 200) ?? 'media';
    const idem = text(args.idempotency_key, 200);
    if (idem) {
      const [prior] = await db.select('local_media', { project_id: project, idempotency_key: idem });
      if (prior) return ready(prior);
    }
    const media_id = 'media_' + randomBytes(16).toString('hex');
    const kind = KIND_OF[args.kind] ?? 'sources';
    const key = keyOf(project, media_id);
    await storage.upload(key, bytes, mime ?? undefined, { name: filename, kind, project_id: project });
    const size = imageSize(bytes) || {};
    const row = {
      media_id, project_id: project, key, kind, name: filename, mime_type: mime, size: bytes.length,
      width: size.width ?? null, height: size.height ?? null, idempotency_key: idem, created_at: new Date().toISOString(),
    };
    try { await db.insert('local_media', [row]); }
    catch (error) { await storage.remove(key); throw error; }   // no file without its metadata row
    emit('stored');
    return ready(row);
  }

  async function known(args) {
    const project = projectOf(args);
    if (!MEDIA_ID.test(args.media_id)) throw fail('bad_media');
    const found = await storedMedia(project, args.media_id);
    if (!found) throw fail('media_unknown', 404);
    const node = text(args.node, 200);
    if (node) await recordLink({ project, node, media_id: args.media_id, role: 'exploration_base', time_point: null, rebase: true });
    return ready(found);
  }

  async function saveMedia(args = {}) {
    if (args.bytes instanceof Uint8Array) return store(args);
    if (typeof args.media_id === 'string') return known(args);
    throw fail('local_upload_needs_bytes');
  }

  async function linkNodeMedia(args = {}) {
    const project = projectOf(args);
    const node = text(args.node ?? args.node_id, 200);
    if (!node) throw fail('bad_node');
    if (!MEDIA_ID.test(args.media_id)) throw fail('bad_media');
    if (!(await storedMedia(project, args.media_id))) throw fail('media_unknown', 404);
    return recordLink({
      project, node, media_id: args.media_id, role: text(args.role, 60) ?? 'reference',
      time_point: text(args.time_point, 200), label: text(args.label, 200), workspace_id: text(args.workspace_id, 200), rebase: args.rebase === true,
    });
  }

  /** Local read handlers for LOCAL_READ_TOOLS so Local Studio never calls morpheus-cloud-mcp over the network. */
  async function readMedia(name, args = {}, { port = 3106 } = {}) {
    if (name === 'get_media_delivery') {
      const project = projectOf(args);
      if (!MEDIA_ID.test(args.media_id)) throw fail('bad_media');
      const found = await storedMedia(project, args.media_id);
      if (!found) return { isError: true, content: [{ type: 'text', text: 'media_unknown' }] };
      const url = `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(args.media_id)}`;
      const payload = { media_id: args.media_id, status: 'ready', url, delivery_url: url, mime_type: found.mime_type || 'image/png', width: found.width ?? null, height: found.height ?? null, expires_in: 604800 };
      return mcpReply(payload, { url, delivery_url: url });
    }
    if (name === 'list_media') {
      const project = projectOf(args);
      const rows = await db.select('local_media', { project_id: project });
      const offset = Math.max(0, Number(args.offset) || 0);
      const limit = Math.max(1, Math.min(500, Number(args.limit) || 100));
      const media = rows.slice(offset, offset + limit).map(r => ({
        media_id: r.media_id, project_id: r.project_id, status: 'ready', variant: 'clean',
        mime_type: r.mime_type || 'image/png', width: r.width ?? null, height: r.height ?? null,
        size: r.size ?? null, name: r.name ?? null, kind: r.kind ?? 'sources', created_at: r.created_at ?? null,
      }));
      return mcpReply({ media });
    }
    if (name === 'list_node_media') {
      const project = projectOf(args);
      const node = text(args.node ?? args.node_id, 200);
      const rows = await db.select('node_media_links', { project_id: project, ...(node ? { node } : {}) });
      const links = rows.map(l => ({ ...l, is_current: true, stale: false, is_stale: false, variant: 'clean' }));
      return mcpReply({ links });
    }
    if (name === 'get_workspace_audio') {
      projectOf(args);
      return mcpReply({ a1: null });
    }
    if (name === 'get_skill' || name === 'get_agent_policy') {
      return mcpReply({ ok: true, local: true, skill: '' });
    }
    return { isError: true, content: [{ type: 'text', text: 'local_mode_unavailable' }] };
  }

  /** In-process MCP client for the 'mw' service in Local Studio, backed 100% by local SQLite. */
  function asMcpClient({ port = 3106 } = {}) {
    return {
      token: 'local-sqlite',
      sessionId: 'local-mw',
      instructions: '',
      tools: ALL_MW_TOOLS,
      call: (name, args) => readMedia(name, args, { port }),
    };
  }

  async function deleteProjectMedia(args = {}) {
    const project = projectOf(args);
    const confirm = text(args.confirm_project_id, 160);
    if (confirm !== project) throw fail('project_delete_confirmation_required', 409);
    const mediaRows = await db.select('local_media', { project_id: project });
    const linkRows = await db.select('node_media_links', { project_id: project });
    if (args.dry_run === true) {
      return { project_id: project, dry_run: true, ready: true, media_count: mediaRows.length, link_count: linkRows.length };
    }
    for (const r of mediaRows) {
      if (r.key) await storage.remove(r.key).catch(() => {});
    }
    await db.remove('node_media_links', { project_id: project });
    await db.remove('local_media', { project_id: project });
    emit('deleted_project_media');
    return { project_id: project, dry_run: false, deleted: true, media_count: mediaRows.length, link_count: linkRows.length };
  }

  async function saveTrailerPlan(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const boards = Array.isArray(args.boards) ? args.boards : [];
    const row = {
      project_id: project,
      workspace_id,
      target_seconds: Number(args.target_seconds) || 60,
      spoiler_line: text(args.spoiler_line, 200) || null,
      boards,
      updated_at: new Date().toISOString(),
    };
    await db.upsert('local_trailer_plans', row, ['project_id', 'workspace_id']);
    emit('saved_trailer_plan');
    return { project_id: project, workspace_id, saved: true, board_count: boards.length, boards };
  }

  async function setWorkspaceCorrections(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_default';
    const raw = args.corrections;
    let normalized = { cast: {}, locations: {}, props: {}, general: [] };
    if (Array.isArray(raw)) {
      normalized.general = raw.map(item => (typeof item === 'string' ? { note: item } : item)).filter(Boolean);
    } else if (raw && typeof raw === 'object') {
      normalized = {
        cast: raw.cast && typeof raw.cast === 'object' ? raw.cast : {},
        locations: raw.locations && typeof raw.locations === 'object' ? raw.locations : {},
        props: raw.props && typeof raw.props === 'object' ? raw.props : {},
        general: Array.isArray(raw.general) ? raw.general : [],
      };
    }
    await db.upsert('local_workspace_corrections', { project_id: project, workspace_id, corrections: normalized, updated_at: new Date().toISOString() }, ['project_id', 'workspace_id']);
    emit('saved_workspace_corrections');
    return { project_id: project, workspace_id, saved: true, corrections: normalized };
  }

  async function planTrailer(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const target_seconds = Math.max(15, Math.min(180, Number(args.target_seconds) || 60));
    const tps = Array.isArray(args.time_points) ? args.time_points : [];
    const boardDur = target_seconds % 20 === 0 ? 20 : 15;
    const boardCount = Math.max(1, Math.round(target_seconds / boardDur));
    const perBoard = Math.max(1, Math.ceil(tps.length / boardCount));
    const boards = [];
    for (let i = 0; i < boardCount; i++) {
      const slice = tps.slice(i * perBoard, (i + 1) * perBoard);
      const ids = slice.map(t => (typeof t === 'string' ? t : t?.time_point ?? t?.id)).filter(Boolean);
      const first = slice[0] && typeof slice[0] === 'object' ? slice[0] : {};
      boards.push({
        id: `board_${String(i + 1).padStart(2, '0')}`,
        order: i + 1,
        duration_sec: boardDur,
        location: first.location || first.parent_location || 'scene',
        time_points: ids,
        beat: first.action || first.verbatim || `Trailer board ${i + 1}`,
      });
    }
    const arrangement = boards.flatMap(b => b.time_points);
    await saveTrailerPlan({ project_id: project, workspace_id, target_seconds, spoiler_line: args.spoiler_line, boards });
    return { project_id: project, workspace_id, target_seconds, total_seconds: boardCount * boardDur, board_count: boards.length, boards, arrangement };
  }

  return { saveMedia, linkNodeMedia, deleteProjectMedia, saveTrailerPlan, setWorkspaceCorrections, planTrailer, readMedia, asMcpClient };
}
