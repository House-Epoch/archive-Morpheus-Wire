// Studio editor render runner. Spawns FFmpeg/ffprobe (no shell), tracks jobs.
//   runFfmpeg({ args, duration, onProgress, signal, bin }) -> Promise<void>   progress from -progress pipe:1
//   probe(file, { bin }) -> { duration, width, height, has_video, has_audio, kind }   kind: video|audio|image
//   createQueue({ concurrency }) -> { enqueue(owner, task), get(id, owner), list(owner), settled(id) }
//   renderTimeline({ timeline, files, quality, fontFile, out, workDir, onProgress, signal }) -> probe(out)
//   defaultFontFile() -> first font file that exists, or null
// Job view: { id: 'job_<16 hex>', status: queued|running|done|failed, progress 0..1, position (queued only), error, render }.
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, rename, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { buildRender, ffmpegArgs } from './filtergraph.mjs';

const fail = (status, message) => Object.assign(new Error(message), { status });
const MAX_JOBS = 200;
/** Finished and failed jobs stay readable this long, so a page that reloads after a restart or a slow poll still sees the real outcome. */
const JOB_KEEP_MS = 10 * 60 * 1000;
const STDERR_TAIL = 4096;
// No advance in FFmpeg's reported output time for this long means the render is stuck (FFMPEG_STALL_MS overrides).
export const FFMPEG_STALL_MS = Math.max(1000, Number(process.env.FFMPEG_STALL_MS) || 90000);

export function runFfmpeg({ args, duration, onProgress, signal, bin = process.env.FFMPEG_BIN || 'ffmpeg', stallMs = FFMPEG_STALL_MS }) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(fail(499, 'render_canceled'));
    let child;
    try {
      child = spawn(bin, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
    } catch (e) {
      return reject(fail(500, 'render_failed: ' + e.message));
    }
    let tail = '';
    let buf = '';
    let settled = false;
    let lastOut = -1, lastMove = Date.now();
    const watchdog = setInterval(() => {
      if (Date.now() - lastMove < stallMs) return;
      try { child.kill('SIGKILL'); } catch {}
      done(reject, fail(500, 'render_stalled: no progress for ' + Math.round(stallMs / 1000) + ' s'));
    }, Math.min(5000, stallMs));
    watchdog.unref?.();
    const done = (fn, v) => { if (settled) return; settled = true; clearInterval(watchdog); signal?.removeEventListener('abort', onAbort); fn(v); };
    const onAbort = () => { child.kill(); done(reject, fail(499, 'render_canceled')); };
    signal?.addEventListener('abort', onAbort, { once: true });
    child.stderr.on('data', d => { tail = (tail + d.toString()).slice(-STDERR_TAIL); });
    child.stdout.on('data', d => {
      buf += d.toString();
      const lines = buf.split(/\r?\n/);
      buf = lines.pop();
      for (const line of lines) {
        const m = /^out_time_(?:us|ms)=(-?\d+)/.exec(line);
        if (!m) continue;
        const t = Number(m[1]) / 1e6;
        if (t > lastOut) { lastOut = t; lastMove = Date.now(); }
        if (!onProgress || !(duration > 0)) continue;
        if (t >= 0) onProgress(Math.min(0.99, t / duration));
      }
    });
    child.on('error', e => done(reject, fail(500, 'render_failed: ' + e.message)));
    child.on('close', code => {
      if (code === 0) done(resolve);
      else done(reject, fail(500, 'render_failed: ' + tail.trim()));
    });
  });
}

function execCapture(bin, args) {
  return new Promise((resolve, reject) => {
    let child;
    try { child = spawn(bin, args, { stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true }); } catch (e) { return reject(e); }
    let out = '';
    let err = '';
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { err = (err + d).slice(-STDERR_TAIL); });
    child.on('error', reject);
    child.on('close', code => (code === 0 ? resolve(out) : reject(new Error(err.trim() || `exit ${code}`))));
  });
}

const IMAGE_CODECS = new Set(['png', 'mjpeg', 'webp', 'bmp', 'tiff', 'jpeg2000', 'jpegls', 'apng']);
const IMAGE_FORMATS = /image2|_pipe|webp|tiff|bmp/;

export async function probe(file, { bin = process.env.FFPROBE_BIN || 'ffprobe' } = {}) {
  let json;
  try {
    json = JSON.parse(await execCapture(bin, ['-v', 'error', '-print_format', 'json', '-show_streams', '-show_format', file]));
  } catch (e) {
    throw fail(400, 'probe_failed: ' + e.message);
  }
  const streams = json.streams || [];
  const v = streams.find(s => s.codec_type === 'video' && !s.disposition?.attached_pic);
  const a = streams.find(s => s.codec_type === 'audio');
  const formatName = json.format?.format_name || '';
  const image = !!v && !a && IMAGE_CODECS.has(v.codec_name) && IMAGE_FORMATS.test(formatName);
  const kind = image ? 'image' : v ? 'video' : a ? 'audio' : 'unknown';
  const duration = image ? 0 : Number(json.format?.duration) || Number(v?.duration) || Number(a?.duration) || 0;
  return {
    duration, width: v?.width || 0, height: v?.height || 0,
    has_video: !!v, has_audio: !!a, kind,
  };
}

export function createQueue({ concurrency = 1, keepMs = JOB_KEEP_MS, now = Date.now } = {}) {
  const jobs = new Map(); // id -> record (insertion order = age)
  const waiting = [];
  let running = 0;

  const view = job => {
    const v = { id: job.id, status: job.status, progress: job.progress };
    if (job.status === 'queued') v.position = waiting.indexOf(job) + 1;
    if (job.error) v.error = job.error;
    if (job.render) v.render = job.render;
    return v;
  };
  const finished = job => job.status === 'done' || job.status === 'failed';
  const prune = () => {
    // Reading a job never removes it. Finished jobs expire after keepMs; the cap drops the oldest finished first.
    const t = now();
    for (const [id, job] of jobs) if (finished(job) && job.finishedAt && t - job.finishedAt > keepMs) jobs.delete(id);
    if (jobs.size <= MAX_JOBS) return;
    for (const [id, job] of jobs) {
      if (jobs.size <= MAX_JOBS) break;
      if (finished(job)) jobs.delete(id);
    }
  };
  const pump = () => {
    while (running < concurrency && waiting.length) {
      const job = waiting.shift();
      running++;
      job.status = 'running';
      (async () => {
        try {
          const result = await job.task(p => { if (typeof p === 'number' && Number.isFinite(p)) job.progress = Math.max(job.progress, Math.min(1, Math.max(0, p))); });
          job.render = result;
          job.progress = 1;
          job.status = 'done';
        } catch (e) {
          job.error = String(e?.message || 'render_failed').split('\n')[0].slice(0, 2000);
          job.status = 'failed';
        } finally {
          running--;
          job.finishedAt = now();
          job.finish(view(job));
          prune();
          pump();
        }
      })();
    }
  };

  return {
    enqueue(owner, task) {
      const job = { id: 'job_' + randomBytes(8).toString('hex'), owner, status: 'queued', progress: 0, error: null, render: null, task };
      job.settledPromise = new Promise(r => { job.finish = r; });
      jobs.set(job.id, job);
      waiting.push(job);
      pump();
      prune();
      return view(job);
    },
    get(id, owner) {
      prune();
      const job = jobs.get(id);
      return job && job.owner === owner ? view(job) : null;
    },
    list(owner) {
      return [...jobs.values()].filter(j => j.owner === owner).reverse().map(view);
    },
    /** Resolves with the final view once the job is done or failed (null for unknown ids). */
    settled(id) {
      return jobs.get(id)?.settledPromise ?? Promise.resolve(null);
    },
  };
}

export async function renderTimeline({ timeline, files, quality = 'final', fontFile, out, workDir, onProgress, signal }) {
  const part = out + '.part.mp4';
  const build = buildRender(timeline, files, { quality, fontFile, out: part });
  await mkdir(workDir, { recursive: true });
  await mkdir(path.dirname(out), { recursive: true });
  const script = path.join(workDir, `filter-${randomBytes(6).toString('hex')}.txt`);
  await writeFile(script, build.filter, 'utf8');
  try {
    await runFfmpeg({ args: ffmpegArgs(build, script), duration: build.duration, onProgress, signal });
    await rename(part, out);
  } catch (e) {
    await unlink(part).catch(() => {});
    throw e;
  } finally {
    await unlink(script).catch(() => {});
  }
  onProgress?.(1);
  return probe(out);
}

export function defaultFontFile() {
  const candidates = [
    process.env.STUDIO_EDITOR_FONT,
    'C:/Windows/Fonts/arial.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/dejavu/DejaVuSans.ttf',
    '/System/Library/Fonts/Supplemental/Arial.ttf',
  ];
  return candidates.find(f => f && existsSync(f)) || null;
}
