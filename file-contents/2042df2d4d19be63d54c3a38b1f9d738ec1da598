import crypto from 'node:crypto';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';
import sharp from 'sharp';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const STUDIO_ROOT = path.resolve(__dirname, '..');
export const REPOS_ROOT = path.resolve(STUDIO_ROOT, '..');
export const WORKTREES_ROOT = path.resolve(REPOS_ROOT, '..', 'Worktrees');

function pickExistingPath(...candidates) {
  for (const p of candidates) {
    if (p && fs.existsSync(p)) return p;
  }
  return null;
}

async function tryImport(filePath) {
  if (!filePath || !fs.existsSync(filePath)) return null;
  try {
    return await import(pathToFileURL(filePath).href);
  } catch {
    return null;
  }
}

export function resolveSiblingRoots() {
  return {
    contracts: pickExistingPath(path.join(REPOS_ROOT, 'morpheus-contracts')),
    runtime: pickExistingPath(path.join(REPOS_ROOT, 'morpheus-runtime')),
    skills: pickExistingPath(path.join(REPOS_ROOT, 'morpheus-skills')),
    media: pickExistingPath(path.join(REPOS_ROOT, 'morpheus-media')),
    storyAtom: pickExistingPath(
      path.join(REPOS_ROOT, 'story-atom'),
      path.join(WORKTREES_ROOT, 'morpheus-v2-story-atom'),
    ),
    spatialLang: pickExistingPath(path.join(WORKTREES_ROOT, 'morpheus-v2-spatiallang')),
  };
}

let cachedAdapters = null;

/**
 * Loads sibling Morpheus v2 modules in-process for single-server cold composition.
 */
export async function loadSiblingAdapters() {
  if (cachedAdapters) return cachedAdapters;
  const roots = resolveSiblingRoots();

  const [
    contracts,
    runtime,
    runtimeHttp,
    runtimeConnections,
    runtimeDispatcher,
    runtimeByoVault,
    skills,
    skillsCompiler,
    skillsAlerts,
    mediaV2,
    mediaShot,
    mediaHiggsfield,
    storyComp,
    spatialEngine,
    spatialNode,
    pgMod,
  ] = await Promise.all([
    tryImport(roots.contracts && path.join(roots.contracts, 'src', 'index.mjs')),
    tryImport(roots.runtime && path.join(roots.runtime, 'src', 'index.mjs')),
    tryImport(roots.runtime && path.join(roots.runtime, 'src', 'hosts', 'http.mjs')),
    tryImport(roots.runtime && path.join(roots.runtime, 'src', 'hosts', 'connections.mjs')),
    tryImport(roots.runtime && path.join(roots.runtime, 'src', 'hosts', 'dispatcher.mjs')),
    tryImport(roots.runtime && path.join(roots.runtime, 'src', 'security', 'byo-vault.mjs')),
    tryImport(roots.skills && path.join(roots.skills, 'src', 'index.mjs')),
    tryImport(roots.skills && path.join(roots.skills, 'src', 'prompt-economy', 'compiler.mjs')),
    tryImport(roots.skills && path.join(roots.skills, 'src', 'prompt-economy', 'conflict-alerts.mjs')),
    tryImport(roots.media && path.join(roots.media, 'src', 'v2', 'index.mjs')),
    tryImport(roots.media && path.join(roots.media, 'src', 'v2', 'shot-packet', 'compiler.mjs')),
    tryImport(roots.media && path.join(roots.media, 'src', 'v2', 'higgsfield-port.mjs')),
    tryImport(roots.storyAtom && path.join(roots.storyAtom, 'src', 'v2-comprehension', 'index.mjs')),
    tryImport(roots.spatialLang && path.join(roots.spatialLang, 'dist', 'engine', 'index.js')),
    tryImport(roots.spatialLang && path.join(roots.spatialLang, 'dist', 'hosts', 'node', 'index.js')),
    tryImport(roots.runtime && path.join(roots.runtime, 'node_modules', 'postgres', 'src', 'index.js')),
  ]);

  let playbooksCatalog = null;
  if (roots.skills) {
    const pbPath = path.join(roots.skills, 'catalog', 'playbooks.json');
    if (fs.existsSync(pbPath)) {
      try {
        playbooksCatalog = JSON.parse(await fsp.readFile(pbPath, 'utf8'));
      } catch {
        playbooksCatalog = null;
      }
    }
  }

  const navDistDir = roots.storyAtom
    ? pickExistingPath(
        path.join(roots.storyAtom, 'dist', 'navigator'),
        path.join(roots.storyAtom, 'display', 'graph-navigator', 'dist'),
      )
    : null;

  cachedAdapters = {
    roots,
    navDistDir,
    contracts,
    runtime,
    runtimeHttp,
    runtimeConnections,
    runtimeDispatcher,
    runtimeByoVault,
    skills,
    skillsCompiler,
    skillsAlerts,
    playbooksCatalog,
    mediaV2,
    mediaShot,
    mediaHiggsfield,
    storyComp,
    spatialEngine,
    spatialNode,
    pg: pgMod?.default ?? null,
  };
  return cachedAdapters;
}

/**
 * Opens a loopback-only Postgres client (`127.0.0.1:56322`) when reachable.
 * Never auto-connects to hosted/remote databases.
 */
export async function connectLocalPostgres(adapters, env = process.env) {
  const pg = adapters?.pg;
  if (!pg) return null;
  const candidate =
    env.MORPHEUS_LOCAL_PG_URL ||
    env.LOCAL_DATABASE_URL ||
    'postgresql://postgres:postgres@127.0.0.1:56322/postgres';
  let host = '';
  try {
    host = new URL(candidate).hostname;
  } catch {
    return null;
  }
  if (!['127.0.0.1', 'localhost', '::1'].includes(host)) {
    return null;
  }
  try {
    const sql = pg(candidate, { max: 3, connect_timeout: 2, idle_timeout: 15 });
    await sql`SELECT 1 AS ok`;
    return sql;
  } catch {
    return null;
  }
}

export function toDeterministicUuid(id) {
  const raw = String(id ?? '').trim();
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(raw)) {
    return raw.toLowerCase();
  }
  if (raw === 'dev-no-auth' || !raw) {
    return '00000000-0000-4000-8000-000000000001';
  }
  const h = crypto.createHash('sha256').update(raw).digest('hex');
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-8${h.slice(17, 20)}-${h.slice(20, 32)}`;
}

export function resolveVaultMasterKeyHex(env = process.env) {
  const explicit = env.MORPHEUS_VAULT_MASTER_KEY;
  if (explicit && /^[0-9a-fA-F]{64}$/.test(explicit.trim())) return explicit.trim();
  const seed = env.DOWNLOAD_LINK_SECRET || env.SERVICE_TOKEN || 'morpheus-cold-local-dev-vault-key-v2';
  return crypto.createHash('sha256').update(seed).digest('hex');
}

export function runFfmpeg(args, { timeoutMs = 20000 } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn('ffmpeg', args, { windowsHide: true });
    let stderr = '';
    const timer = setTimeout(() => {
      try { child.kill(); } catch {}
      reject(new Error('ffmpeg_timeout'));
    }, timeoutMs);
    child.stderr.on('data', (d) => { stderr += d.toString(); });
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code === 0) resolve({ ok: true, stderr });
      else reject(new Error(`ffmpeg_exit_${code}: ${stderr.slice(-300)}`));
    });
  });
}

export function runFfprobe(filePath, { timeoutMs = 10000 } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(
      'ffprobe',
      ['-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', filePath],
      { windowsHide: true },
    );
    let stdout = '';
    let stderr = '';
    const timer = setTimeout(() => {
      try { child.kill(); } catch {}
      reject(new Error('ffprobe_timeout'));
    }, timeoutMs);
    child.stdout.on('data', (d) => { stdout += d.toString(); });
    child.stderr.on('data', (d) => { stderr += d.toString(); });
    child.on('error', (err) => {
      clearTimeout(timer);
      reject(err);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (code === 0) {
        try { resolve(JSON.parse(stdout || '{}')); } catch { resolve({}); }
      } else {
        reject(new Error(`ffprobe_exit_${code}: ${stderr.slice(-200)}`));
      }
    });
  });
}

function escapeXml(str) {
  return String(str ?? '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&apos;',
  }[ch]));
}

/**
 * Generates a clean PNG base image for local 3D / Reference / Comic visualization.
 */
export async function renderSvgToPng({ width = 960, height = 540, svgInner, background = '#0b1020' }) {
  const svg = Buffer.from(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">` +
      `<rect width="100%" height="100%" fill="${background}"/>` +
      svgInner +
      `</svg>`,
  );
  return sharp(svg, { failOn: 'error' }).png().toBuffer();
}

export async function stampExifDerivative({
  cleanOriginalBytes,
  staplingPolicy,
  label = '',
  bannerText = '',
}) {
  const input = Buffer.from(cleanOriginalBytes);
  const cleanOriginalSha256 = crypto.createHash('sha256').update(input).digest('hex');
  const normalizedBytes = await sharp(input, { failOn: 'error' })
    .rotate()
    .withMetadata({ orientation: 1 })
    .png()
    .toBuffer();
  const meta = await sharp(normalizedBytes).metadata();
  const width = meta.width || 960;
  const height = meta.height || 540;

  let overlaySvg = null;
  if (staplingPolicy === 'center_yellow_style_exclusion') {
    const text = bannerText || 'STYLE REFERENCE - DO NOT USE';
    const bandH = Math.max(44, Math.round(height * 0.14));
    const spanW = Math.ceil(Math.hypot(width, height) * 1.4);
    overlaySvg = Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
        `<g transform="rotate(-24 ${width / 2} ${height / 2})">` +
        `<rect x="${Math.round((width - spanW) / 2)}" y="${Math.round(height / 2 - bandH / 2)}" width="${spanW}" height="${bandH}" fill="#ffd400"/>` +
        `<text x="${width / 2}" y="${Math.round(height / 2)}" text-anchor="middle" dominant-baseline="central" font-family="Arial,sans-serif" font-size="22" font-weight="bold" fill="#000000">${escapeXml(text)}</text>` +
        `</g></svg>`,
    );
  } else if (staplingPolicy === 'blocking_still') {
    const text = bannerText || 'REPRESENTATIVE BLOCKING ONLY - DO NOT TREAT AS ACTUAL PERFORMANCE';
    overlaySvg = Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="40">` +
        `<rect width="100%" height="100%" fill="#111827"/>` +
        `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-family="Arial,sans-serif" font-size="16" font-weight="bold" fill="#f9fafb">${escapeXml(text)}</text>` +
        `</svg>`,
    );
  } else if (staplingPolicy === 'top_right_label' && label) {
    const padW = Math.min(width - 20, Math.max(140, label.length * 14 + 32));
    overlaySvg = Buffer.from(
      `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
        `<rect x="${width - padW - 12}" y="12" width="${padW}" height="34" rx="6" fill="#ffd400"/>` +
        `<text x="${width - padW / 2 - 12}" y="29" text-anchor="middle" dominant-baseline="central" font-family="Arial,sans-serif" font-size="16" font-weight="bold" fill="#000000">${escapeXml(label)}</text>` +
        `</svg>`,
    );
  }

  const outBytes = overlaySvg
    ? await sharp(normalizedBytes)
        .composite([{ input: overlaySvg, left: 0, top: 0 }])
        .withMetadata({ orientation: 1 })
        .png()
        .toBuffer()
    : normalizedBytes;

  return {
    bytes: outBytes,
    orientation: 1,
    cleanOriginalSha256,
    derivativeSha256: crypto.createHash('sha256').update(outBytes).digest('hex'),
  };
}

export function xmlSafe(v) {
  return escapeXml(v);
}

/**
 * Counts how many pixels changed outside every supplied bounding box
 * between `cleanBytes` and `compositedBytes` (normalized to RGBA).
 */
export async function countChangedPixelsOutsideBoxes(cleanBytes, compositedBytes, boxes = []) {
  const [{ data: cleanRaw, info }, { data: compRaw }] = await Promise.all([
    sharp(cleanBytes).rotate().ensureAlpha().raw().toBuffer({ resolveWithObject: true }),
    sharp(compositedBytes).rotate().ensureAlpha().raw().toBuffer({ resolveWithObject: true }),
  ]);
  const w = info.width;
  const h = info.height;
  const channels = info.channels || 4;
  let insideChanged = 0;
  let outsideChanged = 0;

  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const idx = (y * w + x) * channels;
      let diff = false;
      for (let c = 0; c < channels; c += 1) {
        if (cleanRaw[idx + c] !== compRaw[idx + c]) {
          diff = true;
          break;
        }
      }
      if (!diff) continue;
      const inBox = boxes.some(
        (b) => x >= b.left && x < b.left + b.width && y >= b.top && y < b.top + b.height,
      );
      if (inBox) insideChanged += 1;
      else outsideChanged += 1;
    }
  }
  return {
    width: w,
    height: h,
    inside_changed_pixels: insideChanged,
    outside_changed_pixels: outsideChanged,
  };
}
