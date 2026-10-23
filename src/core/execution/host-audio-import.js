import { createHash } from 'node:crypto';
import http from 'node:http';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { z } from 'zod';
import { projectId, workspaceId } from '../ids.js';
import { hostFile, hostFileOriginAllowed } from './host-style-import.js';
import { download, vetOutputUrl, verifyOutput, extensionOf, MAX_OUTPUT_BYTES } from './provider-output.js';

const exec = promisify(execFile);
const fail = (message, status = 400) => Object.assign(Error(message), { status });
const hash = text => createHash('sha256').update(text).digest('hex');
const normalizeType = value => ({ 'audio/mp3': 'audio/mpeg', 'audio/x-wav': 'audio/wav' })[value] || value;
const mime = value => normalizeType(String(value || '').split(';')[0].trim().toLowerCase());
export const importAudioInput = z.object({ project_id: projectId, workspace_id: workspaceId, file: hostFile,
  idempotency_key: z.string().min(8).max(100) }).strict();

// Probe local verified bytes, never a remote URL. Bound both subprocesses and their output.
// A recognizable header alone is insufficient: decode the full track before storing it.
export async function inspectAudio(bytes, type, env = process.env) {
  const dir = await mkdtemp(join(tmpdir(), 'mw-audio-'));
  try {
    const path = join(dir, 'source.' + extensionOf(type));
    await writeFile(path, bytes);
    const { stdout } = await exec(env.FFPROBE_PATH || 'ffprobe', ['-v', 'error', '-show_format', '-show_streams', '-of', 'json', path],
      { timeout: 15000, maxBuffer: 65536, killSignal: 'SIGKILL' });
    const info = JSON.parse(stdout), duration = Number(info.format?.duration);
    if (!info.streams?.some(s => s.codec_type === 'audio') || info.streams.some(s => s.codec_type !== 'audio' && !s.disposition?.attached_pic)
      || !Number.isFinite(duration) || duration <= 0 || duration > 7200) throw fail('invalid_audio');
    await exec(env.FFMPEG_PATH || 'ffmpeg', ['-v', 'error', '-xerror', '-nostdin', '-i', path, '-map', '0:a:0', '-f', 'null', '-'],
      { timeout: 15000, maxBuffer: 65536, killSignal: 'SIGKILL' });
    return { duration_ms: Math.round(duration * 1000) };
  } catch (error) { throw fail(error.code === 'ENOENT' ? 'audio_inspection_unavailable' : 'invalid_audio', error.code === 'ENOENT' ? 503 : 400); }
  finally { await rm(dir, { recursive: true, force: true }); }
}

export async function fetchHostAudio(file, { lookup, request, downloadImpl = download, inspect = inspectAudio } = {}) {
  let url;
  try { url = new URL(file.download_url); } catch { throw fail('audio_file_origin_not_allowed'); }
  if (!hostFileOriginAllowed(url.hostname)) throw fail('audio_file_origin_not_allowed');
  let timer, vetted, fetched;
  try {
    vetted = await Promise.race([vetOutputUrl(file.download_url, { hosts: [url.hostname], lookup }),
      new Promise((_, reject) => { timer = setTimeout(() => reject(fail('audio_file_download_failed', 502)), 2000); })]);
    fetched = await downloadImpl(vetted, { request, maxBytes: MAX_OUTPUT_BYTES, timeoutMs: 8000 });
  } catch { throw fail('audio_file_download_failed', 502); }
  finally { clearTimeout(timer); }
  let verified;
  try { verified = verifyOutput(fetched.bytes, fetched.contentType, 'audio'); } catch { throw fail('invalid_audio'); }
  for (const declared of [file.mime_type, fetched.contentType]) {
    const type = mime(declared);
    if (type && type !== 'application/octet-stream' && type !== verified.mime) throw fail('audio_file_type_mismatch');
  }
  return { bytes: fetched.bytes, ...verified, ...await inspect(fetched.bytes, verified.mime) };
}

// Local mode only: the person's song lives in the local engine's project folder, not on an OpenAI file host. The only URL
// accepted is the engine's own source-file route on 127.0.0.1 at the one engine port this app was created with.
// Same bounded download, then the SAME verifyOutput + inspectAudio as the cloud path. No redirects, no other host/port/path.
export function localAudioUrl(text, port) {
  let url;
  try { url = new URL(text); } catch { return null; }
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || url.port !== String(port) || url.username || url.password) return null;
  const m = /^\/api\/projects\/[A-Za-z0-9_-]+\/file\/source\/([^/]+)$/.exec(url.pathname);
  if (!m) return null;
  let name; try { name = decodeURIComponent(m[1]); } catch { return null; }
  return /[\\/]|^\.\.?$/.test(name) ? null : url;
}
export function localAudioFetcher(port, { inspect = inspectAudio, timeoutMs = 15000, maxBytes = MAX_OUTPUT_BYTES } = {}) {
  return async function fetchLocalAudio(file) {
    const url = localAudioUrl(file.download_url, port);
    if (!url) throw fail('audio_file_origin_not_allowed');
    let fetched;
    try {
      fetched = await new Promise((resolve, reject) => {
        let settled = false;
        const done = (error, value) => { if (settled) return; settled = true; clearTimeout(timer); error ? reject(error) : resolve(value); };
        const req = http.request(url, { method: 'GET', agent: false, headers: { accept: 'audio/*' } }, res => {
          if (res.statusCode !== 200) { res.resume(); return done(fail('audio_file_download_failed', 502)); }
          const declared = Number(res.headers['content-length']);
          if (Number.isFinite(declared) && declared > maxBytes) { res.destroy(); return done(fail('audio_file_download_failed', 502)); }
          const chunks = []; let size = 0;
          res.on('data', chunk => { size += chunk.length; if (size > maxBytes) { res.destroy(); return done(fail('audio_file_download_failed', 502)); } chunks.push(chunk); });
          res.on('end', () => done(null, { bytes: Buffer.concat(chunks), contentType: res.headers['content-type'] || null }));
          res.on('error', () => done(fail('audio_file_download_failed', 502)));
        });
        const timer = setTimeout(() => { req.destroy(); done(fail('audio_file_download_failed', 502)); }, timeoutMs);
        req.on('error', () => done(fail('audio_file_download_failed', 502)));
        req.end();
      });
    } catch { throw fail('audio_file_download_failed', 502); }
    let verified;
    try { verified = verifyOutput(fetched.bytes, fetched.contentType, 'audio'); } catch { throw fail('invalid_audio'); }
    for (const declared of [file.mime_type]) {
      const type = mime(declared);
      if (type && type !== 'application/octet-stream' && type !== verified.mime) throw fail('audio_file_type_mismatch');
    }
    return { bytes: fetched.bytes, ...verified, ...await inspect(fetched.bytes, verified.mime) };
  };
}

export async function importAudio(ctx, input) {
  const p = importAudioInput.parse(input);
  await ctx.storyAtom.requiredMedia(ctx.owner, p.project_id, p.workspace_id);
  const file = await (ctx.fetchHostAudio || fetchHostAudio)(p.file);
  const key = hash(JSON.stringify([ctx.owner, p.project_id, p.workspace_id, p.idempotency_key]));
  const metadata = { kind: 'morpheus.host_audio/v1', workspace_id: p.workspace_id, source: 'host_file',
    source_sha256: file.sha256, duration_ms: file.duration_ms };
  const slot = await ctx.repo.media(ctx.owner, 'reserve_media_upload', { project_id: p.project_id,
    idempotency_key: 'audio-import-reserve-' + key, filename: 'recording.' + extensionOf(file.mime),
    mime_type: file.mime, size: file.size, metadata });
  let media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: slot.media_id });
  if (media.status === 'pending') {
    await ctx.repo.store(media.object_path, file.bytes, file.mime);
    await ctx.repo.media(ctx.owner, 'finalize_media_upload', { project_id: p.project_id, media_id: slot.media_id,
      idempotency_key: 'audio-import-finalize-' + key, sha256: file.sha256, duration_ms: file.duration_ms });
    media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id: p.project_id, media_id: slot.media_id });
  }
  if (media.status !== 'ready' || media.variant !== 'clean' || media.sha256 !== file.sha256) throw fail('audio_import_not_ready', 409);
  return { data: { project_id: p.project_id, workspace_id: p.workspace_id, media_id: media.media_id,
    status: 'ready', mime_type: media.mime_type, duration_sec: file.duration_ms / 1000, sha256: file.sha256,
    linked: false, paid: false, next_action: { kind: 'set_master_audio', tool: 'set_master_audio', arguments: {
      project_id: p.project_id, workspace_id: p.workspace_id, media_id: media.media_id, duration_sec: file.duration_ms / 1000,
      idempotency_key: 'audio-import-a1-' + key } } },
    summary: 'Stored and decoded the recording. Set it as A1; supply tempo and meter only when known. No paid job ran.' };
}
export const audioImportTool = { name: 'import_audio', title: 'Import recording', bucket: 'media_drive',
  scope: ['projects:write', 'media:write'], mutation: true, openWorld: true, render: 'json',
  fileParams: ['file'], input: importAudioInput, run: importAudio,
  description: 'Import an attached MP3, WAV or OGG recording through the host file upload interface. Verifies and fully decodes bounded audio, measures duration and stores a private ready media item. Does not infer lyrics, tempo or meter, set A1 automatically, approve spending or run a provider.' };
