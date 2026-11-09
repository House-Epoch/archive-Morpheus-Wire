// Local handlers for the cloud-write guard's REDIRECT table (cloud-write-guard.mjs, D12) and local read surface:
// media and node links are written to and read from the person's own machine (studio.sqlite3 + project media folder),
// never the cloud database or morpheus-cloud-mcp.
//   createMwLocalMedia({ db, log }) -> { saveMedia(args), linkNodeMedia(args), readMedia(name, args, opts), asMcpClient(opts), ... }
//   db: the sqlite db adapter (sqlite-db.mjs). Bytes go through db.storage: a file in the D9 folder (%USERPROFILE%\Morpheus Studio\
//   <project>\<kind>\, or MORPHEUS_STUDIO_MEDIA) and a studio_objects row with rel_path, under the key local/<project>/<media_id>
//   (the key media-mirror.mjs uses). Metadata and node links are rows in studio_rows (tables local_media, node_media_links).
import { createHash, randomBytes } from 'node:crypto';
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import sharp from 'sharp';
import { imageSize } from '../media.mjs';
import { MW_READ_TOOLS, MW_WRITE_TOOLS } from './cloud-write-guard.mjs';

const execFileAsync = promisify(execFile);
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

const EXTRA_MW_TOOLS = ['compose_director_board', 'start_assembly', 'export_comic_bundle', 'plan_timeline_edit', 'render_timeline_edit', 'import_workspace_media'];
const ALL_MW_TOOLS = Object.freeze([...new Set([...MW_WRITE_TOOLS, ...MW_READ_TOOLS, ...EXTRA_MW_TOOLS])].map(name => Object.freeze({
  name,
  description: `Local Morpheus media tool (${name})`,
  inputSchema: { type: 'object', properties: {} },
})));

const xmlEsc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');

async function fallbackSvgPng(promptText, width = 1280, height = 720) {
  const clean = xmlEsc(String(promptText || 'Scene Frame').slice(0, 140));
  const svg = `<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0%" stop-color="#0f172a"/>
        <stop offset="50%" stop-color="#1e293b"/>
        <stop offset="100%" stop-color="#090d16"/>
      </linearGradient>
    </defs>
    <rect width="100%" height="100%" fill="url(#bg)"/>
    <rect x="40" y="40" width="${width - 80}" height="${height - 80}" fill="none" stroke="#38bdf8" stroke-opacity="0.35" stroke-width="2" rx="12"/>
    <text x="50%" y="50%" fill="#f8fafc" font-family="sans-serif" font-size="28" font-weight="600" text-anchor="middle" dominant-baseline="middle">${clean}</text>
  </svg>`;
  return new Uint8Array(await sharp(Buffer.from(svg)).png().toBuffer());
}

export function createMwLocalMedia({ db, storage = db?.storage, onLink = null, saStore = null, providerFetch = null, port = 3106, log = defaultLog } = {}) {
  if (!db || !storage) throw fail('local_media_db_missing', 500);
  const emit = action => log({ ts: new Date().toISOString(), event: 'mw_local_media', action });
  const getSaStore = () => (typeof saStore === 'function' ? saStore() : saStore);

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
      slot: fields.slot ?? null,
      time_point: fields.time_point ?? null,
      label: fields.label ?? null,
      workspace_id: fields.workspace_id ?? null,
      rebase: fields.rebase === true,
      updated_at: new Date().toISOString(),
    };
    await db.upsert('node_media_links', row, ['project_id', 'node', 'media_id', 'role', 'time_point']);
    if (typeof onLink === 'function') {
      await onLink({
        project_id: row.project_id,
        node: row.node,
        media_id: row.media_id,
        role: row.role === 'exploration_base' ? 'reference' : row.role,
        ...(row.slot ? { slot: row.slot } : {}),
        time_point: row.time_point,
        workspace_id: row.workspace_id,
        rebase: row.rebase,
      }).catch(() => {});
    }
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
      width: args.width ?? size.width ?? null, height: args.height ?? size.height ?? null,
      duration_ms: args.duration_ms ?? null, idempotency_key: idem, created_at: new Date().toISOString(),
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
      slot: text(args.slot, 60),
      time_point: text(args.time_point, 200), label: text(args.label, 200), workspace_id: text(args.workspace_id, 200), rebase: args.rebase === true,
    });
  }

  /** Local read handlers for LOCAL_READ_TOOLS so Local Studio never calls morpheus-cloud-mcp over the network. */
  async function readMedia(name, args = {}, { port: reqPort = port } = {}) {
    if (name === 'get_media_delivery') {
      const project = projectOf(args);
      if (!MEDIA_ID.test(args.media_id)) throw fail('bad_media');
      const found = await storedMedia(project, args.media_id);
      if (!found) return { isError: true, content: [{ type: 'text', text: 'media_unknown' }] };
      const url = `http://127.0.0.1:${reqPort}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(args.media_id)}`;
      const payload = {
        media_id: args.media_id, status: 'ready', url, delivery_url: url,
        mime_type: found.mime_type || 'image/png', width: found.width ?? null, height: found.height ?? null,
        duration_ms: found.duration_ms ?? null, expires_in: 604800,
      };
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
        duration_ms: r.duration_ms ?? null,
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
      const project = projectOf(args);
      const wsId = text(args.workspace_id, 200);
      const [audioRow] = wsId ? await db.select('local_workspace_audio', { project_id: project, workspace_id: wsId }).catch(() => []) : [];
      return mcpReply({ a1: audioRow?.media_id ?? null });
    }
    if (name === 'get_skill' || name === 'get_agent_policy') {
      return mcpReply({ ok: true, local: true, skill: '' });
    }
    return { isError: true, content: [{ type: 'text', text: 'local_mode_unavailable' }] };
  }

  /** In-process MCP client for the 'mw' service in Local Studio, backed 100% by local SQLite. */
  function asMcpClient({ port: reqPort = port } = {}) {
    return {
      token: 'local-sqlite',
      sessionId: 'local-mw',
      instructions: '',
      tools: ALL_MW_TOOLS,
      call: (name, args) => readMedia(name, args, { port: reqPort }),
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

  async function hydrateStoryContext(project) {
    const sa = getSaStore();
    if (!sa) return { timePoints: [], nodes: [], byId: new Map() };
    const [timePoints, nodes] = await Promise.all([
      sa.list('sa_time_points', { project_id: project }, { order: 'order.asc' }).catch(() => []),
      sa.list('sa_nodes', { project_id: project }).catch(() => []),
    ]);
    const byId = new Map(nodes.map(n => [n.id, n]));
    return { timePoints, nodes, byId };
  }

  function resolveTopLocation(locId, byId) {
    let cur = locId ? byId.get(locId) : null;
    const seen = new Set();
    while (cur?.fields?.parent && byId.has(cur.fields.parent) && !seen.has(cur.fields.parent)) {
      seen.add(cur.id);
      cur = byId.get(cur.fields.parent);
    }
    return cur?.name || cur?.id || locId || 'scene';
  }

  async function planTrailer(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const target_seconds = Math.max(15, Math.min(180, Number(args.target_seconds) || 60));
    let tps = Array.isArray(args.time_points) ? args.time_points : [];
    const { timePoints: saTps, byId } = await hydrateStoryContext(project);
    if (!tps.length && saTps.length) {
      tps = saTps.map(t => ({
        time_point: t.id,
        location: t.location,
        parent_location: resolveTopLocation(t.location, byId),
        action: t.action || t.text || '',
        verbatim: t.text || t.action || '',
        dialogue: t.dialogue || [],
        cast: t.cast || [],
      }));
    }
    const boardDur = target_seconds % 20 === 0 ? 20 : 15;
    const boardCount = Math.max(1, Math.round(target_seconds / boardDur));
    const boards = [];
    if (tps.length >= boardCount * 4) {
      // Group consecutive 4-moment windows, preferring clean scene/location starts across the story arc
      const maxStart = Math.max(0, tps.length - 4);
      const used = new Set();
      for (let i = 0; i < boardCount; i++) {
        const idealIdx = boardCount === 1 ? 0 : Math.min(maxStart, Math.round((i * maxStart) / (boardCount - 1)));
        let startIdx = idealIdx;
        while (startIdx < tps.length && used.has(startIdx)) startIdx++;
        const slice = tps.slice(startIdx, startIdx + 4);
        slice.forEach((_, idx) => used.add(startIdx + idx));
        const ids = slice.map(t => (typeof t === 'string' ? t : t?.time_point ?? t?.id)).filter(Boolean);
        const first = slice[0] && typeof slice[0] === 'object' ? slice[0] : {};
        boards.push({
          id: `board_${String(i + 1).padStart(2, '0')}`,
          order: i + 1,
          duration_sec: boardDur,
          location: first.parent_location || first.location || 'scene',
          time_points: ids,
          beat: first.action || first.verbatim || `Trailer board ${i + 1}`,
        });
      }
    } else {
      const perBoard = Math.max(1, Math.min(4, Math.ceil(Math.max(1, tps.length) / boardCount)));
      for (let i = 0; i < boardCount; i++) {
        const slice = tps.slice(i * perBoard, (i + 1) * perBoard);
        const ids = slice.map(t => (typeof t === 'string' ? t : t?.time_point ?? t?.id)).filter(Boolean);
        const first = slice[0] && typeof slice[0] === 'object' ? slice[0] : {};
        boards.push({
          id: `board_${String(i + 1).padStart(2, '0')}`,
          order: i + 1,
          duration_sec: boardDur,
          location: first.parent_location || first.location || 'scene',
          time_points: ids,
          beat: first.action || first.verbatim || `Trailer board ${i + 1}`,
        });
      }
    }
    const ROLES = ['hook', 'world', 'turn', 'escalation', 'button'];
    const validBoards = boards.filter(b => b.time_points.length > 0);
    const arrangement = validBoards.length > 0
      ? {
          target_seconds,
          picks: validBoards.map((b, idx) => ({
            pick_id: `pick_${idx + 1}`,
            board_index: idx + 1,
            role: idx === 0 ? 'hook' : idx === validBoards.length - 1 ? 'button' : ROLES[Math.min(idx, ROLES.length - 2)],
            time_points: b.time_points,
          })),
        }
      : [];
    await saveTrailerPlan({ project_id: project, workspace_id, target_seconds, spoiler_line: args.spoiler_line, boards });
    return { project_id: project, workspace_id, target_seconds, total_seconds: boardCount * boardDur, board_count: boards.length, boards, arrangement };
  }

  async function generateLocalImage({ prompt, aspect_ratio = '16:9', width = 1280, height = 720 } = {}) {
    const cleanPrompt = String(prompt || 'Cinematic film still, 35mm anamorphic lens').trim().slice(0, 1800);
    const doFetch = typeof providerFetch === 'function' ? providerFetch : fetch;
    try {
      const r = await doFetch('https://api.replicate.com/v1/models/prunaai/p-image/predictions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Prefer: 'wait=60' },
        body: JSON.stringify({ input: { prompt: cleanPrompt, aspect_ratio } }),
      });
      if (r.ok) {
        let pred = await r.json();
        const deadline = Date.now() + 90_000;
        while ((pred.status === 'starting' || pred.status === 'processing') && Date.now() < deadline && pred.id) {
          await new Promise(res => setTimeout(res, 1500));
          const poll = await doFetch(`https://api.replicate.com/v1/predictions/${pred.id}`, { method: 'GET' });
          if (!poll.ok) break;
          pred = await poll.json();
        }
        const outUrl = Array.isArray(pred.output) ? pred.output[0] : typeof pred.output === 'string' ? pred.output : pred.output?.url;
        if (typeof outUrl === 'string' && /^https?:\/\//i.test(outUrl)) {
          const imgRes = await fetch(outUrl, { signal: AbortSignal.timeout(45_000) });
          if (imgRes.ok) {
            const rawBuf = Buffer.from(await imgRes.arrayBuffer());
            const resized = await sharp(rawBuf).resize(width, height, { fit: 'cover' }).png().toBuffer();
            return new Uint8Array(resized);
          }
        }
      }
    } catch { /* fall back to SVG frame */ }
    return fallbackSvgPng(cleanPrompt, width, height);
  }

  async function composeBoardGrid(frameBytesList) {
    const cellW = 960;
    const cellH = 540;
    const composites = [];
    for (let i = 0; i < 4; i++) {
      const src = frameBytesList[i] || frameBytesList[frameBytesList.length - 1] || (await fallbackSvgPng(`Frame ${i + 1}`, cellW, cellH));
      const buf = await sharp(Buffer.from(src)).resize(cellW - 8, cellH - 8, { fit: 'cover' }).png().toBuffer();
      const col = i % 2;
      const row = Math.floor(i / 2);
      composites.push({ input: buf, left: col * cellW + 4, top: row * cellH + 4 });
    }
    const grid = await sharp({
      create: { width: cellW * 2, height: cellH * 2, channels: 4, background: { r: 10, g: 14, b: 23, alpha: 1 } },
    }).composite(composites).png().toBuffer();
    return new Uint8Array(grid);
  }

  async function renderOverlayFrame(frameBytes, { boardTitle = '', caption = '', momentIdx = 0 } = {}) {
    const width = 1280;
    const height = 720;
    const base = await sharp(Buffer.from(frameBytes)).resize(width, height, { fit: 'cover' }).toBuffer();
    const safeTitle = xmlEsc(String(boardTitle || '').slice(0, 70));
    const safeCap = xmlEsc(String(caption || '').slice(0, 115));
    const barSvg = `<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="grad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#000000" stop-opacity="0"/>
          <stop offset="72%" stop-color="#000000" stop-opacity="0.15"/>
          <stop offset="100%" stop-color="#000000" stop-opacity="0.82"/>
        </linearGradient>
      </defs>
      <rect width="100%" height="100%" fill="url(#grad)"/>
      <rect x="0" y="0" width="${width}" height="48" fill="#000000" fill-opacity="0.72"/>
      <rect x="0" y="${height - 48}" width="${width}" height="48" fill="#000000" fill-opacity="0.88"/>
      ${safeTitle ? `<text x="36" y="31" fill="#94a3b8" font-family="sans-serif" font-size="15" font-weight="600" letter-spacing="1.5">${safeTitle.toUpperCase()} · SHOT ${momentIdx + 1}</text>` : ''}
      ${safeCap ? `<text x="640" y="${height - 64}" fill="#f8fafc" font-family="sans-serif" font-size="22" font-weight="500" text-anchor="middle">${safeCap}</text>` : ''}
    </svg>`;
    return sharp(base).composite([{ input: Buffer.from(barSvg), left: 0, top: 0 }]).png().toBuffer();
  }

  async function renderBoardVideoClip({ frameBuffers, captions = [], spokenLine = '', boardTitle = '', durationSec = 15, boardOrder = 1 } = {}) {
    const tmpDir = await mkdtemp(path.join(os.tmpdir(), 'mw-trailer-clip-'));
    try {
      const frames = [];
      for (let i = 0; i < 4; i++) {
        const raw = frameBuffers[i] || frameBuffers[frameBuffers.length - 1] || (await fallbackSvgPng(`Shot ${i + 1}`, 1280, 720));
        const decorated = await renderOverlayFrame(raw, { boardTitle, caption: captions[i] || '', momentIdx: i });
        const fp = path.join(tmpDir, `frame_${i}.png`);
        await writeFile(fp, decorated);
        frames.push(fp);
      }

      // Optional spoken dialogue/narration WAV via Windows SpeechSynthesizer
      const speechWav = path.join(tmpDir, 'speech.wav');
      let hasSpeech = false;
      const cleanSpeech = String(spokenLine || '').replace(/["`\r\n]+/g, ' ').trim().slice(0, 260);
      if (cleanSpeech && process.platform === 'win32') {
        try {
          const psScript = `Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = -1; $s.SetOutputToWaveFile('${speechWav.replace(/'/g, "''")}'); $s.Speak('${cleanSpeech.replace(/'/g, "''")}'); $s.Dispose()`;
          await execFileAsync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', psScript], { timeout: 20_000 });
          const st = await readFile(speechWav).catch(() => null);
          if (st && st.length > 1000) hasSpeech = true;
        } catch { hasSpeech = false; }
      }

      const segDur = Math.max(3, Number((durationSec / 4).toFixed(2)));
      const framesPerSeg = Math.round(segDur * 24);
      const outMp4 = path.join(tmpDir, 'clip.mp4');
      // Subtle cinematic bass chord frequencies per board so the trailer builds tension across boards 1..4
      const rootFreq = [55, 65.41, 73.42, 82.41][(boardOrder - 1) % 4];
      const fifthFreq = Number((rootFreq * 1.5).toFixed(2));
      const octaveFreq = Number((rootFreq * 2).toFixed(2));
      const droneExpr = `0.16*sin(2*PI*${rootFreq}*t)+0.10*sin(2*PI*${fifthFreq}*t)+0.06*sin(2*PI*${octaveFreq}*t)*exp(-0.15*mod(t,3.75))`;

      const vFilter = [
        `[0:v]scale=1440:810,zoompan=z='min(zoom+0.0009,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${framesPerSeg}:s=1280x720:fps=24,format=yuv420p[v0]`,
        `[1:v]scale=1440:810,zoompan=z='1.08-0.0007*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${framesPerSeg}:s=1280x720:fps=24,format=yuv420p[v1]`,
        `[2:v]scale=1440:810,zoompan=z='min(zoom+0.0010,1.12)':x='iw/3-(iw/zoom/3)':y='ih/2-(ih/zoom/2)':d=${framesPerSeg}:s=1280x720:fps=24,format=yuv420p[v2]`,
        `[3:v]scale=1440:810,zoompan=z='min(zoom+0.0008,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${framesPerSeg}:s=1280x720:fps=24,format=yuv420p[v3]`,
        `[v0][v1][v2][v3]concat=n=4:v=1:a=0,fade=t=in:st=0:d=0.4,fade=t=out:st=${Math.max(0.5, durationSec - 0.5)}:d=0.5[vout]`,
      ].join(';');

      const args = [
        '-y',
        '-loop', '1', '-t', String(segDur), '-i', frames[0],
        '-loop', '1', '-t', String(segDur), '-i', frames[1],
        '-loop', '1', '-t', String(segDur), '-i', frames[2],
        '-loop', '1', '-t', String(segDur), '-i', frames[3],
        '-f', 'lavfi', '-t', String(durationSec), '-i', `aevalsrc='${droneExpr}':s=44100:c=stereo`,
      ];
      let fullFilter = vFilter;
      if (hasSpeech) {
        args.push('-i', speechWav);
        fullFilter += `;[4:a]lowpass=f=360,afade=t=in:st=0:d=0.5,afade=t=out:st=${Math.max(0.5, durationSec - 0.6)}:d=0.6[bg];[5:a]adelay=600|600,volume=1.65,apad=whole_dur=${durationSec}[vo];[bg][vo]amix=inputs=2:duration=first:dropout_transition=0[aout]`;
      } else {
        fullFilter += `;[4:a]lowpass=f=360,afade=t=in:st=0:d=0.5,afade=t=out:st=${Math.max(0.5, durationSec - 0.6)}:d=0.6[aout]`;
      }
      args.push(
        '-filter_complex', fullFilter,
        '-map', '[vout]',
        '-map', '[aout]',
        '-c:v', 'libx264',
        '-preset', 'veryfast',
        '-pix_fmt', 'yuv420p',
        '-c:a', 'aac',
        '-b:a', '160k',
        '-shortest',
        '-movflags', '+faststart',
        outMp4,
      );
      await execFileAsync('ffmpeg', args, { timeout: 120_000 });
      return new Uint8Array(await readFile(outMp4));
    } finally {
      await rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  }

  async function resolveBoardsForWorkspace(project, workspace_id) {
    const [savedPlan] = await db.select('local_trailer_plans', { project_id: project, workspace_id }).catch(() => []);
    if (savedPlan && Array.isArray(savedPlan.boards) && savedPlan.boards.length) return savedPlan.boards;
    const planned = await planTrailer({ project_id: project, workspace_id, target_seconds: 60 });
    return planned.boards || [];
  }

  async function requestWaveApproval(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const waveKind = text(args.wave, 60) || 'references';
    const wave_id = 'wave_' + randomBytes(16).toString('hex');
    const { timePoints, nodes, byId } = await hydrateStoryContext(project);
    const tpById = new Map(timePoints.map(t => [t.id, t]));
    const styleNode = nodes.find(n => n.kind === 'media_style');
    const styleLine = styleNode?.fields?.style_line || styleNode?.fields?.description || 'Cinematic 35mm neo-noir dramatic feature film look, natural practical tungsten and neon lighting, rich atmospheric shadows';
    const existingLinks = await db.select('node_media_links', { project_id: project });
    const items = [];

    if (waveKind === 'references' || waveKind === 'cover') {
      const targetNodes = nodes.filter(n => (n.kind === 'characters' || (n.kind === 'locations' && (!n.fields?.parent || n.fields?.room_matters === true))) && !n.fields?.alias_of);
      for (const n of targetNodes) {
        const nodeLinks = existingLinks.filter(l => l.node === n.id);
        const refLink = nodeLinks.find(l => l.role === 'reference' || l.role === 'icon' || l.role === 'sheet');
        let media_id = refLink?.media_id ?? null;
        if (!media_id) {
          const desc = [n.name, n.fields?.appearance, n.fields?.description, n.fields?.architecture, styleLine].filter(Boolean).join('. ');
          const prompt = n.kind === 'locations'
            ? `Cinematic wide architectural location reference sheet: ${desc}. No text or watermarks.`
            : `Cinematic character turnaround reference portrait: ${desc}. Expressive lighting, 35mm film grain.`;
          const png = await generateLocalImage({ prompt, aspect_ratio: '16:9', width: 1280, height: 720 });
          const saved = await store({
            project_id: project,
            kind: n.kind === 'locations' ? 'locations' : 'cast',
            filename: `${n.id}_sheet.png`,
            mime_type: 'image/png',
            bytes: png,
            idempotency_key: `ref_${project}_${n.id}`,
          });
          media_id = saved.media_id;
          await recordLink({ project, node: n.id, media_id, role: 'reference', workspace_id, rebase: true });
        }
        const slot = n.kind === 'characters' ? 'cast_turnaround_front' : (n.fields?.parent ? null : 'location_final');
        await recordLink({ project, node: n.id, media_id, role: 'sheet', slot, workspace_id });
        items.push({ key: `${n.id}:${slot}`, item: `${n.id}:${slot}`, node: n.id, label: n.name || n.id, role: 'sheet', media_id, status: 'complete', credits: 0 });
      }
    } else if (waveKind === 'storyboards' || waveKind === 'rebuild') {
      const boards = await resolveBoardsForWorkspace(project, workspace_id);
      for (const b of boards) {
        const frameBuffers = [];
        for (const [idx, tpId] of (b.time_points || []).slice(0, 4).entries()) {
          const tp = tpById.get(tpId) || {};
          const locNode = tp.location ? byId.get(tp.location) : null;
          const parentLocNode = locNode?.fields?.parent ? byId.get(locNode.fields.parent) : null;
          const locDesc = [parentLocNode?.name, locNode?.name, locNode?.fields?.description, parentLocNode?.fields?.description].filter(Boolean).join(' — ');
          const castDesc = (tp.cast || []).map(cid => byId.get(cid)).filter(Boolean).map(c => `${c.name} (${c.fields?.appearance || c.fields?.description || 'lead character'})`).join('; ');
          const actionDesc = tp.action || tp.text || b.beat || `Scene moment ${idx + 1}`;
          const prompt = `16:9 cinematic movie trailer frame (${styleLine}). Setting: ${locDesc || b.location}. Characters in shot: ${castDesc || 'cinematic staging'}. Action: ${actionDesc}. Photorealistic 35mm anamorphic film still, dramatic lighting, zero text overlay.`;
          const png = await generateLocalImage({ prompt, aspect_ratio: '16:9', width: 1280, height: 720 });
          frameBuffers.push(png);
          const savedFrame = await store({
            project_id: project,
            kind: 'storyboard',
            filename: `${b.id}_${tpId}.png`,
            mime_type: 'image/png',
            bytes: png,
            idempotency_key: `frame_${project}_${workspace_id}_${b.id}_${tpId}`,
          });
          await recordLink({ project, node: tpId, media_id: savedFrame.media_id, role: 'frame', time_point: tpId, workspace_id, label: `${b.id}:${tpId}` });
          items.push({ key: `${b.id}:${tpId}`, item: `${b.id}:${tpId}`, board: b.id, time_point: tpId, label: `${b.id} · ${tpId}`, role: 'frame', media_id: savedFrame.media_id, status: 'complete', credits: 0 });
        }
        if (frameBuffers.length) {
          const gridPng = await composeBoardGrid(frameBuffers);
          const savedGrid = await store({
            project_id: project,
            kind: 'storyboard',
            filename: `${b.id}_board.png`,
            mime_type: 'image/png',
            bytes: gridPng,
            idempotency_key: `board_${project}_${workspace_id}_${b.id}`,
          });
          const anchorTp = b.time_points?.[0] || null;
          if (anchorTp) {
            await recordLink({ project, node: anchorTp, media_id: savedGrid.media_id, role: 'board', time_point: anchorTp, workspace_id, label: b.id });
          }
          items.push({ key: `${b.id}:board`, item: `${b.id}:board`, board: b.id, time_point: anchorTp, label: `${b.id} (2x2 Director Grid)`, role: 'board', media_id: savedGrid.media_id, status: 'complete', credits: 0 });
        }
      }
    } else if (waveKind === 'output') {
      const boards = await resolveBoardsForWorkspace(project, workspace_id);
      const allLinks = await db.select('node_media_links', { project_id: project });
      for (const b of boards) {
        const frameBuffers = [];
        const captions = [];
        const spokenParts = [];
        for (const tpId of (b.time_points || []).slice(0, 4)) {
          const tp = tpById.get(tpId) || {};
          const frameLink = allLinks.filter(l => l.node === tpId && l.role === 'frame').at(-1);
          let bytes = frameLink ? await storage.download(keyOf(project, frameLink.media_id)).catch(() => null) : null;
          if (!bytes?.length) {
            const prompt = `16:9 cinematic movie trailer shot (${styleLine}). ${tp.action || tp.text || b.beat}`;
            bytes = await generateLocalImage({ prompt, aspect_ratio: '16:9', width: 1280, height: 720 });
          }
          frameBuffers.push(bytes);
          const dlg = Array.isArray(tp.dialogue) && tp.dialogue.length
            ? tp.dialogue.map(d => `${d.speaker ? d.speaker + ': ' : ''}"${d.line}"`).join(' ')
            : '';
          if (dlg) spokenParts.push(tp.dialogue.map(d => d.line).filter(Boolean).join('. '));
          captions.push(dlg || tp.action || tp.text || b.beat || '');
        }
        const locNode = b.location && byId.has(b.location) ? byId.get(b.location) : null;
        const boardTitle = `${b.id.replace('_', ' ')} · ${locNode?.name || b.location || 'Scene'}`;
        const spokenLine = spokenParts.join(' ') || b.beat || '';
        const mp4Bytes = await renderBoardVideoClip({
          frameBuffers,
          captions,
          spokenLine,
          boardTitle,
          durationSec: Number(b.duration_sec) || 15,
          boardOrder: Number(b.order) || 1,
        });
        const savedClip = await store({
          project_id: project,
          kind: 'video',
          filename: `${b.id}_clip.mp4`,
          mime_type: 'video/mp4',
          width: 1280,
          height: 720,
          duration_ms: (Number(b.duration_sec) || 15) * 1000,
          bytes: mp4Bytes,
          idempotency_key: `clip_${project}_${workspace_id}_${b.id}_${wave_id}`,
        });
        const anchorTp = b.time_points?.[0] || null;
        if (anchorTp) {
          await recordLink({ project, node: anchorTp, media_id: savedClip.media_id, role: 'clip', time_point: anchorTp, workspace_id, label: b.id });
        }
        items.push({
          key: `${b.id}:clip`,
          item: `${b.id}:clip`,
          board: b.id,
          time_point: anchorTp,
          label: `${b.id} (${b.duration_sec || 15}s trailer clip)`,
          role: 'clip',
          media_id: savedClip.media_id,
          url: `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(savedClip.media_id)}`,
          status: 'complete',
          credits: 0,
        });
      }
    }

    const manifest_hash = createHash('sha256').update(JSON.stringify({ project, workspace_id, waveKind, items: items.map(i => i.media_id) })).digest('hex');
    const waveRow = {
      wave_id,
      project_id: project,
      workspace_id,
      wave: waveKind,
      title: `Local ${waveKind} wave`,
      state: 'complete',
      status: 'complete',
      estimate_credits: 0,
      manifest_hash,
      version: 1,
      items,
      created_at: new Date().toISOString(),
    };
    await db.upsert('local_waves', waveRow, ['project_id', 'wave_id']);
    emit(`wave_${waveKind}_complete`);
    return {
      wave_id,
      project_id: project,
      workspace_id,
      wave: waveKind,
      title: waveRow.title,
      state: 'complete',
      status: 'complete',
      estimate_credits: 0,
      items,
      result: { completed: items.length, items },
    };
  }

  async function readWave(args = {}) {
    const project = projectOf(args);
    const wave_id = text(args.wave_id, 100);
    const rows = await db.select('local_waves', { project_id: project, ...(wave_id ? { wave_id } : {}) });
    const row = rows.at(-1);
    if (!row) return { project_id: project, wave_id, state: 'not_found', status: 'not_found', items: [] };
    return row;
  }

  async function prepareWaveItem(args = {}) {
    const project = projectOf(args);
    return { project_id: project, wave_id: args.wave_id ?? null, item: args.item ?? null, status: 'ready', prepared: true };
  }

  async function reviewResults(args = {}) {
    const row = await readWave(args);
    return {
      project_id: row.project_id,
      workspace_id: row.workspace_id,
      wave_id: row.wave_id,
      wave: row.wave,
      state: row.state,
      status: row.status,
      total: Array.isArray(row.items) ? row.items.length : 0,
      items: row.items || [],
    };
  }

  async function approveStoryboard(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const board = text(args.board ?? args.storyboard_id, 100) || 'board_01';
    await db.upsert('local_storyboard_approvals', { project_id: project, workspace_id, board, approved: true, updated_at: new Date().toISOString() }, ['project_id', 'workspace_id', 'board']);
    emit('approved_storyboard');
    return { project_id: project, workspace_id, board, approved: true };
  }

  async function submitReview(args = {}) {
    const project = projectOf(args);
    const row = await readWave(args);
    const decisions = Array.isArray(args.decisions) ? args.decisions : [];
    const workspace_id = row?.workspace_id || text(args.workspace_id, 200) || 'workspace_trailer';
    const boards = await resolveBoardsForWorkspace(project, workspace_id);
    for (const b of boards) {
      await approveStoryboard({ project_id: project, workspace_id, board: b.id });
    }
    return {
      project_id: project,
      workspace_id,
      wave_id: args.wave_id,
      status: 'reviewed',
      kept: decisions.filter(d => d.decision === 'keep').length || (row?.items?.length ?? 0),
      redone: 0,
      storyboard_approved: true,
      approved_boards: boards.map(b => b.id),
    };
  }

  async function composeDirectorBoard(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    const boardId = text(args.board, 100) || 'board_01';
    const boards = await resolveBoardsForWorkspace(project, workspace_id);
    const board = boards.find(b => b.id === boardId) || boards[0];
    if (!board) throw fail('board_not_found', 404);
    const allLinks = await db.select('node_media_links', { project_id: project });
    const frameBuffers = [];
    for (const tpId of (board.time_points || []).slice(0, 4)) {
      const link = allLinks.filter(l => l.node === tpId && l.role === 'frame').at(-1);
      const bytes = link ? await storage.download(keyOf(project, link.media_id)).catch(() => null) : null;
      if (bytes?.length) frameBuffers.push(bytes);
    }
    const gridPng = await composeBoardGrid(frameBuffers);
    const saved = await store({
      project_id: project,
      kind: 'storyboard',
      filename: `${board.id}_board.png`,
      mime_type: 'image/png',
      bytes: gridPng,
    });
    const anchorTp = board.time_points?.[0] || null;
    if (anchorTp) {
      await recordLink({ project, node: anchorTp, media_id: saved.media_id, role: 'board', time_point: anchorTp, workspace_id, label: board.id });
    }
    return { project_id: project, workspace_id, board: board.id, media_id: saved.media_id, status: 'ready' };
  }

  async function setMasterAudio(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_default';
    const media_id = text(args.media_id, 100);
    if (!media_id || !MEDIA_ID.test(media_id)) throw fail('bad_media');
    await db.upsert('local_workspace_audio', {
      project_id: project,
      workspace_id,
      media_id,
      duration_sec: Number(args.duration_sec) || null,
      updated_at: new Date().toISOString(),
    }, ['project_id', 'workspace_id']);
    return { project_id: project, workspace_id, a1: media_id, status: 'ready' };
  }

  async function startAssembly(args = {}) {
    const project = projectOf(args);
    const workspace_id = text(args.workspace_id, 200) || 'workspace_trailer';
    let allLinks = await db.select('node_media_links', { project_id: project });
    let clipLinks = allLinks.filter(l => l.role === 'clip' && (!l.workspace_id || l.workspace_id === workspace_id));
    if (!clipLinks.length) {
      await requestWaveApproval({ project_id: project, workspace_id, wave: 'output' });
      allLinks = await db.select('node_media_links', { project_id: project });
      clipLinks = allLinks.filter(l => l.role === 'clip' && (!l.workspace_id || l.workspace_id === workspace_id));
    }
    const boards = await resolveBoardsForWorkspace(project, workspace_id);
    const orderedMediaIds = [];
    for (const b of boards) {
      const anchorTp = b.time_points?.[0];
      const match = clipLinks.filter(l => l.label === b.id || (anchorTp && l.node === anchorTp)).at(-1);
      if (match && !orderedMediaIds.includes(match.media_id)) orderedMediaIds.push(match.media_id);
    }
    for (const l of clipLinks) {
      if (!orderedMediaIds.includes(l.media_id)) orderedMediaIds.push(l.media_id);
    }
    if (!orderedMediaIds.length) throw fail('no_clips_for_assembly', 409);

    const tmpDir = await mkdtemp(path.join(os.tmpdir(), 'mw-trailer-assemble-'));
    try {
      const clipFiles = [];
      for (const [idx, mid] of orderedMediaIds.entries()) {
        const bytes = await storage.download(keyOf(project, mid));
        if (!bytes?.length) continue;
        const p = path.join(tmpDir, `part_${idx}.mp4`);
        await writeFile(p, bytes);
        clipFiles.push(p);
      }
      if (!clipFiles.length) throw fail('clip_bytes_missing', 409);
      const listPath = path.join(tmpDir, 'concat.txt');
      await writeFile(listPath, clipFiles.map(f => `file '${f.replace(/'/g, "'\\''")}'`).join('\n'), 'utf8');
      const outMp4 = path.join(tmpDir, 'trailer_master.mp4');
      await execFileAsync('ffmpeg', [
        '-y', '-f', 'concat', '-safe', '0', '-i', listPath,
        '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
        outMp4,
      ], { timeout: 120_000 });
      const masterBytes = new Uint8Array(await readFile(outMp4));
      const totalSec = boards.reduce((acc, b) => acc + (Number(b.duration_sec) || 15), 0) || clipFiles.length * 15;
      const saved = await store({
        project_id: project,
        kind: 'exports',
        filename: `${workspace_id}_trailer_master.mp4`,
        mime_type: 'video/mp4',
        width: 1280,
        height: 720,
        duration_ms: totalSec * 1000,
        bytes: masterBytes,
        idempotency_key: text(args.idempotency_key, 200) || `assembly_${project}_${workspace_id}_${createHash('sha1').update(orderedMediaIds.join(',')).digest('hex').slice(0, 12)}`,
      });
      await recordLink({ project, node: workspace_id, media_id: saved.media_id, role: 'assembly', workspace_id, label: 'Master Trailer' });
      const url = `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(saved.media_id)}`;
      emit('assembled_trailer');
      return {
        project_id: project,
        workspace_id,
        status: 'ready',
        media_id: saved.media_id,
        clip_count: clipFiles.length,
        duration_sec: totalSec,
        url,
        delivery_url: url,
      };
    } finally {
      await rm(tmpDir, { recursive: true, force: true }).catch(() => {});
    }
  }

  return {
    saveMedia,
    linkNodeMedia,
    deleteProjectMedia,
    saveTrailerPlan,
    setWorkspaceCorrections,
    planTrailer,
    requestWaveApproval,
    readWave,
    prepareWaveItem,
    reviewResults,
    submitReview,
    approveStoryboard,
    composeDirectorBoard,
    setMasterAudio,
    startAssembly,
    readMedia,
    asMcpClient,
  };
}
