// Local handlers for the cloud-write guard's REDIRECT table (cloud-write-guard.mjs, D12) and local read surface:
// media and node links are written to and read from the person's own machine (studio.sqlite3 + project media folder),
// never the cloud database or morpheus-cloud-mcp.
//   createMwLocalMedia({ db, log }) -> { saveMedia(args), linkNodeMedia(args), readMedia(name, args, opts), asMcpClient(opts), ... }
//   db: the sqlite db adapter (sqlite-db.mjs). Bytes go through db.storage: a file in the D9 folder (%USERPROFILE%\Morpheus Studio\
//   <project>\<kind>\, or MORPHEUS_STUDIO_MEDIA) and a studio_objects row with rel_path, under the key local/<project>/<media_id>
//   (the key media-mirror.mjs uses). Metadata and node links are rows in studio_rows (tables local_media, node_media_links).
import { createHash, randomBytes, randomUUID } from 'node:crypto';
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

// DIRECTOR BOARD (04, 12 D3 · DIRECTOR BOARD TEMPLATE 5040×2160, exact px, 21:9).
export const BOARD = Object.freeze({
  width: 5040, height: 2160,
  frame: { w: 1568, h: 882 }, frame_x: [188, 1788], frame_y: [32, 1096], band: 150, band_pad: 12, band_text_max: 28,
  sidebar: { x: 3544, w: 1479 },
  cast: { x: 3544, y: 56, w: 1479, h: 1274 },
  location: { x: 3574, y: 1346, w: 1419, h: 798 },
  max_cast: 18,
});
const frameRect = i => ({ x: BOARD.frame_x[i % 2], y: BOARD.frame_y[Math.floor(i / 2)], width: BOARD.frame.w, height: BOARD.frame.h });
const bandRect = i => { const f = frameRect(i); return { x: f.x, y: f.y + f.height, width: f.width, height: BOARD.band }; };
const rectOf = (x, y, width, height) => ({ x, y, width, height });
const BOARD_GAP = 3;
const BOARD_FONT = "'DejaVu Sans Mono', Consolas, 'Courier New', monospace";
const CHAR_WIDTH = 0.6, LINE_HEIGHT = 1.25, TEXT_FLOOR = 6;
const cleanLine = s => String(s ?? '').replace(/[\x00-\x1f]+/g, ' ').replace(/\s+/g, ' ').trim();

function wrapText(textStr, columns) {
  const lines = [];
  let line = '';
  for (let word of cleanLine(textStr).split(' ').filter(Boolean)) {
    while (word.length > columns) {
      if (line) { lines.push(line); line = ''; }
      lines.push(word.slice(0, columns)); word = word.slice(columns);
    }
    if (!word) continue;
    if (!line) line = word;
    else if (line.length + 1 + word.length <= columns) line += ' ' + word;
    else { lines.push(line); line = word; }
  }
  if (line) lines.push(line);
  return lines;
}

const layoutAt = (paragraphs, size, width) => {
  const columns = Math.max(1, Math.floor(width / (size * CHAR_WIDTH)));
  return paragraphs.flatMap(p => wrapText(p, columns));
};

function fitText(paragraphs, { width, height, max = 96, floor = TEXT_FLOOR }) {
  const paras = paragraphs.map(cleanLine).filter(Boolean);
  if (!paras.length) return { font_size: max, lines: [], overflow: false };
  for (let size = Math.max(floor, Math.floor(max)); size >= floor; size--) {
    const lines = layoutAt(paras, size, width);
    if (lines.length * size * LINE_HEIGHT <= height) return { font_size: size, lines, overflow: false };
  }
  const lines = layoutAt(paras, floor, width);
  const keep = Math.max(1, Math.floor(height / (floor * LINE_HEIGHT)));
  const cut = lines.slice(0, keep);
  const columns = Math.max(1, Math.floor(width / (floor * CHAR_WIDTH)));
  cut[cut.length - 1] = cut[cut.length - 1].slice(0, Math.max(0, columns - 1)) + '…';
  return { font_size: floor, lines: cut, overflow: true };
}

function svgText(fit, { x, y, width, height, align = 'center', color = '#000', weight = 'normal' }) {
  if (!fit.lines.length) return '';
  const lh = fit.font_size * LINE_HEIGHT;
  const top = align === 'center' ? y + (height - fit.lines.length * lh) / 2 : y;
  const anchor = align === 'center' ? 'middle' : 'start';
  const tx = align === 'center' ? x + width / 2 : x;
  return fit.lines.map((line, i) => '<text x="' + tx.toFixed(1) + '" y="' + (top + i * lh + fit.font_size).toFixed(1) + '" font-family="' + xmlEsc(BOARD_FONT) +
    '" font-size="' + fit.font_size + '" font-weight="' + weight + '" fill="' + color + '" text-anchor="' + anchor + '" xml:space="preserve">' + xmlEsc(line) + '</text>').join('');
}

function subtractDialogue(excerpt = '', dialogue = []) {
  let out = String(excerpt ?? '');
  const list = Array.isArray(dialogue) ? dialogue : (dialogue ? [dialogue] : []);
  for (const d of list) {
    const line = typeof d === 'string' ? d : String(d?.line ?? d?.text ?? d?.verbatim ?? '');
    const trimmed = line.trim();
    if (!trimmed) continue;
    const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pat = new RegExp(`["\\u201C'*]?\\s*${escaped}\\s*["\\u201D'*]?`, 'gi');
    out = out.replace(pat, ' ');
  }
  return cleanLine(
    out
      .replace(/[“"][^”"]*[”"]/g, ' ')
      .replace(/\*[^*]{1,300}\*/g, ' ')
      .replace(/\s+/g, ' ')
      .replace(/^[,;:\-\u2014\s]+|[,;:\-\u2014\s]+$/g, '')
  );
}

function bandParagraphs(tp) {
  const act = tp.action ? String(tp.action).trim() : '';
  const dlg = (tp.dialogue || []).map(d => (d.speaker ? String(d.speaker).toUpperCase() + ': ' : '') + '"' + d.line + '"');
  const fullSrc = tp.verbatim ? String(tp.verbatim).trim() : (tp.source ? String(tp.source).trim() : '');
  const rawSrc = (tp.dialogue || []).length ? subtractDialogue(fullSrc, tp.dialogue) : fullSrc;
  const norm = s => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const said = new Set(norm(act).split(' '));
  const srcWords = norm(rawSrc).split(' ').filter(Boolean);
  const src = rawSrc && act && srcWords.filter(w => said.has(w)).length >= srcWords.length * 0.8 ? '' : rawSrc;
  return [act, ...dlg, src].filter(Boolean);
}

// CAST TURNAROUND SHEET (168:2247, 2048×1152, 16:9, 3 px guide lines).
export const GUIDE_LINE = 3;
export const CAST_GUIDE_LINES = Object.freeze({
  width: 2048, height: 1152,
  x: Object.freeze({ front_back: 647, back_right: 1295, e1_e2: 1548, e2_e3: 1799 }),
  y: Object.freeze({ eyes_icon: 199, icon_strip: 951 }),
});
const betweenGuide = (a, b) => ({ start: a + GUIDE_LINE, size: b - a - GUIDE_LINE });
const guideBox = (x, y) => Object.freeze({ x: x.start, y: y.start, w: x.size, h: y.size });
export const CAST_CELLS = (() => {
  const { width: W, height: H, x, y } = CAST_GUIDE_LINES, R = W - GUIDE_LINE, B = H - GUIDE_LINE;
  const full = betweenGuide(0, B), right = betweenGuide(x.back_right, R);
  return Object.freeze({
    front: guideBox(betweenGuide(0, x.front_back), full),
    back: guideBox(betweenGuide(x.front_back, x.back_right), full),
    eyes: guideBox(right, betweenGuide(0, y.eyes_icon)),
    icon: guideBox(right, betweenGuide(y.eyes_icon, y.icon_strip)),
    strip: guideBox(right, betweenGuide(y.icon_strip, B)),
    profile_left: guideBox(betweenGuide(x.back_right, x.e1_e2), betweenGuide(y.icon_strip, B)),
    profile_right: guideBox(betweenGuide(x.e1_e2, x.e2_e3), betweenGuide(y.icon_strip, B)),
    back_head: guideBox(betweenGuide(x.e2_e3, R), betweenGuide(y.icon_strip, B)),
  });
})();

function castLinesSvg(characterName = '') {
  const { width: W, height: H, x, y } = CAST_GUIDE_LINES;
  const vline = (vx, y0, y1) => `<rect x="${vx}" y="${y0}" width="${GUIDE_LINE}" height="${y1 - y0}" fill="#000"/>`;
  const hline = (hy, x0, x1) => `<rect x="${x0}" y="${hy}" width="${x1 - x0}" height="${GUIDE_LINE}" fill="#000"/>`;
  const badge = (bx, by, label) => {
    const bw = Math.max(64, label.length * 10 + 18);
    return `<rect x="${bx}" y="${by}" width="${bw}" height="26" fill="#000" fill-opacity="0.78"/>` +
      `<text x="${bx + 9}" y="${by + 18}" font-family="${xmlEsc(BOARD_FONT)}" font-size="14" font-weight="bold" fill="#fff">${xmlEsc(label)}</text>`;
  };
  let svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}">`;
  svg += hline(0, 0, W) + hline(H - GUIDE_LINE, 0, W) + vline(0, 0, H) + vline(W - GUIDE_LINE, 0, H);
  svg += vline(x.front_back, 0, H) + vline(x.back_right, 0, H);
  svg += hline(y.eyes_icon, x.back_right, W) + hline(y.icon_strip, x.back_right, W);
  svg += vline(x.e1_e2, y.icon_strip, H) + vline(x.e2_e3, y.icon_strip, H);
  const titlePrefix = characterName ? `${String(characterName).toUpperCase()} · ` : '';
  svg += badge(CAST_CELLS.front.x + 8, CAST_CELLS.front.y + 8, `${titlePrefix}A · FRONT`);
  svg += badge(CAST_CELLS.back.x + 8, CAST_CELLS.back.y + 8, 'B · BACK');
  svg += badge(CAST_CELLS.eyes.x + 8, CAST_CELLS.eyes.y + 8, 'D · EYES');
  svg += badge(CAST_CELLS.icon.x + 8, CAST_CELLS.icon.y + 8, 'C · 3/4 PORTRAIT');
  svg += badge(CAST_CELLS.profile_left.x + 6, CAST_CELLS.profile_left.y + 6, 'E1 · L-PROFILE');
  svg += badge(CAST_CELLS.profile_right.x + 6, CAST_CELLS.profile_right.y + 6, 'E2 · R-PROFILE');
  svg += badge(CAST_CELLS.back_head.x + 6, CAST_CELLS.back_head.y + 6, 'E3 · BACK');
  svg += '</svg>';
  return svg;
}

async function dissectCastSheet(bytes) {
  if (!bytes?.length) return {};
  try {
    const buf = Buffer.from(bytes);
    const meta = await sharp(buf).metadata();
    if (meta.width === CAST_GUIDE_LINES.width && meta.height === CAST_GUIDE_LINES.height) {
      const cut = r => sharp(buf).extract({ left: r.x, top: r.y, width: r.w, height: r.h }).png().toBuffer();
      const [front, back, icon, eyes, strip, profile_left, profile_right, back_head] = await Promise.all([
        cut(CAST_CELLS.front),
        cut(CAST_CELLS.back),
        cut(CAST_CELLS.icon),
        cut(CAST_CELLS.eyes),
        cut(CAST_CELLS.strip),
        cut(CAST_CELLS.profile_left),
        cut(CAST_CELLS.profile_right),
        cut(CAST_CELLS.back_head),
      ]);
      return { sheet: buf, front, back, icon, eyes, strip, strip_1: profile_left, strip_2: profile_right, strip_3: back_head };
    }
    return { sheet: buf, front: buf, back: buf, icon: buf, eyes: buf, strip: buf, strip_1: buf, strip_2: buf, strip_3: buf };
  } catch {
    return { sheet: bytes, front: bytes, icon: bytes };
  }
}

function castSidebarLayout(n) {
  const out = [];
  const put = (cast, piece, rect) => out.push({ cast, piece, ...rect });
  if (n <= 0) return out;
  if (n === 1) {
    put(0, 'front', rectOf(0, 0, 391, 696));
    put(0, 'back', rectOf(392, 0, 391, 696));
    put(0, 'icon', rectOf(784, 0, 695, 695));
    put(0, 'eyes', rectOf(0, 697, 1479, 386));
    [0, 494, 988].forEach((x, k) => put(0, 'strip_' + (k + 1), rectOf(x, 1084, 490, 190)));
  } else if (n === 2) {
    for (let c = 0; c < 2; c++) put(c, 'sheet', rectOf(Math.floor((BOARD.cast.w - 1132) / 2), c * 637, 1132, 637));
  } else if (n <= 5) {
    const W = Math.floor((BOARD.cast.w - (n - 1) * BOARD_GAP) / n), fw = Math.floor((W - BOARD_GAP) / 2), fh = Math.round(fw * 16 / 9);
    const eh = Math.round(W * 386 / 1479), sw = Math.floor((W - 2 * BOARD_GAP) / 3), sh = Math.round(sw * 0.75);
    const cardH = fh + BOARD_GAP + W + BOARD_GAP + eh + BOARD_GAP + sh;
    const x0 = Math.floor((BOARD.cast.w - (n * W + (n - 1) * BOARD_GAP)) / 2), y0 = Math.floor((BOARD.cast.h - cardH) / 2);
    for (let c = 0; c < n; c++) {
      const x = x0 + c * (W + BOARD_GAP); let y = y0;
      put(c, 'front', rectOf(x, y, fw, fh)); put(c, 'back', rectOf(x + fw + BOARD_GAP, y, fw, fh)); y += fh + BOARD_GAP;
      put(c, 'icon', rectOf(x, y, W, W)); y += W + BOARD_GAP;
      put(c, 'eyes', rectOf(x, y, W, eh)); y += eh + BOARD_GAP;
      for (let k = 0; k < 3; k++) put(c, 'strip_' + (k + 1), rectOf(x + k * (sw + BOARD_GAP), y, sw, sh));
    }
  } else if (n === 6) {
    const y0 = Math.floor((BOARD.cast.h - (3 * 415 + 2 * BOARD_GAP)) / 2);
    for (let c = 0; c < n; c++) put(c, 'sheet', rectOf((c % 2) * (738 + BOARD_GAP), y0 + Math.floor(c / 2) * (415 + BOARD_GAP), 738, 415));
  } else {
    const x0 = Math.floor((BOARD.cast.w - (6 * 234 + 5 * BOARD_GAP)) / 2), y0 = Math.floor((BOARD.cast.h - (3 * 416 + 2 * BOARD_GAP)) / 2);
    const slot = s => rectOf(x0 + (s % 6) * (234 + BOARD_GAP), y0 + Math.floor(s / 6) * (416 + BOARD_GAP), 234, 416);
    const shown = Math.min(n, BOARD.max_cast);
    for (let c = 0; c < shown; c++) {
      if (n <= 9) { put(c, 'front', slot(2 * c)); put(c, 'back', slot(2 * c + 1)); } else put(c, 'front', slot(c));
    }
  }
  return out;
}
/* function _unusedLegacyLayout(n) {
    }
  }
  return out;
}
  const out = [];
  const put = (cast, piece, rect) => out.push({ cast, piece, ...rect });
  if (n <= 0) return out;
  if (n === 1) {
    put(0, 'sheet', rectOf(0, 0, BOARD.cast.w, BOARD.cast.h));
  } else if (n === 2) {
    for (let c = 0; c < 2; c++) put(c, 'sheet', rectOf(Math.floor((BOARD.cast.w - 1132) / 2), c * 637, 1132, 637));
  } else if (n <= 6) {
    const rows = Math.ceil(n / 2);
    const cellW = 738;
    const cellH = Math.min(415, Math.floor((BOARD.cast.h - (rows - 1) * BOARD_GAP) / rows));
    const y0 = Math.floor((BOARD.cast.h - (rows * cellH + (rows - 1) * BOARD_GAP)) / 2);
    for (let c = 0; c < n; c++) {
      put(c, 'sheet', rectOf((c % 2) * (cellW + BOARD_GAP), y0 + Math.floor(c / 2) * (cellH + BOARD_GAP), cellW, cellH));
    }
  } else {
    const x0 = Math.floor((BOARD.cast.w - (6 * 234 + 5 * BOARD_GAP)) / 2), y0 = Math.floor((BOARD.cast.h - (3 * 416 + 2 * BOARD_GAP)) / 2);
    const slot = s => rectOf(x0 + (s % 6) * (234 + BOARD_GAP), y0 + Math.floor(s / 6) * (416 + BOARD_GAP), 234, 416);
    const shown = Math.min(n, BOARD.max_cast);
    for (let c = 0; c < shown; c++) put(c, 'sheet', slot(c));
  }
  return out;
}
const _endLegacyComment = () => {
  const out = [];
  }
  return out;
}

*/
const fitInto = (bytes, w, h) => sharp(Buffer.from(bytes)).resize(w, h, { fit: 'contain', background: '#fff' }).png().toBuffer();

async function composeDirectorBoardCanvas({ frames, cast = [], location = null }) {
  const layers = [];
  let svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + BOARD.width + '" height="' + BOARD.height + '">';
  for (const [i, f] of frames.slice(0, 4).entries()) {
    const fr = frameRect(i), band = bandRect(i);
    if (f.image) {
      layers.push({ input: await sharp(Buffer.from(f.image)).resize(fr.width, fr.height, { fit: 'fill' }).png().toBuffer(), left: fr.x, top: fr.y });
    }
    svg += '<rect x="' + fr.x + '" y="' + fr.y + '" width="64" height="64" fill="#000"/>' +
      svgText({ font_size: 44, lines: [String(i + 1)] }, { x: fr.x, y: fr.y, width: 64, height: 64, color: '#fff', weight: 'bold' });
    const pad = BOARD.band_pad, inner = { x: band.x + pad, y: band.y + pad, width: band.width - 2 * pad, height: band.height - 2 * pad };
    svg += svgText(fitText(bandParagraphs(f), { width: inner.width, height: inner.height, max: BOARD.band_text_max }), { ...inner, align: 'left' });
  }
  const shown = cast.slice(0, BOARD.max_cast);
  const castParts = castSidebarLayout(shown.length);
  let usedCastBottom = BOARD.cast.y;
  const dissectedCast = await Promise.all(shown.map(async cEntry => {
    const rawBytes = cEntry?.images?.sheet || cEntry?.bytes || cEntry?.images?.front || cEntry?.images?.icon || null;
    const pieces = rawBytes ? await dissectCastSheet(rawBytes) : {};
    return { ...cEntry, pieces: { ...(cEntry?.images || {}), ...pieces } };
  }));
  const labeledCast = new Set();
  for (const p of castParts) {
    const cEntry = dissectedCast[p.cast];
    const bytes = cEntry?.pieces?.[p.piece] || cEntry?.pieces?.sheet || cEntry?.bytes || null;
    if (bytes) {
      const left = BOARD.cast.x + p.x;
      const top = BOARD.cast.y + p.y;
      layers.push({ input: await fitInto(bytes, p.width, p.height), left, top });
      if (cEntry.name && !labeledCast.has(p.cast)) {
        labeledCast.add(p.cast);
        const tagW = Math.min(p.width, 420);
        svg += '<rect x="' + left + '" y="' + top + '" width="' + tagW + '" height="38" fill="#000" fill-opacity="0.82"/>' +
          svgText(fitText([String(cEntry.name).toUpperCase()], { width: tagW - 16, height: 30, max: 22 }), { x: left + 8, y: top + 4, width: tagW - 16, height: 30, align: 'left', color: '#fff', weight: 'bold' });
      }
      usedCastBottom = Math.max(usedCastBottom, top + p.height);
    }
  }
  for (const p of []) {
    const cEntry = shown[p.cast];
    const bytes = cEntry?.images?.sheet || cEntry?.images?.front || cEntry?.images?.icon || cEntry?.bytes || null;
    if (bytes) {
      const left = BOARD.cast.x + p.x;
      const top = BOARD.cast.y + p.y;
      layers.push({ input: await fitInto(bytes, p.width, p.height), left, top });
      if (cEntry.name) {
        const tagW = Math.min(p.width, 420);
        svg += '<rect x="' + left + '" y="' + top + '" width="' + tagW + '" height="38" fill="#000" fill-opacity="0.82"/>' +
          svgText(fitText([String(cEntry.name).toUpperCase()], { width: tagW - 16, height: 30, max: 22 }), { x: left + 8, y: top + 4, width: tagW - 16, height: 30, align: 'left', color: '#fff', weight: 'bold' });
      }
      usedCastBottom = Math.max(usedCastBottom, top + p.height);
    }
  }
  if (location?.bytes || location instanceof Uint8Array || Buffer.isBuffer(location)) {
    const locBytes = location.bytes || location;
    const locName = location.name || null;
    const locTop = castParts.length ? Math.min(BOARD.location.y, usedCastBottom + 16) : BOARD.cast.y;
    const availH = BOARD.height - 16 - locTop;
    const locW = availH > BOARD.location.h ? BOARD.sidebar.w : BOARD.location.w;
    const locX = availH > BOARD.location.h ? BOARD.sidebar.x : BOARD.location.x;
    const locH = Math.max(BOARD.location.h, availH);
    layers.push({ input: await fitInto(locBytes, locW, locH), left: locX, top: locTop });
    if (locName) {
      const tagW = Math.min(locW, 620);
      svg += '<rect x="' + locX + '" y="' + locTop + '" width="' + tagW + '" height="40" fill="#000" fill-opacity="0.82"/>' +
        svgText(fitText([String(locName).toUpperCase()], { width: tagW - 16, height: 32, max: 22 }), { x: locX + 8, y: locTop + 4, width: tagW - 16, height: 32, align: 'left', color: '#fff', weight: 'bold' });
    }
  }
  svg += '</svg>';
  layers.push({ input: Buffer.from(svg), left: 0, top: 0 });
  const bytes = await sharp({ create: { width: BOARD.width, height: BOARD.height, channels: 3, background: '#fff' } }).composite(layers).png().toBuffer();
  return new Uint8Array(bytes);
}

const VIDEO_PROMPT_V2_INSTRUCTIONS = [
  'You write the video prompt for ONE clip of a story, made from ONE director board. The clip is rendered by a reference-to-video model (Seedance) that receives the director board and the reference sheets as images; you only write the words.',
  'WHAT TO WRITE:',
  '- One paragraph per active `board` window, in order, each starting with its exact window label (for example `0-4s:`). Use the windows given; never change or merge them.',
  '- Name every person by their exact character name as given, never "the woman" or "the character". Name `location_name` in the opening window.',
  '- Focus on physical motion, staging, camera direction (framing: wide, medium, close-up; movement: static, slow push-in, pan, tilt, handheld, crane), and brief concrete physical Foley/ambient sound cues grounded in the scene action alongside any allowed speech in double quotes.',
  '- Plain text only: no headings, no markdown, no lists, no preamble. Do not mention images, sheets, the director board, frames, or panels. At most 1,600 characters in total.',
].join('\n');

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
    /* try-start
      try {
    */ try { await db.insert('local_media', [row]); }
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

  const SEEDANCE_ASPECTS = Object.freeze(['16:9', '4:3', '1:1', '3:4', '9:16', '21:9']);
  async function resolveWorkspaceMeta(project, workspace_id) {
    const sa = getSaStore();
    if (!sa) return { aspect_ratio: '16:9', arrangement: null };
    const wsRows = await sa.list('sa_workspaces', { project_id: project, id: workspace_id }).catch(() => []);
    const ws = wsRows?.[0] || null;
    const rawRatio = ws?.aspect_ratio || '16:9';
    const aspect_ratio = SEEDANCE_ASPECTS.includes(rawRatio) ? rawRatio : '16:9';
    return { aspect_ratio, arrangement: ws?.arrangement ?? null };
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
    for (let attempt = 0; attempt < 3; attempt++) {
    /* try-start
      try {
    */ try {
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
      } catch { /* retry or fall back */ }
      if (attempt === 2) break;
      await new Promise(res => setTimeout(res, 1500 * (attempt + 1)));
    }
    /*
      }
      if (typeof providerFetch !== 'function') break;
      await new Promise(res => setTimeout(res, 1200 * (attempt + 1)));
    }
      if (typeof providerFetch !== 'function') break;
      await new Promise(res => setTimeout(res, 1200 * (attempt + 1)));
    }
    */
    return fallbackSvgPng(cleanPrompt, width, height);
  }

  async function composeBoardGrid(frameBytesList, meta = {}) {
    const frames = [];
    for (let i = 0; i < 4; i++) {
      const item = frameBytesList[i] || frameBytesList[frameBytesList.length - 1];
      const isObj = item && typeof item === 'object' && !(item instanceof Uint8Array) && !Buffer.isBuffer(item);
      const img = isObj ? item.image : (item || (await fallbackSvgPng(`Frame ${i + 1}`, 1568, 882)));
      frames.push({
        image: img,
        time_point: isObj ? item.time_point : `tp_${i + 1}`,
        action: isObj ? item.action : `Scene Frame ${i + 1}`,
        verbatim: isObj ? item.verbatim : '',
        dialogue: isObj && Array.isArray(item.dialogue) ? item.dialogue : [],
      });
    }
    return composeDirectorBoardCanvas({
      frames,
      cast: Array.isArray(meta.cast) ? meta.cast : [],
      location: meta.location || null,
    });
  }

  async function buildBoardDirectorAssets(project, board, frameBuffers, { tpById, byId, allLinks }) {
    const frames = [];
    const castIds = [];
    let topLocId = null;
    for (const [idx, tpId] of (board.time_points || []).slice(0, 4).entries()) {
      const tp = tpById.get(tpId) || {};
      const img = frameBuffers[idx] || frameBuffers[frameBuffers.length - 1] || (await fallbackSvgPng(`Frame ${idx + 1}`, 1568, 882));
      for (const cid of tp.cast || []) {
        if (cid && !castIds.includes(cid)) castIds.push(cid);
      }
      if (!topLocId && tp.location) {
        let cur = byId.get(tp.location);
        const seen = new Set();
        while (cur?.fields?.parent && byId.has(cur.fields.parent) && !seen.has(cur.fields.parent)) {
          seen.add(cur.id);
          cur = byId.get(cur.fields.parent);
        }
        topLocId = cur?.id || tp.location;
      }
      const dialogue = (tp.dialogue || []).map(d => {
        const spkNode = d.speaker && byId.has(d.speaker) ? byId.get(d.speaker) : null;
        return {
          ...d,
          speaker: spkNode?.name || d.speaker || 'CHARACTER',
        };
      });
      frames.push({
        image: img,
        time_point: tpId,
        action: tp.action || tp.text || board.beat || '',
        verbatim: tp.text || tp.action || '',
        dialogue,
      });
    }
    const isExtraNode = n => Boolean(n?.fields?.is_group || /customer|door-holder|lingering|patron|crowd|extra/i.test(String(n?.name || n?.id || '')));
    const principalCastIds = castIds.filter(cid => !isExtraNode(byId.get(cid)));
    const activeCastIds = principalCastIds.length ? principalCastIds : castIds;
    const castEntries = [];
    for (const cid of activeCastIds) {
      const cNode = byId.get(cid);
      const link = allLinks.filter(l => l.node === cid && l.role === 'sheet').at(-1)
        || allLinks.filter(l => l.node === cid && (l.role === 'reference' || l.role === 'icon')).at(-1);
      const bytes = link ? await storage.download(keyOf(project, link.media_id)).catch(() => null) : null;
      if (bytes?.length) {
        castEntries.push({ node: cid, name: cNode?.name || cid, media_id: link.media_id, bytes, images: { sheet: bytes } });
      }
    }
    let locationEntry = null;
    if (topLocId) {
      const lNode = byId.get(topLocId);
      const link = allLinks.filter(l => l.node === topLocId && l.role === 'sheet').at(-1)
        || allLinks.filter(l => l.node === topLocId && (l.role === 'reference' || l.role === 'icon')).at(-1);
      const bytes = link ? await storage.download(keyOf(project, link.media_id)).catch(() => null) : null;
      if (bytes?.length) {
        locationEntry = { node: topLocId, name: lNode?.name || board.location || topLocId, media_id: link.media_id, bytes };
      }
    }
    const directorBoardBytes = await composeDirectorBoardCanvas({ frames, cast: castEntries, location: locationEntry });
    return { directorBoardBytes, frames, castEntries, locationEntry };
  }

  async function uploadHiggsfieldImage(bytes) {
    if (typeof providerFetch !== 'function') return null;
    let imgBuf = Buffer.from(bytes);
    /* try-start
      try {
    */ try {
      const meta = await sharp(imgBuf).metadata();
      if ((meta.width && meta.width > 2048) || (meta.height && meta.height > 2048) || imgBuf.length > 8 * 1024 * 1024) {
        imgBuf = await sharp(imgBuf).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
      }
    } catch { /* keep as-is */ }
    const upRes = await providerFetch('https://api.higgsfield.ai/files/generate-upload-url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ content_type: 'image/png' }),
    });
    if (!upRes.ok) return null;
    const upData = await upRes.json().catch(() => null);
    if (!upData?.upload_url || !upData?.public_url) return null;
    const headers = Object.fromEntries(
      Object.entries(upData.upload_headers || {}).filter(([k, v]) => typeof v === 'string' && !/^authorization$/i.test(k))
    );
    const putRes = await fetch(upData.upload_url, {
      method: 'PUT',
      headers: { 'Content-Type': 'image/png', ...headers },
      body: imgBuf,
      signal: AbortSignal.timeout(60_000),
    });
    await putRes.body?.cancel?.().catch(() => {});
    if (!putRes.ok) return null;
    return upData.public_url;
  }

  async function generateBoardVideoPrompt({ board, directorBoardBytes, frames, castEntries, locationEntry, durationSec = 15, workspace_aspect_ratio = '16:9' }) {
    const count = Math.max(1, frames.length);
    const allowed_dialogue = [];
    const boardWindows = frames.map((f, idx) => {
      const t0 = Math.round((idx * durationSec) / count);
      const t1 = idx === count - 1 ? durationSec : Math.round(((idx + 1) * durationSec) / count);
      const window = `${t0}-${t1}s`;
      for (const d of f.dialogue || []) {
        if (d.line) allowed_dialogue.push({ window, speaker: d.speaker, delivery: d.delivery || 'on_camera', line: d.line });
      }
      return {
        window,
        verbatim: f.verbatim,
        action: f.action,
        dialogue: f.dialogue || [],
        location: locationEntry?.name || board.location || 'Scene',
      };
    });
    const fallbackBeats = boardWindows.map(w => {
      const act = subtractDialogue(w.action, w.dialogue) || subtractDialogue(w.verbatim, w.dialogue) || w.action || w.verbatim || '';
      const dlg = (w.dialogue || []).map(d => `${d.speaker || 'Character'} speaks aloud: "${d.line}"`).join(' ');
      return `${w.window}: ${act}${dlg ? ' ' + dlg : ''}`.trim();
    }).join(' ');

    if (typeof providerFetch !== 'function') return fallbackBeats;
    /* try-start
      try {
    */ try {
      const smallBoard = await sharp(Buffer.from(directorBoardBytes)).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
      const slicesPayload = {
        location_name: locationEntry?.name || board.location || 'Scene',
        workspace_aspect_ratio,
        board: boardWindows,
        allowed_dialogue,
        cast: castEntries.map(c => c.name),
      };
      const r = await providerFetch('https://api.openai.com/v1/responses', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model: 'gpt-6-luna',
          reasoning: { effort: 'medium' },
          instructions: VIDEO_PROMPT_V2_INSTRUCTIONS,
          input: [{
            role: 'user',
            content: [
              { type: 'input_text', text: JSON.stringify(slicesPayload) },
              { type: 'input_image', image_url: 'data:image/png;base64,' + smallBoard.toString('base64'), detail: 'high' },
            ],
          }],
          max_output_tokens: 2500,
        }),
      });
      if (r.ok) {
        const data = await r.json().catch(() => null);
        const rawText = (data?.output ?? [])
          .filter(o => o?.type === 'message')
          .flatMap(o => o.content ?? [])
          .filter(c => c?.type === 'output_text')
          .map(c => c.text)
          .join('\n')
          .replace(/```/g, ' ')
          .replace(/\*\*|__|^#+\s*/gm, '')
          .replace(/\s+/g, ' ')
          .trim()
          .slice(0, 1600);
        if (rawText) return rawText;
      }
    } catch { /* fall back to deterministic beats */ }
    return fallbackBeats;
  }

  async function generateSeedanceVideoClip({
    directorBoardBytes,
    locationEntry,
    castEntries = [],
    videoPromptText,
    styleLine,
    durationSec = 15,
    aspectRatio = '16:9',
  }) {
    if (typeof providerFetch !== 'function') return null;
    /* try-start
      try {
    */ try {
      const image_urls = [];
      const labels = [];
      const boardUrl = await uploadHiggsfieldImage(directorBoardBytes);
      if (boardUrl) {
        image_urls.push(boardUrl);
        labels.push('Director Board');
      }
      if (locationEntry?.bytes) {
        const locUrl = await uploadHiggsfieldImage(locationEntry.bytes);
        if (locUrl) {
          image_urls.push(locUrl);
          labels.push(`Location Reference Sheet (${locationEntry.name})`);
        }
      }
      for (const c of castEntries.slice(0, 4)) {
        if (!c?.bytes) continue;
        const cUrl = await uploadHiggsfieldImage(c.bytes);
        if (cUrl) {
          image_urls.push(cUrl);
          labels.push(`Cast Reference Sheet (${c.name})`);
        }
      }
      if (!image_urls.length) return null;
      const refHeader = labels.map((lbl, idx) => `[Image${idx + 1}] is the ${lbl}.`).join(' ');
      const fullPrompt = [
        'Spoken acting lip-sync performance: synchronize natural conversational mouth articulation, consonants, and facial micro-expressions to the spoken dialogue.',
        refHeader,
        videoPromptText,
        styleLine,
      ].filter(Boolean).join(' ').slice(0, 2000);

      const duration = Math.min(30, Math.max(4, Math.round(Number(durationSec) || 15)));
      const subRes = await providerFetch('https://api.higgsfield.ai/bytedance/seedance-2.5/reference-to-video', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'Idempotency-Key': randomUUID(),
        },
        body: JSON.stringify({
          prompt: fullPrompt,
          duration,
          resolution: '480p',
          aspect_ratio: SEEDANCE_ASPECTS.includes(aspectRatio) ? aspectRatio : '16:9',
          bitrate_mode: 'standard',
          generate_audio: true,
          image_urls,
        }),
      });
      if (!subRes.ok) return null;
      const subData = await subRes.json().catch(() => null);
      const requestId = subData?.request_id;
      if (typeof requestId !== 'string' || !/^[0-9a-f-]{36}$/i.test(requestId)) return null;
      emit(`seedance_submitted_${requestId}`);

      const deadline = Date.now() + 8 * 60 * 1000;
      const terminal = new Set(['completed', 'failed', 'nsfw', 'canceled', 'cancelled']);
      while (Date.now() < deadline) {
        await new Promise(r => setTimeout(r, 4000));
        const stRes = await providerFetch(`https://api.higgsfield.ai/requests/${requestId}/status`, {
          method: 'GET',
          headers: { Accept: 'application/json' },
        }).catch(() => null);
        if (!stRes || !stRes.ok) continue;
        const stData = await stRes.json().catch(() => null);
        const status = String(stData?.status || '').toLowerCase();
        if (status === 'completed') {
          const videoUrl = stData?.video?.url || stData?.results?.[0]?.url;
          if (typeof videoUrl === 'string' && /^https?:\/\//i.test(videoUrl)) {
            const vidRes = await fetch(videoUrl, { signal: AbortSignal.timeout(90_000) });
            if (vidRes.ok) {
              return {
                bytes: new Uint8Array(await vidRes.arrayBuffer()),
                request_id: requestId,
                prompt: fullPrompt,
                model: 'seedance_2_5',
              };
            }
          }
          return null;
        }
        if (terminal.has(status)) return null;
      }
    } catch { /* fall back to local clip renderer */ }
    return null;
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
    /* try-start
      try {
    */ try {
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
        /* try-start
      try {
    */ try {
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

  const CAST_CELL_SHOTS = Object.freeze({
    front: 'a full-body FRONT view, standing, neutral pose, arms relaxed, the whole figure from head to feet in frame, on a soft white-to-grey studio gradient',
    portrait: 'a three-quarter face portrait, head and shoulders, on pure white studio background',
    back: 'a full-body BACK view, standing in neutral pose, the whole figure from head to feet in frame seen from behind, on a soft white-to-grey studio gradient',
    eyes: 'an extreme close-up of both eyes, level and centered across the middle of the frame, from brow to cheekbone',
    profile_left: 'the head in strict 90-degree LEFT profile, facing left, head and neck, on a soft white-to-grey studio gradient',
    profile_right: 'the head in strict 90-degree RIGHT profile, facing right, head and neck, on a soft white-to-grey studio gradient',
    back_head: 'the back of the head seen from directly behind, head and neck, the face not visible, on a soft white-to-grey studio gradient',
  });

  function formatCharacterProfile(node = {}, castOverride = null) {
    const f = { ...(node.fields || {}), ...(castOverride && typeof castOverride === 'object' ? castOverride : {}) };
    const overrideNote = typeof castOverride === 'string' ? castOverride.trim() : (castOverride?.note || castOverride?.description || '');
    const name = cleanLine(node.name || node.id || 'Character');
    const age = cleanLine(f.age || 'Adult');
    const marksList = Array.isArray(f.marks) ? f.marks.map(cleanLine).filter(Boolean) : (f.marks ? [cleanLine(f.marks)] : []);
    const mark = marksList.join('; ');
    const appearanceParts = [
      f.gender,
      f.age ? `Age ${f.age}` : '',
      f.height,
      f.build,
      f.face,
      f.hair_color ? `Hair: ${f.hair_color}` : '',
      f.eyes ? `Eyes: ${f.eyes}` : '',
      f.skin ? `Skin: ${f.skin}` : '',
      mark ? `Distinguishing features: ${mark}` : '',
      f.description,
      overrideNote,
    ].map(cleanLine).filter(Boolean);
    const appearance = appearanceParts.length ? appearanceParts.join('. ') : cleanLine(f.appearance || 'Lead character');
    const wardrobe = cleanLine(f.wardrobe || 'Everyday practical clothing');
    const summaryParts = [
      f.age ? `${f.age}` : '',
      f.gender,
      f.build,
      f.hair_color,
      f.face,
      f.eyes,
      mark,
      f.wardrobe ? `wearing ${f.wardrobe}` : '',
      overrideNote,
    ].map(cleanLine).filter(Boolean);
    const summary = `${name} (${summaryParts.length ? summaryParts.join(', ') : appearance})`;
    return { name, age, appearance, wardrobe, mark, summary };
  }

  function formatLocationProfile(node = {}, byId = new Map()) {
    const f = node.fields || {};
    const parentNode = f.parent && byId.has(f.parent) ? byId.get(f.parent) : null;
    const listStr = k => [].concat(f[k] ?? []).map(v => (typeof v === 'string' ? v : [v?.name, v?.description, v?.state].filter(Boolean).join(': '))).map(cleanLine).filter(Boolean);
    const contents = [
      f.interior_exterior,
      f.description,
      f.appearance,
      f.architecture ? `Architecture: ${f.architecture}` : '',
      f.era ? `Era: ${f.era}` : '',
      ...listStr('fixtures'),
      ...listStr('props'),
      ...listStr('objects'),
      ...listStr('sublocations'),
      f.layout_notes || f.layout,
      parentNode ? `Parent environment (${parentNode.name}): ${cleanLine(parentNode.fields?.description || parentNode.fields?.appearance || '')}` : '',
    ].map(cleanLine).filter(Boolean);
    return {
      name: cleanLine(node.name || node.id || 'Location'),
      contents: [...new Set(contents)].join('. '),
    };
  }

  async function generateCastTurnaroundSheet(profile, styleLine) {
    const cellPrompt = piece => [
      `One picture of ONE character, ${profile.name}: ${CAST_CELL_SHOTS[piece]}. A single view of one person only, never a second figure or a second view.`,
      `Character: ${profile.appearance}. Age ${profile.age}. Wearing ${profile.wardrobe}.`,
      profile.mark ? `Notable mark: ${profile.mark}.` : '',
      'Even neutral studio light. No text, labels, numbers, borders or watermarks.',
      `Match the art style, palette and rendering: ${styleLine}`,
    ].filter(Boolean).join('\n');

    const specs = [
      { piece: 'front', box: CAST_CELLS.front, aspect_ratio: '9:16' },
      { piece: 'back', box: CAST_CELLS.back, aspect_ratio: '9:16' },
      { piece: 'portrait', box: CAST_CELLS.icon, aspect_ratio: '1:1' },
      { piece: 'eyes', box: CAST_CELLS.eyes, aspect_ratio: '16:9' },
      { piece: 'profile_left', box: CAST_CELLS.profile_left, aspect_ratio: '4:3' },
      { piece: 'profile_right', box: CAST_CELLS.profile_right, aspect_ratio: '4:3' },
      { piece: 'back_head', box: CAST_CELLS.back_head, aspect_ratio: '4:3' },
    ];
    const generated = await Promise.all(specs.map(async s => {
      const raw = await generateLocalImage({ prompt: cellPrompt(s.piece), aspect_ratio: s.aspect_ratio, width: s.box.w, height: s.box.h });
      const fitted = await sharp(Buffer.from(raw)).resize(s.box.w, s.box.h, { fit: 'cover', position: 'centre' }).png().toBuffer();
      return { ...s, buf: fitted };
    }));
    const layers = generated.map(g => ({ input: g.buf, left: g.box.x, top: g.box.y }));
    layers.push({ input: Buffer.from(castLinesSvg(profile.name)), left: 0, top: 0 });
    const sheetBuf = await sharp({ create: { width: CAST_GUIDE_LINES.width, height: CAST_GUIDE_LINES.height, channels: 3, background: '#fff' } })
      .composite(layers)
      .png()
      .toBuffer();
    const portraitEntry = generated.find(g => g.piece === 'portrait');
    return {
      sheetBytes: new Uint8Array(sheetBuf),
      iconBytes: new Uint8Array(portraitEntry ? portraitEntry.buf : sheetBuf),
    };
  }

  async function syncSaNodeMedia(project, nodeId, patchFields = {}) {
    const sa = getSaStore();
    if (!sa) return;
    /* try-start
      try {
    */ try {
      const rows = await sa.list('sa_nodes', { project_id: project, id: nodeId });
      if (rows?.[0]) {
        const nextFields = { ...(rows[0].fields || {}), ...patchFields };
        if (typeof sa.put === 'function') await sa.put('sa_nodes', { ...rows[0], fields: nextFields, updated_at: new Date().toISOString() });
        else if (typeof sa.bulkUpsert === 'function') await sa.bulkUpsert('sa_nodes', [{ ...rows[0], fields: nextFields, updated_at: new Date().toISOString() }]);
      }
    } catch { /* ignore if saStore unavailable */ }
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
      var [corrRow] = await db.select('local_workspace_corrections', { project_id: project, workspace_id }).catch(() => []);
      const castCorr = corrRow?.corrections?.cast || {};
      const allMedia = await db.select('local_media', { project_id: project }).catch(() => []);
      const mediaById = new Map(allMedia.map(m => [m.media_id, m]));
      const force = args.force === true;
      const filterNodes = Array.isArray(args.nodes) && args.nodes.length ? new Set(args.nodes) : null;
      const targetNodes = nodes.filter(n => (!filterNodes || filterNodes.has(n.id)) && (n.kind === 'characters' || (n.kind === 'locations' && (!n.fields?.parent || n.fields?.room_matters === true))) && !n.fields?.alias_of);
      for (const n of targetNodes) {
        const nodeLinks = existingLinks.filter(l => l.node === n.id);
        const sheetLink = nodeLinks.filter(l => l.role === 'sheet').at(-1);
        const refLink = nodeLinks.filter(l => l.role === 'reference' || l.role === 'icon' || l.role === 'sheet').at(-1);
        const sheetMeta = sheetLink ? mediaById.get(sheetLink.media_id) : null;
        const hasTurnaroundSheet = Boolean(sheetMeta && sheetMeta.width === CAST_GUIDE_LINES.width && sheetMeta.height === CAST_GUIDE_LINES.height);
        let media_id = null;
        if (n.kind === 'characters') {
          if (!force && ((waveKind === 'cover' && refLink?.media_id) || (waveKind === 'references' && hasTurnaroundSheet))) {
            media_id = (waveKind === 'references' ? sheetLink?.media_id : refLink?.media_id) ?? null;
          }
          if (!media_id) {
            const profile = formatCharacterProfile(n, castCorr[n.id] || castCorr[n.name]);
            const { sheetBytes, iconBytes } = await generateCastTurnaroundSheet(profile, styleLine);
            const runSuffix = force ? '_' + randomBytes(4).toString('hex') : '';
            const savedIcon = await store({
              project_id: project,
              kind: 'cast',
              filename: `${n.id}_icon.png`,
              mime_type: 'image/png',
              width: CAST_CELLS.icon.w,
              height: CAST_CELLS.icon.h,
              bytes: iconBytes,
              idempotency_key: `icon_747_${project}_${n.id}${runSuffix}`,
            });
            const savedSheet = await store({
              project_id: project,
              kind: 'cast',
              filename: `${n.id}_turnaround_sheet.png`,
              mime_type: 'image/png',
              width: CAST_GUIDE_LINES.width,
              height: CAST_GUIDE_LINES.height,
              bytes: sheetBytes,
              idempotency_key: `turnaround_2048_${project}_${n.id}${runSuffix}`,
            });
            media_id = savedSheet.media_id;
            await recordLink({ project, node: n.id, media_id: savedIcon.media_id, role: 'icon', workspace_id, rebase: true });
            await recordLink({ project, node: n.id, media_id: savedIcon.media_id, role: 'reference', workspace_id, rebase: true });
            await syncSaNodeMedia(project, n.id, { sheet: savedSheet.media_id, icon: savedIcon.media_id, reference: savedIcon.media_id });
          }
        } else {
          media_id = !force ? (sheetLink?.media_id ?? refLink?.media_id ?? null) : null;
          if (!media_id) {
            const locProf = formatLocationProfile(n, byId);
            const prompt = `Full-environment top-down orthographic map grounded in its continuous surrounding world. Dollhouse cutaway seen from exactly 90 degrees above: ${locProf.name}, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: ${locProf.contents}. Neutral overcast light, no shadows, no people, no labels. ${styleLine}`;
            const png = await generateLocalImage({ prompt, aspect_ratio: '16:9', width: 1280, height: 720 });
            const runSuffix = force ? '_' + randomBytes(4).toString('hex') : '';
            const saved = await store({
              project_id: project,
              kind: 'locations',
              filename: `${n.id}_sheet.png`,
              mime_type: 'image/png',
              bytes: png,
              idempotency_key: `loc_topdown_${project}_${n.id}${runSuffix}`,
            });
            media_id = saved.media_id;
            await recordLink({ project, node: n.id, media_id, role: 'reference', workspace_id, rebase: true });
            await syncSaNodeMedia(project, n.id, { sheet: media_id, reference: media_id });
          }
        }
        const slot = n.kind === 'characters' ? 'cast_turnaround_front' : (n.fields?.parent ? null : 'location_final');
        await recordLink({ project, node: n.id, media_id, role: 'sheet', slot, workspace_id });
        items.push({ key: `${n.id}:${slot}`, item: `${n.id}:${slot}`, node: n.id, label: n.name || n.id, role: 'sheet', media_id, status: 'complete', credits: 0 });
      }
      if (false) {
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
      }
    } else if (waveKind === 'storyboards' || waveKind === 'rebuild') {
      const allBoards = await resolveBoardsForWorkspace(project, workspace_id);
      const filterBoards = Array.isArray(args.board_ids) && args.board_ids.length ? new Set(args.board_ids) : null;
      const boards = filterBoards ? allBoards.filter(b => filterBoards.has(b.id)) : allBoards;
      const force = args.force === true || waveKind === 'rebuild';
      if (false) {
      const boards = await resolveBoardsForWorkspace(project, workspace_id);
      }
      const { aspect_ratio: wsAspect } = await resolveWorkspaceMeta(project, workspace_id);
      var [corrRow] = await db.select('local_workspace_corrections', { project_id: project, workspace_id }).catch(() => []);
      const castCorr = corrRow?.corrections?.cast || {};
      var [corrRow] = await db.select('local_workspace_corrections', { project_id: project, workspace_id }).catch(() => []);
      const generalNotes = Array.isArray(corrRow?.corrections?.general) ? corrRow.corrections.general.join('; ') : '';
      const allLinks = await db.select('node_media_links', { project_id: project });
      for (const b of boards) {
        const boardContextLines = (b.time_points || []).slice(0, 4).map((cid, i) => {
          const ctp = tpById.get(cid) || {};
          return `TP ${i + 1} — ${cid}: ${ctp.text || ctp.action || ''}${ctp.action ? `\nAction: ${ctp.action}` : ''}\nDialogue: ${JSON.stringify(ctp.dialogue || [])}`;
        }).join('\n');
        const frameBuffers = [];
        for (const [idx, tpId] of (b.time_points || []).slice(0, 4).entries()) {
          const tp = tpById.get(tpId) || {};
          const locNode = tp.location ? byId.get(tp.location) : null;
          const parentLocNode = locNode?.fields?.parent ? byId.get(locNode.fields.parent) : null;
          const locDesc = [parentLocNode?.name, locNode?.name, locNode?.fields?.description, parentLocNode?.fields?.description].filter(Boolean).join(' — ');
          const isExtraCast = c => Boolean(c?.fields?.is_group || /customer|door-holder|lingering|patron|crowd|extra/i.test(String(c?.name || c?.id || '')));
          const rawActionText = String(tp.action || tp.text || b.beat || `Scene moment ${idx + 1}`);
          const speakerIds = new Set((tp.dialogue || []).map(d => d.speaker).filter(Boolean));
          const allTpCast = (tp.cast || []).map(cid => byId.get(cid)).filter(Boolean);
          const mentionedCast = allTpCast.filter(c => speakerIds.has(c.id) || speakerIds.has(c.name) || rawActionText.toLowerCase().includes(String(c.name || '').split(' ')[0].toLowerCase()));
          const nonExtraCast = allTpCast.filter(c => !isExtraCast(c));
          const activeCastNodes = (mentionedCast.length ? mentionedCast.filter(c => !isExtraCast(c)) : nonExtraCast).slice(0, 3);
          const finalCastNodes = activeCastNodes.length ? activeCastNodes : (nonExtraCast.length ? nonExtraCast.slice(0, 3) : allTpCast.slice(0, 2));
          const castDesc = finalCastNodes.map(c => formatCharacterProfile(c, castCorr[c.id] || castCorr[c.name]).summary).join('; ');
          const actionDesc = tp.action || tp.text || b.beat || `Scene moment ${idx + 1}`;
          const orderedStory = `ORDERED BOARD STORY CONTEXT (in source order):\n${boardContextLines}\nCURRENT FRAME: ${tpId}`;
          const correction = generalNotes ? `PERSON'S REVIEW CORRECTION (story task data for this frame): ${generalNotes}` : '';
          const cleanAction = subtractDialogue(rawActionText, tp.dialogue).replace(/\b(?:INT|EXT)\.\s+[A-Z0-9\s/-]+-\s*(?:DAY|NIGHT|MORNING|AFTERNOON|EVENING|CONTINUOUS)\b/g, '').trim() || rawActionText;
          const prompt = [`${wsAspect} cinematic movie frame (${styleLine}). Setting: ${locDesc || b.location}. Characters in shot: ${castDesc || 'cinematic staging'}. Scene action: ${cleanAction}. Candid natural film acting in motion, characters interacting naturally in the scene (never posing in a line or staring at the camera).`, correction, 'Photorealistic 35mm anamorphic film still, dramatic lighting, completely clean frame with zero text, zero captions, zero labels, and zero watermarks.'].filter(Boolean).join(' ');
          const runSuffix = force ? '_' + randomBytes(4).toString('hex') : '';
          const frameIdem = `frame_${project}_${workspace_id}_${b.id}_${tpId}${runSuffix}`;
          // existingFrame resolved below
          const [existingFrame] = await db.select('local_media', { project_id: project, idempotency_key: frameIdem }).catch(() => []);
          const latestFrameLink = !force ? allLinks.filter(l => l.node === tpId && l.role === 'frame').at(-1) : null;
          let png = latestFrameLink ? await storage.download(keyOf(project, latestFrameLink.media_id)).catch(() => null) : (existingFrame ? await storage.download(keyOf(project, existingFrame.media_id)).catch(() => null) : null);
          if (!png?.length) {
            png = await generateLocalImage({ prompt, aspect_ratio: wsAspect, width: 1280, height: 720 });
          }
          frameBuffers.push(png);
          const savedFrame = await store({
            project_id: project,
            kind: 'storyboard',
            filename: `${b.id}_${tpId}.png`,
            mime_type: 'image/png',
            bytes: png,
            idempotency_key: frameIdem,
          });
          await recordLink({ project, node: tpId, media_id: savedFrame.media_id, role: 'frame', slot: 'storyboard_frame', time_point: tpId, workspace_id, label: `${b.id}:${tpId}` });
          items.push({ key: `${b.id}:${tpId}`, item: `${b.id}:${tpId}`, board: b.id, time_point: tpId, label: `${b.id} · ${tpId}`, role: 'frame', media_id: savedFrame.media_id, status: 'complete', credits: 0 });
        }
        if (frameBuffers.length) {
          const { directorBoardBytes, locationEntry } = await buildBoardDirectorAssets(project, b, frameBuffers, { tpById, byId, allLinks });
          const savedGrid = await store({
            project_id: project,
            kind: 'storyboard',
            filename: `${b.id}_director_board.png`,
            mime_type: 'image/png',
            width: BOARD.width,
            height: BOARD.height,
            bytes: directorBoardBytes,
            idempotency_key: `director_board_5040_${project}_${workspace_id}_${b.id}${(force || args.recompose_boards === true) ? '_' + randomBytes(4).toString('hex') : ''}`,
          });
          const anchorTp = b.time_points?.[0] || null;
          for (const tpId of (b.time_points || []).slice(0, 4)) {
            await recordLink({ project, node: tpId, media_id: savedGrid.media_id, role: 'board', slot: 'director_board', time_point: tpId, workspace_id, label: `${b.id} Director Board (5040x2160)` });
          }
          if (locationEntry?.node) {
            await recordLink({ project, node: locationEntry.node, media_id: savedGrid.media_id, role: 'board', slot: 'director_board', time_point: anchorTp, workspace_id, label: `${b.id} Director Board (5040x2160)` });
          }
          items.push({
            key: `${b.id}:board`,
            item: `${b.id}:board`,
            board: b.id,
            time_point: anchorTp,
            label: `${b.id} (5040×2160 Director Board)`,
            role: 'board',
            slot: 'director_board',
            media_id: savedGrid.media_id,
            width: BOARD.width,
            height: BOARD.height,
            url: `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(savedGrid.media_id)}`,
            status: 'complete',
            credits: 0,
          });
        }
      }
    } else if (waveKind === 'output') {
      const boards = await resolveBoardsForWorkspace(project, workspace_id);
      if (false) {
      const boards = await resolveBoardsForWorkspace(project, workspace_id);
      }
      const { aspect_ratio: wsAspect } = await resolveWorkspaceMeta(project, workspace_id);
      var [corrRow] = await db.select('local_workspace_corrections', { project_id: project, workspace_id }).catch(() => []);
      const castCorr = corrRow?.corrections?.cast || {};
      const allLinks = await db.select('node_media_links', { project_id: project });
      const boardResults = await Promise.all(boards.map(async b => {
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
        const { directorBoardBytes, frames, castEntries, locationEntry } = await buildBoardDirectorAssets(project, b, frameBuffers, { tpById, byId, allLinks });
        const savedDirectorBoard = await store({
          project_id: project,
          kind: 'storyboard',
          filename: `${b.id}_director_board.png`,
          mime_type: 'image/png',
          width: BOARD.width,
          height: BOARD.height,
          bytes: directorBoardBytes,
          idempotency_key: `director_board_5040_${project}_${workspace_id}_${b.id}`,
        });
        const anchorTp = b.time_points?.[0] || null;
        for (const tpId of (b.time_points || []).slice(0, 4)) {
          await recordLink({ project, node: tpId, media_id: savedDirectorBoard.media_id, role: 'board', slot: 'director_board', time_point: tpId, workspace_id, label: `${b.id} Director Board (5040x2160)` });
        }
        const durationSec = Number(b.duration_sec) || 15;
        const videoPromptText = await generateBoardVideoPrompt({
          board: b,
          directorBoardBytes,
          frames,
          castEntries,
          locationEntry,
          durationSec,
          workspace_aspect_ratio: wsAspect,
        });
        let seedanceClip = await generateSeedanceVideoClip({
          directorBoardBytes,
          locationEntry,
          castEntries,
          videoPromptText,
          styleLine,
          durationSec,
          aspectRatio: wsAspect,
        });
        let mp4Bytes = seedanceClip?.bytes ?? null;
        if (!mp4Bytes?.length) {
          const locNode = b.location && byId.has(b.location) ? byId.get(b.location) : null;
          const boardTitle = `${b.id.replace('_', ' ')} · ${locNode?.name || b.location || 'Scene'}`;
          const spokenLine = spokenParts.join(' ') || b.beat || '';
          mp4Bytes = await renderBoardVideoClip({
            frameBuffers,
            captions,
            spokenLine,
            boardTitle,
            durationSec,
            boardOrder: Number(b.order) || 1,
          });
        }
        const savedClip = await store({
          project_id: project,
          kind: 'video',
          filename: `${b.id}_clip.mp4`,
          mime_type: 'video/mp4',
          width: 1280,
          height: 720,
          duration_ms: durationSec * 1000,
          bytes: mp4Bytes,
          idempotency_key: `clip_${project}_${workspace_id}_${b.id}_${wave_id}`,
        });
        if (anchorTp) {
          await recordLink({ project, node: anchorTp, media_id: savedClip.media_id, role: 'clip', slot: 'clip', time_point: anchorTp, workspace_id, label: b.id });
        }
        return {
          key: `${b.id}:clip`,
          item: `${b.id}:clip`,
          board: b.id,
          time_point: anchorTp,
          label: `${b.id} (${durationSec}s ${seedanceClip ? 'Seedance 2.5 AI' : 'trailer'} clip)`,
          role: 'clip',
          media_id: savedClip.media_id,
          director_board_media_id: savedDirectorBoard.media_id,
          video_prompt: videoPromptText,
          model: seedanceClip?.model || 'ffmpeg_fallback',
          request_id: seedanceClip?.request_id || null,
          url: `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(savedClip.media_id)}`,
          status: 'complete',
          credits: 0,
        };
      }));
      items.push(...boardResults);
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
    const { timePoints, byId } = await hydrateStoryContext(project);
    const tpById = new Map(timePoints.map(t => [t.id, t]));
    const allLinks = await db.select('node_media_links', { project_id: project });
    const frameBuffers = [];
    for (const tpId of (board.time_points || []).slice(0, 4)) {
      const link = allLinks.filter(l => l.node === tpId && l.role === 'frame').at(-1);
      const bytes = link ? await storage.download(keyOf(project, link.media_id)).catch(() => null) : null;
      if (bytes?.length) frameBuffers.push(bytes);
    }
    const { directorBoardBytes, locationEntry } = await buildBoardDirectorAssets(project, board, frameBuffers, { tpById, byId, allLinks });
    const saved = await store({
      project_id: project,
      kind: 'storyboard',
      filename: `${board.id}_director_board.png`,
      mime_type: 'image/png',
      width: BOARD.width,
      height: BOARD.height,
      bytes: directorBoardBytes,
      idempotency_key: `director_board_5040_${project}_${workspace_id}_${board.id}`,
    });
    const anchorTp = board.time_points?.[0] || null;
    for (const tpId of (board.time_points || []).slice(0, 4)) {
      await recordLink({ project, node: tpId, media_id: saved.media_id, role: 'board', slot: 'director_board', time_point: tpId, workspace_id, label: `${board.id} Director Board (5040x2160)` });
    }
    if (locationEntry?.node) {
      await recordLink({ project, node: locationEntry.node, media_id: saved.media_id, role: 'board', slot: 'director_board', time_point: anchorTp, workspace_id, label: `${board.id} Director Board (5040x2160)` });
    }
    return {
      project_id: project,
      workspace_id,
      board: board.id,
      media_id: saved.media_id,
      width: BOARD.width,
      height: BOARD.height,
      url: `http://127.0.0.1:${port}/dev-storage/local/${encodeURIComponent(project)}/${encodeURIComponent(saved.media_id)}`,
      status: 'ready',
    };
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
    /* try-start
      try {
    */ try {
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
        '-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-r:v', '24', '-vsync', 'cfr',
        '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart',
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
