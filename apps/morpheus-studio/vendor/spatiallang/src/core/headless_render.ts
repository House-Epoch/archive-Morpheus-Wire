import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { randomBytes, timingSafeEqual } from 'node:crypto';

/** True when `token` is the live one-time token of render job `job` in this world */
export function renderTokenValid(worldDir: string, job: string, token: string): boolean {
  if (!/^[\w-]+$/.test(job) || !/^[0-9a-f]{32}$/.test(token)) return false;
  const file = path.join(shotsDir(worldDir), '.jobs', `${job}.token`);
  if (!fs.existsSync(file)) return false;
  const want = Buffer.from(fs.readFileSync(file, 'utf8').trim());
  const got = Buffer.from(token);
  return want.length === got.length && timingSafeEqual(want, got);
}
import { listWorlds, readWorldsConfig, resolveWorldDir } from './worlds.js';

/**
 * Real renders, headless: opens the studio's own 3D viewport in a headless Chromium (Chrome or
 * Edge) and has it render the shots, so every PNG is exactly what the studio shows. The page
 * writes the files through the dev server; this waits for its job receipt.
 *
 * Targets
 *   rigs              every camera rig in the scope (keys + in-betweens + trajectory.json)
 *   rig:<id>          one camera rig
 *   subject:<id>      ten views around an actor or prop (front, sides, back, overhead, close-up)
 */
export interface HeadlessRenderRequest {
  /** Repo root holding worlds.json (defaults to SPX_PROJECT_DIR or cwd) */
  root?: string;
  /** World id; omitted = the world whose directory is `worldDir`, else the current world */
  world?: string;
  worldDir?: string;
  target: string;
  scope?: string;
  scene?: string;
  /** Scene time for subject renders */
  t?: number;
  width?: number;
  height?: number;
  /** In-between frames rendered between each pair of rig keys */
  between?: number;
  /** Subset of subject view names */
  views?: string[];
  /** Video frame rate (target `video`) */
  fps?: number;
  /** Render one frame at each of these scene times, with no video */
  times?: number[];
  /** Studio dev server (defaults to SPATIAL_URL or http://localhost:3000) */
  url?: string;
  timeoutMs?: number;
}

export interface RenderedFolder {
  folder: string;
  dir: string;
  files: string[];
  contactSheet?: string;
  manifest: string;
  /** Encoded MP4 (target `video`) */
  video?: string;
}

export interface HeadlessRenderResult {
  job: string;
  world: string;
  outputDir: string;
  folders: RenderedFolder[];
}

const BROWSERS: Record<string, string[]> = {
  win32: [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  ],
  darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge', '/Applications/Chromium.app/Contents/MacOS/Chromium'],
  linux: ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser', '/usr/bin/microsoft-edge'],
};

/** A Chromium-family browser to render with (SPATIAL_BROWSER overrides) */
export function findBrowser(): string {
  const override = process.env.SPATIAL_BROWSER;
  if (override) {
    if (!fs.existsSync(override)) throw new Error(`SPATIAL_BROWSER points at a missing file: ${override}`);
    return override;
  }
  const hit = (BROWSERS[process.platform] ?? BROWSERS.linux).find((p) => fs.existsSync(p));
  if (!hit) throw new Error('No Chrome, Edge or Chromium found for headless rendering. Install one or set SPATIAL_BROWSER to its executable.');
  return hit;
}

function resolveRenderTargetWorld(root: string, req: HeadlessRenderRequest): { world: string; worldDir: string } {
  if (req.worldDir) {
    const want = path.resolve(req.worldDir);
    const worlds = listWorlds(root);
    const w = worlds.find((x) => path.resolve(root, x.dir) === want);
    if (w) return { world: w.id, worldDir: want };
    const cfg = readWorldsConfig(root);
    const cfgHit = Object.entries(cfg.worlds).find(([, entry]) => path.resolve(root, entry.dir) === want);
    if (cfgHit) return { world: cfgHit[0], worldDir: want };
    const parentName = path.basename(path.dirname(want));
    if (parentName.includes('spatiallang-jobs') || parentName.includes('spx-jobs')) {
      return { world: `job:${path.basename(want)}`, worldDir: want };
    }
    return { world: req.world || cfg.current || 'custom', worldDir: want };
  }
  const worlds = listWorlds(root);
  if (req.world) {
    if (req.world.startsWith('job:')) {
      const jobId = req.world.slice(4);
      const jobDir = path.join(os.tmpdir(), 'spatiallang-jobs', jobId);
      return { world: req.world, worldDir: jobDir };
    }
    return { world: req.world, worldDir: resolveWorldDir(root, req.world) };
  }
  const current = worlds.find((x) => x.current) ?? worlds[0];
  if (!current) {
    const cfg = readWorldsConfig(root);
    const fallbackId = cfg.current || Object.keys(cfg.worlds)[0] || 'custom';
    return { world: fallbackId, worldDir: resolveWorldDir(root, fallbackId) };
  }
  return { world: current.id, worldDir: resolveWorldDir(root, current.id) };
}

/**
 * Encode a video folder's frame_%05d.jpg into <scene>.mp4 (H.264, yuv420p) with ffmpeg
 * (SPATIAL_FFMPEG overrides the one on PATH). Returns the MP4 path.
 */
export async function encodeVideo(dir: string, scene: string): Promise<string> {
  const manifest = JSON.parse(fs.readFileSync(path.join(dir, 'shot_manifest.json'), 'utf8'));
  const out = path.join(dir, `${scene.replace(/[^\w.-]/g, '_')}.mp4`);
  const args = ['-y', '-loglevel', 'error', '-framerate', String(manifest.fps ?? 24), '-i', path.join(dir, manifest.framePattern ?? 'frame_%05d.jpg')];
  args.push('-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out);
  const ffmpeg = process.env.SPATIAL_FFMPEG || 'ffmpeg';
  const run = (argv: string[]) =>
    new Promise<void>((resolve, reject) => {
      const proc = spawn(ffmpeg, argv, { stdio: ['ignore', 'ignore', 'pipe'], env: { PATH: process.env.PATH ?? '', SYSTEMROOT: process.env.SYSTEMROOT ?? '' } });
      let err = '';
      proc.stderr.on('data', (d) => (err += d));
      proc.on('error', (e) => reject(new Error(`ffmpeg could not start (${e.message}). Install ffmpeg or set SPATIAL_FFMPEG.`)));
      proc.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`ffmpeg exited ${code}: ${err.trim()}`))));
    });
  // The main cut carries the camera-aware points and key; the clean cut (for generation) is <name>_clean.mp4
  const clean = out.replace(/\.mp4$/, '_clean.mp4');
  await run(args.map((a) => (a === out ? clean : a)));
  if (fs.existsSync(path.join(dir, 'tagged_00001.jpg'))) {
    await run(args.map((a) => (a === path.join(dir, manifest.framePattern ?? 'frame_%05d.jpg') ? path.join(dir, 'tagged_%05d.jpg') : a)));
  } else fs.copyFileSync(clean, out);
  return out;
}

export const shotsDir = (worldDir: string) => path.join(worldDir, '.spatial', 'shots');
export const jobFile = (worldDir: string, job: string) => path.join(shotsDir(worldDir), '.jobs', `${job}.json`);

export async function renderHeadless(req: HeadlessRenderRequest): Promise<HeadlessRenderResult> {
  const root = req.root ?? process.env.SPX_PROJECT_DIR ?? process.cwd();
  const { world, worldDir } = resolveRenderTargetWorld(root, req);
  const defaultBase = `http://127.0.0.1:${process.env.PORT || 3000}`;
  const base = (req.url ?? process.env.SPATIAL_URL ?? defaultBase).replace(/\/$/, '');

  const probe = await fetch(`${base}/api/worlds`).catch((err: Error) => err);
  if (probe instanceof Error || !probe.ok) {
    throw new Error(`The studio dev server is not reachable at ${base} (start it with "npm run dev" in the SpatialLang repo). Renders come from its real 3D viewport.`);
  }

  const width = Math.max(320, Math.min(3840, Math.round(req.width ?? 2560)));
  const height = Math.max(240, Math.min(2160, Math.round(req.height ?? 1440)));
  const job = `job_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
  // Only a page opened with this job's one-time token may auto-render; links from elsewhere cannot start one
  const token = randomBytes(16).toString('hex');
  const tokenFile = path.join(shotsDir(worldDir), '.jobs', `${job}.token`);
  fs.mkdirSync(path.dirname(tokenFile), { recursive: true });
  fs.writeFileSync(tokenFile, token);
  const q = new URLSearchParams({ world, render: req.target, job, token, w: String(width), h: String(height) });
  if (req.scene) q.set('scene', req.scene);
  // The place travels as a parameter too: the page goes there before rendering, whatever scope it opened on
  if (req.scope) q.set('scope', req.scope);
  if (req.t !== undefined) q.set('t', String(req.t));
  if (req.between !== undefined) q.set('between', String(req.between));
  if (req.views?.length) q.set('views', req.views.join(','));
  if (req.fps !== undefined) q.set('fps', String(req.fps));
  if (req.times?.length) q.set('times', req.times.join(','));
  const isVideo = req.target === 'video' || req.target.startsWith('video:');
  if (isVideo) {
    if (!req.scene) throw new Error('A video render needs a scene id.');
    // A shorter re-render must not leave the last run's tail frames in the folder
    const isos = req.target.startsWith('video:') ? req.target.slice(6).split(',').filter(Boolean).map((id) => `__${id}`) : [''];
    for (const iso of isos) fs.rmSync(path.join(shotsDir(worldDir), `video_${req.scene}${iso}`.replace(/[^\w.-]/g, '_')), { recursive: true, force: true });
  }
  const hash = req.scope ? `#${req.scope}` : '';
  const pageUrl = `${base}/?${q.toString()}${hash}`;

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'spatial-render-'));
  const useSoftwareGl = process.env.SPATIAL_SOFTWARE_GL === '1' || process.platform === 'linux';
  const browser = spawn(
    findBrowser(),
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-setuid-sandbox',
      '--disable-dev-shm-usage',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-extensions',
      '--hide-scrollbars',
      '--mute-audio',
      '--enable-webgl',
      '--ignore-gpu-blocklist',
      // Use SwiftShader software WebGL inside headless Linux containers or when SPATIAL_SOFTWARE_GL=1
      ...(useSoftwareGl
        ? ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
        : ['--enable-gpu', '--use-angle=default']),
      '--disable-background-timer-throttling',
      '--disable-renderer-backgrounding',
      `--window-size=${width},${height}`,
      `--user-data-dir=${profile}`,
      pageUrl,
    ],
    { stdio: ['ignore', 'pipe', 'pipe'] }
  );
  let exited = false;
  let exitCode: number | null = null;
  let stderrLog = '';
  browser.stderr?.on('data', (chunk) => {
    stderrLog += String(chunk);
    if (stderrLog.length > 4000) stderrLog = stderrLog.slice(-4000);
  });
  browser.on('exit', (code) => {
    exited = true;
    exitCode = code;
  });

  const receipt = jobFile(worldDir, job);
  // A video is hundreds of frames, each saved through the dev server
  const timeoutMs = req.timeoutMs ?? (isVideo ? 3_600_000 : 180_000);
  const deadline = Date.now() + timeoutMs;
  try {
    while (!fs.existsSync(receipt)) {
      if (exited) {
        const tail = stderrLog.trim() ? ` | stderr: ${stderrLog.trim().slice(-600)}` : '';
        throw new Error(`The headless browser exited (code ${exitCode ?? 'unknown'}) before rendering (${pageUrl})${tail}`);
      }
      if (Date.now() > deadline) {
        const tail = stderrLog.trim() ? ` | stderr: ${stderrLog.trim().slice(-600)}` : '';
        throw new Error(`Rendering timed out after ${Math.round(timeoutMs / 1000)} s (${pageUrl})${tail}`);
      }
      await new Promise((r) => setTimeout(r, 400));
    }
    const data = JSON.parse(fs.readFileSync(receipt, 'utf8'));
    if (!data.ok) throw new Error(`Render failed in the studio: ${data.error}`);
    const out = shotsDir(worldDir);
    const folders: RenderedFolder[] = (data.folders as Array<{ folder: string; files: string[]; contactSheet?: string }>).map((f) => ({
      folder: f.folder,
      dir: path.join(out, f.folder),
      files: f.files.map((n) => path.join(out, f.folder, n)),
      contactSheet: f.contactSheet ? path.join(out, f.folder, f.contactSheet) : undefined,
      manifest: path.join(out, f.folder, 'shot_manifest.json'),
    }));
    if (isVideo && !req.times?.length) for (const f of folders) f.video = await encodeVideo(f.dir, f.folder.replace(/^video_/, ''));
    return { job, world, outputDir: out, folders };
  } finally {
    if (!exited) browser.kill();
    fs.rmSync(tokenFile, { force: true });
    // The throwaway profile can stay locked for a moment after the browser exits
    setTimeout(() => {
      try {
        fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
      } catch (err) {
        console.warn(`[spatial-render] could not remove temp profile ${profile}: ${(err as Error).message}`);
      }
    }, 1500).unref();
  }
}

export interface RenderHealthStatus {
  ok: boolean;
  status: 'pending' | 'ok' | 'failed';
  checkedAt?: string;
  durationMs?: number;
  framePath?: string;
  error?: string;
}

let renderHealthStatus: RenderHealthStatus = {
  ok: false,
  status: 'pending',
};

export function getRenderHealthStatus(): RenderHealthStatus {
  return renderHealthStatus;
}

export async function runStartupRenderHealthCheck(rootDir: string, port: number): Promise<RenderHealthStatus> {
  const startedAt = Date.now();
  try {
    const res = await renderHeadless({
      root: rootDir,
      target: 'health',
      width: 320,
      height: 240,
      url: `http://127.0.0.1:${port}`,
      timeoutMs: 60_000,
    });
    const framePath = res.folders[0]?.files[0];
    renderHealthStatus = {
      ok: true,
      status: 'ok',
      checkedAt: new Date().toISOString(),
      durationMs: Date.now() - startedAt,
      framePath,
    };
    console.log(`[SpatialLang] 3D Render Health Check: OK (${renderHealthStatus.durationMs}ms -> ${framePath || 'frame rendered'})`);
  } catch (err: any) {
    renderHealthStatus = {
      ok: false,
      status: 'failed',
      checkedAt: new Date().toISOString(),
      durationMs: Date.now() - startedAt,
      error: err?.message || String(err),
    };
    console.error(`[SpatialLang] 3D Render Health Check FAILED: ${renderHealthStatus.error}`);
  }
  return renderHealthStatus;
}
