import fs from 'node:fs';
import path from 'node:path';
import { Resvg } from '@resvg/resvg-js';
import { parseSceneJSX } from '../web/scenes/jsx.js';
import { flattenScene } from '../web/scenes/schema.js';
import { lensFor, summarizeRig, evalRig } from './camera_rigs.js';
import { loadRigs } from './camera_rigs_store.js';

/**
 * Storyboard from a rendered scene: one panel per authored beat (the scene's key moments), taken from
 * the tagged video frames, so every panel carries a tag on each item in view. Each panel gets a
 * prompt (beat, camera move and lens, and what every tag in frame is).
 *
 * Needs `spx video <scene>` first. Writes <world>/.spatial/shots/storyboard_<scene>/:
 *   panel_01.jpg ...      the tagged 2K frames
 *   storyboard.png        the board: panels with captions
 *   storyboard.md         the prompts, one per panel
 *   storyboard.json       the same, for tools
 */

export interface StoryboardPanel {
  n: number;
  file: string;
  t: number;
  beat: string;
  camera: string | null;
  cameraMove: string | null;
  inFrame: Array<{ n: number; code: string; label: string; description: string; person: boolean }>;
  prompt: string;
}

export interface StoryboardResult {
  dir: string;
  sheet: string;
  markdown: string;
  panels: StoryboardPanel[];
}

/** What the renderer writes for a person with no descriptor: says nothing, so it stays out of prompts */
const UNDESCRIBED_PERSON = 'person, cast member';

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** The moment a little into each beat, once it has started to play out */
function beatMoment(beatT: number, nextT: number, duration: number, fps: number): number {
  return Math.min(duration - 1 / fps, beatT + Math.min(1.2, (nextT - beatT) / 2));
}

/** The times to snapshot a scene at: one per beat, in order */
export function sceneBeatMoments(sceneId: string, sceneJsx: string): number[] {
  const scene = parseSceneJSX(sceneJsx).find((s) => s.id === sceneId);
  if (!scene) throw new Error(`Scene ${sceneId} not found in its JSX`);
  const beats = [...scene.beats].sort((a, b) => a.t - b.t);
  return beats.map((b, i) => +beatMoment(b.t, beats[i + 1]?.t ?? scene.duration, scene.duration, 24).toFixed(3));
}

export function buildStoryboard(worldDir: string, sceneId: string, sceneJsx: string): StoryboardResult {
  const shots = path.join(worldDir, '.spatial', 'shots');
  const vdir = path.join(shots, `video_${sceneId}`);
  const manifestFile = path.join(vdir, 'shot_manifest.json');
  if (!fs.existsSync(manifestFile)) throw new Error(`Render the scene first: spx video ${sceneId}`);
  const manifest = JSON.parse(fs.readFileSync(manifestFile, 'utf8'));
  const tags = fs.existsSync(path.join(vdir, 'tags.json')) ? JSON.parse(fs.readFileSync(path.join(vdir, 'tags.json'), 'utf8')) : { legend: [], frames: [] };
  const legend = new Map<number, { code: string; label: string; description: string; kind: string }>(tags.legend.map((e: any) => [e.n, e]));
  const scene = parseSceneJSX(sceneJsx).find((s) => s.id === sceneId);
  if (!scene) throw new Error(`Scene ${sceneId} not found in its JSX`);
  const { shots: cuts } = flattenScene(scene);
  const rigs = new Map(loadRigs(worldDir).map((r) => [r.id, r]));
  const fps: number = manifest.fps;
  const count: number = manifest.frameCount;

  const out = path.join(shots, `storyboard_${sceneId}`);
  fs.rmSync(out, { recursive: true, force: true });
  fs.mkdirSync(out, { recursive: true });

  const beats = [...scene.beats].sort((a, b) => a.t - b.t);
  const panels: StoryboardPanel[] = beats.map((b, i) => {
    const next = beats[i + 1]?.t ?? scene.duration;
    // A snapshot render holds exactly one frame per beat; a video is looked up by time
    const snapshotAt: number | undefined = manifest.times?.[i];
    const t = snapshotAt ?? beatMoment(b.t, next, scene.duration, fps);
    const frame = snapshotAt !== undefined ? i + 1 : Math.max(1, Math.min(count, Math.round(t * fps) + 1));
    const src = path.join(vdir, `tagged_${String(frame).padStart(5, '0')}.jpg`);
    const file = `panel_${String(i + 1).padStart(2, '0')}.jpg`;
    fs.copyFileSync(fs.existsSync(src) ? src : path.join(vdir, `frame_${String(frame).padStart(5, '0')}.jpg`), path.join(out, file));
    const cut = [...cuts].reverse().find((c) => c.t <= t + 1e-6);
    const rig = cut?.rig ? rigs.get(cut.rig) : undefined;
    const move = rig ? `${summarizeRig(rig).motion}, ${lensFor(evalRig(rig, t).fov).mm}mm lens` : null;
    const near = tags.frames.reduce((best: any, f: any) => (!best || Math.abs(f.t - t) < Math.abs(best.t - t) ? f : best), null);
    const inFrame = (near?.tags ?? []).flatMap((n: number) => {
      const e = legend.get(n);
      return e ? [{ n, code: e.code, label: e.label, description: e.description, person: e.kind === 'person' }] : [];
    });
    const beat = b.label ?? `Beat ${i + 1}`;
    const key = inFrame
      .map((e: any) => {
        const said = e.description && e.description !== e.label && e.description !== UNDESCRIBED_PERSON;
        return `${e.code} = ${e.label}${e.person ? ' (person)' : ''}${said ? `, ${e.description}` : ''}`;
      })
      .join('; ');
    const prompt = [`${beat}.`, move ? `Camera: ${rig?.label ?? rig?.id}, ${move}.` : null, key ? `In frame: ${key}.` : null].filter(Boolean).join(' ');
    return { n: i + 1, file, t: +t.toFixed(2), beat, camera: rig?.label ?? cut?.rig ?? null, cameraMove: move, inFrame, prompt };
  });

  // The board: three panels a row, each with its beat and camera, the key listed under it
  const cols = 3;
  const pw = 760;
  const ph = Math.round((pw * 1440) / 2560);
  const capH = 132;
  const pad = 28;
  const head = 84;
  const rows = Math.ceil(panels.length / cols);
  const W = pad + cols * (pw + pad);
  const H = head + rows * (ph + capH + pad);
  const parts: string[] = [];
  parts.push(`<rect width="${W}" height="${H}" fill="#eceae5"/>`);
  parts.push(`<text x="${pad}" y="52" font-family="Barlow, Segoe UI, sans-serif" font-size="30" font-weight="600" fill="#26282b">${esc(scene.title ?? sceneId)} · storyboard · ${panels.length} panels</text>`);
  panels.forEach((p, i) => {
    const x = pad + (i % cols) * (pw + pad);
    const y = head + Math.floor(i / cols) * (ph + capH + pad);
    const img = fs.readFileSync(path.join(out, p.file)).toString('base64');
    parts.push(`<image x="${x}" y="${y}" width="${pw}" height="${ph}" href="data:image/jpeg;base64,${img}"/>`);
    parts.push(`<rect x="${x}" y="${y}" width="${pw}" height="${ph}" fill="none" stroke="#8d9297"/>`);
    const line = (dy: number, text: string, size: number, weight = 400, fill = '#2e3134') =>
      parts.push(`<text x="${x}" y="${y + ph + dy}" font-family="Barlow, Segoe UI, sans-serif" font-size="${size}" font-weight="${weight}" fill="${fill}">${esc(text)}</text>`);
    line(28, `${p.n}. ${p.beat}`, 21, 600);
    line(54, `${p.t.toFixed(1)} s${p.camera ? ` · ${p.camera}` : ''}`, 16, 400, '#5a5e62');
    const keyText = p.inFrame.map((e) => `${e.code} ${e.label}`).join(' · ');
    const wrap = keyText.length > 96 ? [keyText.slice(0, keyText.lastIndexOf(' · ', 96)), keyText.slice(keyText.lastIndexOf(' · ', 96) + 3)] : [keyText];
    wrap.slice(0, 2).forEach((w, k) => line(82 + k * 22, k === 1 && w.length > 96 ? `${w.slice(0, 93)}...` : w, 15, 400, '#43474b'));
  });
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${parts.join('')}</svg>`;
  const sheet = path.join(out, 'storyboard.png');
  fs.writeFileSync(sheet, new Resvg(svg, { font: { loadSystemFonts: true } }).render().asPng());

  const md = [
    `# ${scene.title ?? sceneId}: storyboard`,
    '',
    `${panels.length} panels, one per key moment. Each image carries a tag (A001) on every item in view; the prompt says what each tag is.`,
    '',
    ...panels.flatMap((p) => [`## Panel ${p.n} · ${p.t.toFixed(1)} s · ${p.beat}`, '', `![panel ${p.n}](${p.file})`, '', p.prompt, '']),
  ].join('\n');
  const markdown = path.join(out, 'storyboard.md');
  fs.writeFileSync(markdown, md);
  fs.writeFileSync(path.join(out, 'storyboard.json'), JSON.stringify({ scene: { id: sceneId, title: scene.title, duration: scene.duration }, panels }, null, 2));
  return { dir: out, sheet, markdown, panels };
}
