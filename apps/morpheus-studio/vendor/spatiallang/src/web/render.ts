import { personTagPx, tagFontPx, tagTextOf } from './tag_text.js';
import { evalRig, lensFor, rigTrajectory, sortedKeys, summarizeRig, type CameraRig } from '../core/camera_rigs.js';
import { formatCalloutCode, parseCalloutCode } from '../core/schema.js';
import { defaultDistance, RIG_VIEWS, viewOffset, type RigView, type SubjectKind } from './cameras.js';
import type { Shot, WorldViewport } from './viewport3d.js';
import {
  collapseLegendRows,
  prioritizeOverlayCandidates,
  type LegendEntryInput,
  type OverlayCandidate,
} from './label_policy.js';

/** Frames a thing must be seen before it joins the key, frames it stays after it is lost, badge easing */
const TAG_SHOW_AFTER = 3;
const TAG_HOLD = 6;
const TAG_GLIDE = 0.45;

export interface TagBadge {
  n: number;
  code: string;
  id: string;
  x: number;
  y: number;
  person: boolean;
  kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
  label: string;
  descriptor?: string;
  semanticId?: string;
}

export interface TagKeyItem {
  n: number;
  code: string;
  id: string;
  kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
  label: string;
  description: string;
  descriptor?: string;
  semanticId?: string;
  person: boolean;
}

class TagLegend {
  private readonly byId = new Map<
    string,
    {
      n: number;
      code: string;
      id: string;
      label: string;
      kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
      description: string;
      descriptor?: string;
      semanticId?: string;
      ids: Set<string>;
      frames: number;
    }
  >();
  readonly frames: Array<{ t: number; tags: number[]; codes: string[] }> = [];
  private readonly live = new Map<
    string,
    {
      n: number;
      code: string;
      id: string;
      person: boolean;
      kind: 'person' | 'vehicle' | 'object' | 'building' | 'brush';
      label: string;
      descriptor?: string;
      semanticId?: string;
      seen: number;
      gone: number;
      x: number;
      y: number;
    }
  >();
  private fresh = true;
  private usedCodes = new Set<string>();
  private nextCodeIdx = 0;

  private allocateCode(preferred?: string): string {
    if (preferred && /^[A-Z]\d{3}$/.test(preferred) && !this.usedCodes.has(preferred)) {
      this.usedCodes.add(preferred);
      return preferred;
    }
    while (this.usedCodes.has(formatCalloutCode(this.nextCodeIdx))) {
      this.nextCodeIdx++;
    }
    const code = formatCalloutCode(this.nextCodeIdx++);
    this.usedCodes.add(code);
    return code;
  }

  /** A new shot: forget what the last one showed */
  cut() {
    this.live.clear();
    this.fresh = true;
  }

  /** Pick this frame's surface callout tags and return the badges to paint */
  frame(t: number, candidates: any[]): TagBadge[] {
    // Every item in view gets its tag; there is no budget and no limit on repeats
    const kept = prioritizeOverlayCandidates(candidates as OverlayCandidate[]);
    const seenNow = new Set<string>();

    for (const c of kept) {
      const entityId = String(c.id || c.semanticId || `item_${this.byId.size + 1}`);
      const kind = (c.kind || 'object') as 'person' | 'vehicle' | 'object' | 'building' | 'brush';
      const label = String(c.label || entityId).replace(/\s*×\d+$/, '');
      const desc = String(c.descriptor ?? c.description ?? '').trim();

      let e = this.byId.get(entityId);
      if (!e) {
        const code = this.allocateCode(c.code);
        const parsedIdx = parseCalloutCode(code);
        const n = parsedIdx >= 0 ? parsedIdx + 1 : this.byId.size + 1;
        e = {
          n,
          code,
          id: entityId,
          label,
          kind,
          description: desc,
          descriptor: desc || undefined,
          semanticId: c.semanticId,
          ids: new Set([entityId]),
          frames: 0,
        };
        this.byId.set(entityId, e);
      } else if (desc && !e.description) {
        e.description = desc;
        e.descriptor = desc;
      }
      e.frames++;
      for (const id of c.memberIds ?? [entityId]) e.ids.add(id);

      const pt = c.proj ?? { x: Number(c.x ?? 0), y: Number(c.y ?? 0) };
      let L = this.live.get(entityId);
      if (!L) {
        L = {
          n: e.n,
          code: e.code,
          id: entityId,
          person: kind === 'person',
          kind,
          label: e.label,
          descriptor: e.descriptor,
          semanticId: e.semanticId,
          seen: this.fresh ? TAG_SHOW_AFTER : 0,
          gone: 0,
          x: pt.x,
          y: pt.y,
        };
        this.live.set(entityId, L);
      } else {
        L.x = L.x + (pt.x - L.x) * TAG_GLIDE;
        L.y = L.y + (pt.y - L.y) * TAG_GLIDE;
      }
      L.seen++;
      L.gone = 0;
      seenNow.add(entityId);
    }

    for (const [id, L] of this.live) {
      if (seenNow.has(id)) continue;
      if (++L.gone > TAG_HOLD) this.live.delete(id);
    }
    this.fresh = false;

    const badges: TagBadge[] = [];
    for (const L of this.live.values()) {
      if (L.seen < TAG_SHOW_AFTER) continue;
      badges.push({
        n: L.n,
        code: L.code,
        id: L.id,
        x: L.x,
        y: L.y,
        person: L.person,
        kind: L.kind,
        label: L.label,
        descriptor: L.descriptor,
        semanticId: L.semanticId,
      });
    }
    badges.sort((a, b) => a.n - b.n);
    this.frames.push({
      t: +t.toFixed(3),
      tags: [...new Set(badges.map((b) => b.n))],
      codes: [...new Set(badges.map((b) => b.code))],
    });
    return badges;
  }

  /** Name, code, and descriptor of each number, for the on-frame key */
  describe(n: number): TagKeyItem | null {
    for (const e of this.byId.values()) {
      if (e.n === n) {
        return {
          n: e.n,
          code: e.code,
          id: e.id,
          kind: e.kind,
          label: e.label,
          description: e.description,
          descriptor: e.descriptor,
          semanticId: e.semanticId,
          person: e.kind === 'person',
        };
      }
    }
    return null;
  }

  entries() {
    return [...this.byId.values()]
      .sort((a, b) => a.n - b.n)
      .map((e) => ({
        n: e.n,
        code: e.code,
        id: e.id,
        label: e.label,
        kind: e.kind,
        description: e.description,
        descriptor: e.descriptor ?? e.description,
        semanticId: e.semanticId,
        ids: [...e.ids],
        framesVisible: e.frames,
      }));
  }

  /** Collapsed legend rows where identical (label + descriptor) props share a single row */
  collapsedRows(subset?: LegendEntryInput[]) {
    const source: LegendEntryInput[] =
      subset ??
      this.entries().map((e) => ({
        code: e.code,
        id: e.id,
        kind: e.kind,
        label: e.label,
        descriptor: e.descriptor,
        semanticId: e.semanticId,
        framesVisible: e.framesVisible,
      }));
    return collapseLegendRows(source);
  }

  /** Prompt-ready legend text with deduplicated descriptor rows (`A001..Z999`) */
  text(title: string) {
    const rows = this.collapsedRows();
    const lines = rows.map(
      (r) => `${r.codeSpan} = ${r.label}${r.kind === 'person' ? ' (person)' : ''}${r.descriptor && r.descriptor !== r.label ? ` — ${r.descriptor}` : ''}`,
    );
    return `Camera-aware surface callout legend: ${title}\nEach code pill on an exposed surface marks this entity or group:\n${lines.join('\n')}\n`;
  }
}

/** Draws a rounded rectangle path onto a 2D canvas context */
function roundRectPath(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  const rad = Math.min(r, w / 2, h / 2);
  g.beginPath();
  g.moveTo(x + rad, y);
  g.lineTo(x + w - rad, y);
  g.quadraticCurveTo(x + w, y, x + w, y + rad);
  g.lineTo(x + w, y + h - rad);
  g.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  g.lineTo(x + rad, y + h);
  g.quadraticCurveTo(x, y + h, x, y + h - rad);
  g.lineTo(x, y + rad);
  g.quadraticCurveTo(x, y, x + rad, y);
  g.closePath();
}

export { tagFontPx };

/**
 * Paints `[A001]`..`[Z999]` surface callout pills at each item's point of contact
 * and a top-right deduplicated legend strictly capped at ≤9.9pt (`9.9px`) on 2K outputs.
 */
export async function paintTags(
  data: string,
  badges: Array<Partial<TagBadge> & { n: number; x: number; y: number; person: boolean }>,
  w: number,
  h: number,
  key: Array<Partial<TagKeyItem> & { n: number; label: string; description: string; person: boolean }> = [],
  format: 'image/jpeg' | 'image/png' = 'image/jpeg',
) {
  const img = new Image();
  img.src = data;
  await img.decode();
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const g = canvas.getContext('2d')!;
  g.drawImage(img, 0, 0, w, h);

  // Surface pill badges (`A001`..`Z999`) placed at the exposed surface point of contact
  const pillFontPx = tagFontPx(h);
  const personPx = personTagPx(h);
  g.textAlign = 'center';
  g.textBaseline = 'middle';

  for (const b of badges) {
    const code = tagTextOf({ person: b.person, label: b.label, code: b.code || formatCalloutCode(Math.max(0, b.n - 1)) });
    const tagPx = b.person ? personPx : pillFontPx;
    g.font = b.person ? `700 ${tagPx}px Arial, sans-serif` : `700 ${tagPx}px "JetBrains Mono", Consolas, monospace`;
    const textW = g.measureText(code).width;
    const pw = Math.ceil(textW + tagPx * 1.1);
    const ph = Math.ceil(tagPx * 1.55);
    const px = Math.max(2, Math.min(w - pw - 2, Math.round(b.x - pw / 2)));
    const py = Math.max(2, Math.min(h - ph - 2, Math.round(b.y - ph / 2)));

    roundRectPath(g, px, py, pw, ph, Math.round(tagPx * 0.4));
    g.fillStyle = b.person ? '#16100c' : 'rgba(250, 250, 247, 0.9)';
    g.fill();
    g.lineWidth = Math.max(1.25, pillFontPx * 0.09);
    g.strokeStyle = b.person ? '#ffffff' : '#6e4723';
    g.stroke();

    g.fillStyle = b.person ? '#ffffff' : '#7a1c0a';
    g.fillText(code, px + pw / 2, py + ph / 2 + 0.5);
  }

  // Top-right HUD legend: strictly capped at ≤9.9pt (9.9px) on 2K and higher outputs,
  // with identical descriptors collapsed onto a single line (e.g., `A005–A008  Pine tree`).
  if (key.length) {
    const legendInputs: LegendEntryInput[] = key.map((k) => ({
      code: k.code || formatCalloutCode(Math.max(0, k.n - 1)),
      id: k.id || `item_${k.n}`,
      kind: k.kind || (k.person ? 'person' : 'object'),
      label: k.label,
      descriptor: k.descriptor ?? (k.description && k.description !== k.label ? k.description : undefined),
      semanticId: k.semanticId,
    }));
    const rows = collapseLegendRows(legendInputs);

    // Strictly cap top-right legend font size at ≤9.9pt (9.9px)
    const fs = Math.min(9.9, Math.max(7.8, +(h / 146).toFixed(1)));
    const lh = Math.round(fs * 1.38 * 10) / 10;
    const pad = Math.round(fs * 0.75);
    const maxW = Math.round(w * 0.34);

    g.font = `500 ${fs}px Barlow, system-ui, sans-serif`;
    g.textAlign = 'left';
    g.textBaseline = 'middle';

    const fit = (text: string) => {
      if (g.measureText(text).width <= maxW) return text;
      let t = text;
      while (t.length > 4 && g.measureText(`${t}…`).width > maxW) t = t.slice(0, -1);
      return `${t.trimEnd()}…`;
    };

    const lines = rows.map((r) => ({
      text: fit(`${r.codeSpan}  ${r.displayText}`),
      person: r.kind === 'person',
    }));

    const measuredMax = Math.max(...lines.map((l) => g.measureText(l.text).width), 40);
    const boxW = Math.min(maxW, Math.ceil(measuredMax)) + pad * 2;
    const boxH = Math.ceil(lines.length * lh + pad * 2 - (lh - fs));
    const x0 = w - boxW - pad;
    const y0 = pad;

    roundRectPath(g, x0, y0, boxW, boxH, 5);
    g.fillStyle = 'rgba(16, 18, 22, 0.72)';
    g.fill();
    g.lineWidth = 1;
    g.strokeStyle = 'rgba(255, 255, 255, 0.14)';
    g.stroke();

    lines.forEach((l, i) => {
      g.fillStyle = l.person ? '#ffd8c1' : '#f4f1ea';
      g.fillText(l.text, x0 + pad, y0 + pad + fs / 2 + i * lh);
    });
  }

  return format === 'image/png' ? canvas.toDataURL('image/png') : canvas.toDataURL('image/jpeg', 0.92);
}

/**
 * One still with its camera-aware surface pills (`A001`..`Z999`). No legend is drawn: it goes out as text.
 * Pass one legend across a set of stills so an entity keeps the same code in all of them.
 */
export async function tagStill(
  vp: WorldViewport,
  data: string,
  w: number,
  h: number,
  names: Record<string, string>,
  legend = new TagLegend(),
) {
  legend.cut();
  const badges = legend.frame(0, vp.tagCandidates(w, h, names));
  return { tagged: await paintTags(data, badges, w, h, [], 'image/png'), legend };
}

export { TagLegend };

/** Save one file into <world>/.spatial/shots/<folder>/ through the dev server */
export async function saveShot(worldId: string, folder: string, name: string, content: { data: string } | { text: string }) {
  await post(worldId, { folder, name, ...content });
}

export interface RenderSubject {
  key: string;
  name: string;
  kind: SubjectKind;
}

export type TagRenderMode = boolean | 'burned' | 'clean' | 'both';

export interface RenderContext {
  vp: WorldViewport;
  worldId: string;
  width: number;
  height: number;
  /** Pause the scene clock at a time (actors take their poses for that moment) */
  seek: (t: number) => void;
  /** Current scene time, for subject renders without an explicit time */
  now: () => number;
  sceneId: string | null;
  sceneTitle: string | null;
  rigs: CameraRig[];
  subjects: RenderSubject[];
  /** In-between frames per key pair for rig renders */
  between?: number;
  /** Subject view names to keep (default all ten) */
  views?: string[];
  t?: number;
  /** The playing scene's length and director's cuts, for video renders */
  sceneDuration?: number;
  sceneShots?: Array<{ t: number; label?: string; subjects?: string[]; rig?: string }>;
  /** Camera rigs the scene's cuts look through (they must be among `rigs`) */
  sceneRigIds?: string[];
  /** Video frame rate (default 24) */
  fps?: number;
  /** Render one frame at each of these scene times instead of the whole video */
  snapshotTimes?: number[];
  /** The place's saved camera views (overview, entry, stall...), for `places` renders */
  placeViews?: Array<{ id: string; label: string; place: string; shot: Shot }>;
  /** The place being viewed, for folder names */
  placeId?: string;
  /** Surface callout tag mode: 'burned' (default true), 'clean' (false), or 'both' */
  tags?: TagRenderMode;
}

export interface RenderedFolderReceipt {
  folder: string;
  files: string[];
  contactSheet?: string;
}

/** The ten subject views: the nine rig views plus a close-up portrait */
const SUBJECT_VIEWS: Array<RigView & { id: string; push?: number }> = [
  ...RIG_VIEWS.map((v, i) => ({ ...v, id: `${String(i + 1).padStart(2, '0')}_${v.name.toLowerCase().replace(/\s+/g, '_')}` })),
  { id: '10_close_up', name: 'Close-up', azimuth: 20, elevation: 6, push: 0.42 },
];

/** Canonical 5-view 360° inspection angles: Top, Front, Back, Left, Right */
export const FIVE_VIEW_INSPECTION_NAMES = ['Overhead', 'Front', 'Chase', 'Left', 'Right'] as const;

/** Frames to wait after moving the clock so blended poses (sit, lean, turn) reach their mark */
const SETTLE_FRAMES = 24;

const eyeOf = (kind: SubjectKind) => (kind === 'person' ? 1.5 : kind === 'vehicle' ? 1.4 : 0.8);

const frames = (n: number) =>
  new Promise<void>((resolve) => {
    const step = (left: number) => (left <= 0 ? resolve() : requestAnimationFrame(() => step(left - 1)));
    step(n);
  });

async function post(worldId: string, body: Record<string, unknown>) {
  const res = await fetch(`/api/shots?world=${encodeURIComponent(worldId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
  if (!res.ok || !data.ok) throw new Error(data.error || `Saving ${String(body.name ?? 'receipt')} failed (HTTP ${res.status})`);
}

/** A clean grid of the frames with one label line each, on the studio's neutral grey */
async function contactSheet(title: string, items: Array<{ data: string; label: string }>, w: number, h: number): Promise<string> {
  const n = items.length;
  const cols = n <= 2 ? n : n <= 4 ? 2 : n <= 9 ? 3 : 4;
  const rows = Math.ceil(n / cols);
  const tw = 480;
  const th = Math.round((tw * h) / w);
  const pad = 16;
  const label = 26;
  const head = 52;
  const canvas = document.createElement('canvas');
  canvas.width = pad + cols * (tw + pad);
  canvas.height = head + rows * (th + label + pad) + pad / 2;
  const g = canvas.getContext('2d')!;
  g.fillStyle = '#e3e5e7';
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.fillStyle = '#2e3134';
  g.font = '600 20px Barlow, system-ui, sans-serif';
  g.fillText(title, pad, 34);
  for (let i = 0; i < n; i++) {
    const img = new Image();
    img.src = items[i].data;
    await img.decode();
    const x = pad + (i % cols) * (tw + pad);
    const y = head + Math.floor(i / cols) * (th + label + pad);
    g.drawImage(img, x, y, tw, th);
    g.strokeStyle = '#8d9297';
    g.strokeRect(x + 0.5, y + 0.5, tw - 1, th - 1);
    g.fillStyle = '#2e3134';
    g.font = '500 14px Barlow, system-ui, sans-serif';
    g.fillText(items[i].label, x, y + th + 18);
  }
  return canvas.toDataURL('image/png');
}

/** Times to render for a rig: every key, plus evenly spaced in-betweens */
export function rigFrameTimes(rig: CameraRig, between = 1): number[] {
  const keys = sortedKeys(rig);
  const out: number[] = [];
  keys.forEach((k, i) => {
    out.push(k.t);
    const next = keys[i + 1];
    if (next) for (let j = 1; j <= between; j++) out.push(k.t + ((next.t - k.t) * j) / (between + 1));
  });
  return out;
}

/** Cast display names by subject key, for the tag key */
const castNames = (ctx: RenderContext) =>
  Object.fromEntries(ctx.subjects.filter((s) => s.kind === 'person').map((s) => [s.key, s.name]));

export async function renderRig(ctx: RenderContext, rig: CameraRig): Promise<RenderedFolderReceipt> {
  const folder = `rig_${rig.id}`;
  const stillLegend = new TagLegend();
  const files: string[] = [];
  const sheet: Array<{ data: string; label: string }> = [];
  const shotFrames: Array<{ file: string; t: number; pose: ReturnType<typeof evalRig> }> = [];
  const times = rigFrameTimes(rig, rig.type === 'tripod' && rig.keys.length === 1 ? 0 : ctx.between ?? 1);
  const keyTimes = new Set(rig.keys.map((k) => k.t));
  const wantCleanOnly = ctx.tags === false || ctx.tags === 'clean';
  const wantBoth = ctx.tags === undefined || ctx.tags === true || ctx.tags === 'both';

  for (let i = 0; i < times.length; i++) {
    const t = times[i];
    ctx.seek(t);
    ctx.vp.setShot({ kind: 'rig', id: rig.id });
    await frames(SETTLE_FRAMES);
    const data = ctx.vp.captureFrame(ctx.width, ctx.height);
    const name = `f${String(i + 1).padStart(2, '0')}_t${t.toFixed(2)}.png`;
    const { tagged } = await tagStill(ctx.vp, data, ctx.width, ctx.height, castNames(ctx), stillLegend);
    await post(ctx.worldId, { folder, name, data: wantCleanOnly ? data : tagged });
    if (wantBoth) {
      await post(ctx.worldId, { folder, name: name.replace(/\.png$/, '_clean.png'), data });
    }
    files.push(name);
    shotFrames.push({ file: name, t, pose: evalRig(rig, t) });
    sheet.push({ data: wantCleanOnly ? data : tagged, label: `${keyTimes.has(t) ? 'Key' : 'In-between'} · ${t.toFixed(2)} s` });
  }

  const summary = summarizeRig(rig);
  const lens = lensFor(evalRig(rig, sortedKeys(rig)[0].t).fov);
  const trajectory = rigTrajectory(rig, 24);
  await post(ctx.worldId, { folder, name: 'legend.txt', text: stillLegend.text(folder) });
  await post(ctx.worldId, {
    folder,
    name: 'tags.json',
    text: JSON.stringify({ title: folder, legend: stillLegend.entries(), frames: stillLegend.frames }, null, 2),
  });
  await post(ctx.worldId, { folder, name: 'trajectory.json', text: JSON.stringify(trajectory, null, 2) });
  files.push('trajectory.json');

  let contact: string | undefined;
  if (sheet.length > 1) {
    contact = 'contact_sheet.png';
    const label = `${rig.label ?? rig.id} · ${rig.type} · ${summary.motion}`;
    await post(ctx.worldId, { folder, name: contact, data: await contactSheet(label, sheet, ctx.width, ctx.height) });
  }

  const manifest = {
    kind: 'rig',
    rig,
    scene: ctx.sceneId ? { id: ctx.sceneId, title: ctx.sceneTitle } : null,
    size: { width: ctx.width, height: ctx.height },
    motion: summary,
    lensMm: lens.mm,
    videoPrompt: `${summary.motion}, ${lens.mm}mm lens, ${summary.duration.toFixed(1)} s`,
    startFrame: files[0],
    endFrame: shotFrames[shotFrames.length - 1]?.file,
    frames: shotFrames,
    trajectory: 'trajectory.json',
    tags: { legend: 'legend.txt', perFrame: 'tags.json' },
    contactSheet: contact ?? null,
    renderedAt: new Date().toISOString(),
  };
  await post(ctx.worldId, { folder, name: 'shot_manifest.json', text: JSON.stringify(manifest, null, 2) });
  return { folder, files, contactSheet: contact };
}

/** Find a subject by key, by cast id (`actor:<id>`), by a placed thing's id (`<scope>#<id>`), or by scope path */
export function resolveSubject(ctx: RenderContext, id: string): RenderSubject {
  const cleanId = id.startsWith('/') ? id.split('/').filter(Boolean).pop() || 'overview' : id;
  const hit =
    ctx.subjects.find((s) => s.key === id) ??
    ctx.subjects.find((s) => s.key === `actor:${id}`) ??
    ctx.subjects.find((s) => s.key.endsWith(`#${id}`)) ??
    ctx.subjects.find((s) => s.key.endsWith(`#${cleanId}`));
  if (!hit || !ctx.vp.subjectPose(hit.key)) {
    throw new Error(
      `No subject "${id}" in view${ctx.sceneId ? ` for scene ${ctx.sceneId}` : ''}. Known: ${ctx.subjects.map((s) => s.key).join(', ') || 'none'}`,
    );
  }
  return hit;
}

export async function renderSubject(ctx: RenderContext, id: string): Promise<RenderedFolderReceipt> {
  const stillLegend = new TagLegend();
  const subject = resolveSubject(ctx, id);
  const folder = subject.key.replace(/^actor:/, '').replace(/^.*#/, '').replace(/[^\w.-]/g, '_');
  const t = ctx.t ?? ctx.now();
  ctx.seek(t);
  await frames(SETTLE_FRAMES);
  const size = ctx.vp.subjectPose(subject.key)?.size ?? 1;
  const distance = defaultDistance(subject.kind, size);
  const eye = eyeOf(subject.kind);
  const wanted = ctx.views?.length
    ? SUBJECT_VIEWS.filter((v) => ctx.views!.some((n) => n.toLowerCase() === v.name.toLowerCase() || n === v.id))
    : SUBJECT_VIEWS;
  if (!wanted.length)
    throw new Error(`None of the views ${ctx.views!.join(', ')} exist. Views: ${SUBJECT_VIEWS.map((v) => v.name).join(', ')}`);

  const files: string[] = [];
  const sheet: Array<{ data: string; label: string }> = [];
  const shots: Array<{
    file: string;
    view: string;
    azimuth: number;
    elevation: number;
    distance: number;
    offset: [number, number, number];
  }> = [];
  const wantCleanOnly = ctx.tags === false || ctx.tags === 'clean';
  const wantBoth = ctx.tags === undefined || ctx.tags === true || ctx.tags === 'both';

  for (const v of wanted) {
    const d = distance * (v.push ?? 1);
    const offset = viewOffset(v, d, eye);
    ctx.vp.setShot({ kind: 'follow', subject: subject.key, offset, fov: v.push ? 32 : 45 });
    await frames(3);
    const data = ctx.vp.captureFrame(ctx.width, ctx.height);
    const name = `${v.id}.png`;
    const { tagged } = await tagStill(ctx.vp, data, ctx.width, ctx.height, castNames(ctx), stillLegend);
    await post(ctx.worldId, { folder, name, data: wantCleanOnly ? data : tagged });
    if (wantBoth) {
      await post(ctx.worldId, { folder, name: `${v.id}_clean.png`, data });
    }
    files.push(name);
    shots.push({ file: name, view: v.name, azimuth: v.azimuth, elevation: v.elevation, distance: d, offset });
    sheet.push({ data: wantCleanOnly ? data : tagged, label: `${v.name} · ${v.azimuth}° / ${v.elevation}°` });
  }

  await post(ctx.worldId, { folder, name: 'legend.txt', text: stillLegend.text(folder) });
  await post(ctx.worldId, {
    folder,
    name: 'tags.json',
    text: JSON.stringify({ title: folder, legend: stillLegend.entries(), frames: stillLegend.frames }, null, 2),
  });
  let contact: string | undefined;
  if (sheet.length > 1) {
    contact = 'contact_sheet.png';
    await post(ctx.worldId, {
      folder,
      name: contact,
      data: await contactSheet(
        `${subject.name}${ctx.sceneTitle ? ` · ${ctx.sceneTitle}` : ''} · ${t.toFixed(1)} s`,
        sheet,
        ctx.width,
        ctx.height,
      ),
    });
  }
  const manifest = {
    kind: 'subject',
    target: { id: folder, key: subject.key, name: subject.name, kind: subject.kind },
    scene: ctx.sceneId ? { id: ctx.sceneId, title: ctx.sceneTitle, t } : null,
    size: { width: ctx.width, height: ctx.height },
    totalShots: shots.length,
    shots,
    tags: { legend: 'legend.txt', perFrame: 'tags.json' },
    contactSheet: contact ?? null,
    renderedAt: new Date().toISOString(),
  };
  await post(ctx.worldId, { folder, name: 'shot_manifest.json', text: JSON.stringify(manifest, null, 2) });
  return { folder, files, contactSheet: contact };
}

/** Unsaved frames stepped at t = 0 first, so poses and the follow camera start on their marks */
const VIDEO_PREROLL = 48;

/**
 * The playing scene as a video: every frame from t = 0 to its duration through the director's
 * cut, frame-stepped so motion matches the scene clock. Frames land as frame_00001.jpg… in
 * video_<scene>/; the CLI or MCP caller encodes them to MP4.
 */
export async function renderVideo(ctx: RenderContext, iso?: CameraRig): Promise<RenderedFolderReceipt> {
  if (!ctx.sceneId || !ctx.sceneDuration) throw new Error('A video render needs a recorded scene (pass scene=<id>).');
  const fps = Math.max(1, Math.min(60, Math.round(ctx.fps ?? 24)));
  const dt = 1 / fps;
  const keys = iso ? sortedKeys(iso) : [];
  const start = iso && keys.length > 1 ? keys[0].t : 0;
  const end = iso && keys.length > 1 ? Math.min(ctx.sceneDuration, keys[keys.length - 1].t) : ctx.sceneDuration;
  const times = !iso && ctx.snapshotTimes?.length ? ctx.snapshotTimes : null;
  const count = times ? times.length : Math.max(1, Math.round((end - start) * fps));
  const folder = `video_${ctx.sceneId}${iso ? `__${iso.id}` : ''}`.replace(/[^\w.-]/g, '_');
  const shot: Shot = iso ? { kind: 'rig', id: iso.id } : { kind: 'scene' };
  const files: string[] = [];
  const sheet: Array<{ data: string; label: string }> = [];
  const sheetEvery = Math.max(1, Math.floor(count / 12));
  const missing = (ctx.sceneRigIds ?? []).filter((id) => !ctx.rigs.some((r) => r.id === id));
  if (missing.length)
    throw new Error(
      `Scene ${ctx.sceneId} cuts to camera rigs not placed in this scope for it: ${missing.join(', ')}. Place: ${ctx.placeId ?? 'unknown'}. Rigs here: ${ctx.rigs.map((r) => `${r.id} (${r.scopeId}, scene ${r.scene ?? 'any'})`).join(', ') || 'none'}`,
    );

  ctx.vp.setRigs(ctx.rigs, ctx.now, null);
  const wantTags = ctx.tags !== false && ctx.tags !== 'clean';
  const legend = wantTags ? new TagLegend() : null;
  const names = Object.fromEntries(ctx.subjects.filter((s) => s.kind === 'person').map((s) => [s.key, s.name]));
  ctx.vp.beginCapture(ctx.width, ctx.height);
  try {
    ctx.seek(start);
    ctx.vp.setShot(shot);
    for (let i = 0; i < VIDEO_PREROLL; i++) ctx.vp.stepCapture(dt);
    for (let i = 0; i < count; i++) {
      const t = times ? times[i] : start + i * dt;
      // Each snapshot stands alone, so its tags sit exactly on their items with no easing from the last one
      if (legend && (times || (!iso && (ctx.sceneShots ?? []).some((c) => c.t > t - dt / 2 && c.t <= t + dt / 2)))) legend.cut();
      ctx.seek(t);
      ctx.vp.setShot(shot);
      const data = ctx.vp.stepCapture(times ? Math.max(dt, t - (times[i - 1] ?? 0)) : dt);
      const name = `frame_${String(i + 1).padStart(5, '0')}.jpg`;
      await post(ctx.worldId, { folder, name, data });
      files.push(name);
      let shown = data;
      if (legend) {
        // Scene frames carry the tags only: what each tag is goes to legend.txt, tags.json and the panel prompts
        shown = await paintTags(data, legend.frame(t, ctx.vp.tagCandidates(ctx.width, ctx.height, names)), ctx.width, ctx.height);
        await post(ctx.worldId, {
          folder,
          name: `tagged_${String(i + 1).padStart(5, '0')}.jpg`,
          data: shown,
        });
      }
      if (i % sheetEvery === 0 && sheet.length < 12) sheet.push({ data: shown, label: `${t.toFixed(1)} s` });
    }
  } finally {
    ctx.vp.endCapture();
  }

  const contact = 'contact_sheet.png';
  const camera = iso ? `${iso.label ?? iso.id} (${iso.type})` : "director's cut";
  await post(ctx.worldId, {
    folder,
    name: contact,
    data: await contactSheet(
      `${ctx.sceneTitle ?? ctx.sceneId} · ${camera} · ${fps} fps · ${(end - start).toFixed(1)} s`,
      sheet,
      ctx.width,
      ctx.height,
    ),
  });
  const summary = iso ? summarizeRig(iso) : null;
  const lensMm = iso ? lensFor(evalRig(iso, start).fov).mm : null;
  const manifest = {
    kind: 'video',
    camera: iso ? { rig: iso.id, label: iso.label ?? null, type: iso.type, motion: summary!.motion, lensMm } : 'director',
    videoPrompt: summary ? `${summary.motion}, ${lensMm}mm lens, ${(end - start).toFixed(1)} s` : null,
    window: { start, end },
    trajectory: iso ? rigTrajectory(iso, fps) : null,
    scene: { id: ctx.sceneId, title: ctx.sceneTitle, duration: ctx.sceneDuration },
    size: { width: ctx.width, height: ctx.height },
    fps,
    frameCount: count,
    ...(times ? { times } : {}),
    framePattern: 'frame_%05d.jpg',
    cuts: (ctx.sceneShots ?? []).map(({ rig: rigId, ...c }) => {
      const rig = rigId ? ctx.rigs.find((r) => r.id === rigId) : undefined;
      const aims = rig ? [...new Set([rig.aim, ...rig.keys.map((k) => k.aim)].filter((a): a is string => Boolean(a)))] : [];
      return c.subjects?.length || !aims.length ? c : { ...c, subjects: [aims.join('|')] };
    }),
    contactSheet: contact,
    renderedAt: new Date().toISOString(),
  };
  if (legend) {
    const title = `${ctx.sceneTitle ?? ctx.sceneId} | ${camera}`;
    await post(ctx.worldId, { folder, name: 'legend.txt', text: legend.text(title) });
    await post(ctx.worldId, {
      folder,
      name: 'tags.json',
      text: JSON.stringify({ title, fps, legend: legend.entries(), frames: legend.frames }, null, 2),
    });
    (manifest as any).tags = { legend: 'legend.txt', perFrame: 'tags.json', taggedFramePattern: 'tagged_%05d.jpg' };
  }
  await post(ctx.worldId, { folder, name: 'shot_manifest.json', text: JSON.stringify(manifest, null, 2) });
  return { folder, files, contactSheet: contact };
}

/** Every saved camera view of the place, each with its points and key (plus a clean twin) */
export async function renderPlaces(ctx: RenderContext): Promise<RenderedFolderReceipt> {
  const views = ctx.placeViews?.length
    ? ctx.placeViews
    : [{ id: 'overview', label: 'Overview', place: ctx.placeId ?? '/world', shot: { kind: 'orbit' as const } }];
  const folder = `places_${(ctx.placeId ?? 'world').replace(/^\/world\/?/, '').replace(/[^\w-]+/g, '_') || 'world'}`;
  const legend = new TagLegend();
  const files: string[] = [];
  const sheet: Array<{ data: string; label: string }> = [];
  const wantCleanOnly = ctx.tags === false || ctx.tags === 'clean';
  const wantBoth = ctx.tags === undefined || ctx.tags === true || ctx.tags === 'both';

  for (const v of views) {
    ctx.vp.setShot(v.shot);
    await frames(SETTLE_FRAMES);
    const data = ctx.vp.captureFrame(ctx.width, ctx.height);
    const { tagged } = await tagStill(ctx.vp, data, ctx.width, ctx.height, castNames(ctx), legend);
    const name = `${v.id.replace(/[^\w-]/g, '_')}.png`;
    await post(ctx.worldId, { folder, name, data: wantCleanOnly ? data : tagged });
    if (wantBoth) {
      await post(ctx.worldId, { folder, name: name.replace(/\.png$/, '_clean.png'), data });
    }
    files.push(name);
    sheet.push({ data: wantCleanOnly ? data : tagged, label: `${v.place} · ${v.label}` });
  }
  const contact = 'contact_sheet.png';
  await post(ctx.worldId, {
    folder,
    name: contact,
    data: await contactSheet(`${views[0].place} · ${views.length} views`, sheet, ctx.width, ctx.height),
  });
  await post(ctx.worldId, { folder, name: 'legend.txt', text: legend.text(folder) });
  await post(ctx.worldId, {
    folder,
    name: 'tags.json',
    text: JSON.stringify({ title: folder, legend: legend.entries(), frames: legend.frames }, null, 2),
  });
  await post(ctx.worldId, {
    folder,
    name: 'shot_manifest.json',
    text: JSON.stringify(
      {
        kind: 'places',
        place: ctx.placeId,
        size: { width: ctx.width, height: ctx.height },
        views: views.map((v, i) => ({ file: files[i], id: v.id, label: v.label, place: v.place })),
        legend: legend.entries(),
        tags: { legend: 'legend.txt', perFrame: 'tags.json' },
        renderedAt: new Date().toISOString(),
      },
      null,
      2,
    ),
  });
  return { folder, files, contactSheet: contact };
}

export async function renderHealthFrame(ctx: RenderContext): Promise<RenderedFolderReceipt> {
  const folder = 'health_check';
  await frames(SETTLE_FRAMES);
  const data = ctx.vp.captureFrame(ctx.width, ctx.height);
  const name = 'health.png';
  await post(ctx.worldId, { folder, name, data });
  await post(ctx.worldId, {
    folder,
    name: 'shot_manifest.json',
    text: JSON.stringify(
      {
        kind: 'health',
        place: ctx.placeId,
        size: { width: ctx.width, height: ctx.height },
        renderedAt: new Date().toISOString(),
      },
      null,
      2,
    ),
  });
  return { folder, files: [name] };
}

/** Render a target: `rigs`, `rig:<id>[,<id>]`, `subject:<id>[,<id>]`, `inspect360:<id>`, `places`, `health`, or `video` */
export async function renderTarget(ctx: RenderContext, target: string): Promise<RenderedFolderReceipt[]> {
  const out: RenderedFolderReceipt[] = [];
  if (target === 'health') {
    out.push(await renderHealthFrame(ctx));
  } else if (target === 'rigs') {
    if (!ctx.rigs.length) throw new Error('No camera rigs here to render. Drop a camera first (or pass rig:<id>).');
    for (const rig of ctx.rigs) out.push(await renderRig(ctx, rig));
  } else if (target.startsWith('rig:')) {
    for (const id of target.slice(4).split(',').filter(Boolean)) {
      const rig = ctx.rigs.find((r) => r.id === id);
      if (!rig) throw new Error(`No camera rig "${id}" here. Rigs: ${ctx.rigs.map((r) => r.id).join(', ') || 'none'}`);
      out.push(await renderRig(ctx, rig));
    }
  } else if (target.startsWith('subject:')) {
    for (const id of target.slice(8).split(',').filter(Boolean)) out.push(await renderSubject(ctx, id));
  } else if (target.startsWith('inspect360:')) {
    const subCtx: RenderContext = { ...ctx, views: [...FIVE_VIEW_INSPECTION_NAMES] };
    for (const id of target.slice(11).split(',').filter(Boolean)) out.push(await renderSubject(subCtx, id));
  } else if (target === 'places') {
    out.push(await renderPlaces(ctx));
  } else if (target === 'video') {
    out.push(await renderVideo(ctx));
  } else if (target.startsWith('video:')) {
    for (const id of target.slice(6).split(',').filter(Boolean)) {
      const rig = ctx.rigs.find((r) => r.id === id);
      if (!rig) throw new Error(`No camera rig "${id}" here for this scene. Rigs: ${ctx.rigs.map((r) => r.id).join(', ') || 'none'}`);
      out.push(await renderVideo(ctx, rig));
    }
  } else {
    throw new Error(`Unknown render target "${target}". Use rigs, rig:<id>, subject:<id>, inspect360:<id>, places, or video.`);
  }
  return out;
}

export async function postReceipt(
  worldId: string,
  job: string,
  result: { folders: RenderedFolderReceipt[] } | { error: string },
) {
  await post(worldId, 'error' in result ? { job, error: result.error } : { job, done: true, folders: result.folders });
}
