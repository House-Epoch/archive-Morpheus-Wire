import crypto from 'node:crypto';
import { access } from 'node:fs/promises';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

export const STUDIO_ROOT = path.resolve(fileURLToPath(new URL('../', import.meta.url)));

const ADAPTER_EXPORTS = {
  contracts: '@morpheus/contracts',
  runtime: '@morpheus/runtime',
  runtimeHosts: '@morpheus/runtime/hosts',
  runtimePolicy: '@morpheus/runtime/policy',
  runtimeByoVault: '@morpheus/runtime/security/byo-vault',
  skills: '@morpheus/skills',
  skillsCompiler: '@morpheus/skills/prompt-economy',
  skillsAlerts: '@morpheus/skills/conflict-alerts',
  mediaV2: '@morpheus/media/v2',
  mediaShot: '@morpheus/media/v2/shot-packet',
  mediaHiggsfield: '@morpheus/media/v2/higgsfield-port',
  storyComp: '@storyatom/story-atom/v2-comprehension',
  storyStore: '@storyatom/story-atom/v2-store',
  spatialEngine: '@spatiallang/engine',
  spatialNode: '@spatiallang/engine/hosts/node',
  pgModule: 'postgres',
};

async function loadOptionalExport(specifier, issues, loader) {
  let url;
  try {
    url = import.meta.resolve(specifier);
  } catch (err) {
    issues[specifier] = err.code === 'ERR_PACKAGE_PATH_NOT_EXPORTED'
      ? 'export_missing'
      : err.code === 'ERR_MODULE_NOT_FOUND' ? 'package_missing' : 'resolution_failed';
    return null;
  }
  try {
    return await loader(url);
  } catch {
    // An installed package with a bad dependency or missing artifact is
    // different from a package that was intentionally left out.
    issues[specifier] = 'load_failed';
    return null;
  }
}

let installedAdapters;

async function loadInstalledComposition() {
  const issues = {};
  const entries = await Promise.all(
    Object.entries(ADAPTER_EXPORTS).map(async ([name, specifier]) => [
      name,
      await loadOptionalExport(specifier, issues, (url) => import(url)),
    ]),
  );
  const { runtimeHosts, pgModule, ...modules } = Object.fromEntries(entries);
  const [catalog, navDistDir] = await Promise.all([
    loadOptionalExport('@morpheus/skills/catalog', issues, (url) => import(url, { with: { type: 'json' } })),
    loadOptionalExport('@storyatom/story-atom/navigator/browser', issues, async (url) => {
      const entry = fileURLToPath(url);
      await access(entry);
      return path.dirname(entry);
    }),
  ]);
  return Object.freeze({
    ...modules,
    runtimeHttp: runtimeHosts,
    runtimeConnections: runtimeHosts,
    runtimeDispatcher: runtimeHosts,
    playbooksCatalog: catalog?.default ?? null,
    navDistDir,
    pg: pgModule?.default ?? null,
    loadIssues: Object.freeze(issues),
  });
}

export function loadInstalledAdapters() {
  installedAdapters ??= loadInstalledComposition();
  return installedAdapters;
}

// Compatibility for Studio callers that still use the older name.
export const loadSiblingAdapters = loadInstalledAdapters;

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
  return null;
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
