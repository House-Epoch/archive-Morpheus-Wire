import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

/**
 * The shot check behind `spx preview` and `spx video`: after a tagged render, each cut is checked for
 * the people and things it is about (its on / over / with, or a rig's aim). A subject that is on screen
 * in less than 60 % of its cut's frames is reported, so a bad shot is found in seconds. Every render is
 * also checked for jumps: a single frame that changes far more than the motion around it, outside the
 * scene's own cuts.
 */

export interface CutCheck {
  n: number;
  t: number;
  label: string;
  subjects: Array<{ spec: string; onScreen: number }>;
}

export interface ShotCheckResult {
  cuts: CutCheck[];
  /** Frames (scene seconds) that jump outside a cut, with how many times the usual change they are */
  jumps: Array<{ t: number; times: number }>;
  /** Consecutive spans of completely frozen frames during a dynamic cut */
  deadFrames?: Array<{ startT: number; endT: number; frameCount: number }>;
  /** False for a low frame-rate pass (a preview): jumps are checked on the full video */
  jumpsChecked: boolean;
  warnings: string[];
}

const ON_SCREEN_MIN = 0.6;
/**
 * A jump is one frame that changes the picture this many times more than the frames around it do
 * (a fast but smooth camera move changes every frame a lot, so it is not a jump)...
 */
const JUMP_TIMES = 5;
/** ...and by at least this much (mean grey level out of 255), so a nearly still shot is not all jumps */
const JUMP_MIN = 4;
/** Frames either side that set "the motion around it" */
const JUMP_NEIGHBOURS = 3;
/** Below this frame rate a fast move past something near is one big change too: jumps are checked on the video */
export const JUMP_MIN_FPS = 12;
const PROBE_W = 160;
const PROBE_H = 90;

/** Mean grey-level change into each frame (index i = change from frame i-1 to frame i; index 0 = 0) */
function frameChanges(videoDir: string, pattern: string, fps: number): number[] {
  const ffmpeg = process.env.SPATIAL_FFMPEG || 'ffmpeg';
  const res = spawnSync(
    ffmpeg,
    ['-loglevel', 'error', '-framerate', String(fps), '-i', path.join(videoDir, pattern), '-vf', `scale=${PROBE_W}:${PROBE_H},format=gray`, '-f', 'rawvideo', '-'],
    { maxBuffer: 1 << 30, timeout: 120_000, env: { PATH: process.env.PATH ?? '', SYSTEMROOT: process.env.SYSTEMROOT ?? '' } }
  );
  if (res.error) throw new Error(`ffmpeg could not start (${res.error.message}). Install ffmpeg or set SPATIAL_FFMPEG.`);
  if (res.status !== 0) throw new Error(`ffmpeg exited ${res.status}: ${res.stderr.toString().trim()}`);
  const px = PROBE_W * PROBE_H;
  const raw = res.stdout as Buffer;
  const out = [0];
  for (let f = 1; f * px + px <= raw.length; f++) {
    let sum = 0;
    for (let i = 0; i < px; i++) sum += Math.abs(raw[f * px + i] - raw[(f - 1) * px + i]);
    out.push(sum / px);
  }
  return out;
}

/** Frames that jump: far above the motion of the frames around them and not on one of the scene's cuts */
function findJumps(videoDir: string, manifest: any, cutTimes: number[]): Array<{ t: number; times: number }> {
  const fps: number = manifest.fps ?? 24;
  if (fps < JUMP_MIN_FPS) return [];
  const start: number = manifest.window?.start ?? 0;
  const changes = frameChanges(videoDir, manifest.framePattern ?? 'frame_%05d.jpg', fps);
  const jumps: Array<{ t: number; times: number }> = [];
  for (let i = 1; i < changes.length; i++) {
    const t = start + i / fps;
    if (cutTimes.some((ct) => Math.abs(t - ct) <= 1.5 / fps)) continue;
    const around = [...changes.slice(Math.max(1, i - JUMP_NEIGHBOURS), i), ...changes.slice(i + 1, i + 1 + JUMP_NEIGHBOURS)].sort((a, b) => a - b);
    const usual = Math.max(around[Math.floor(around.length / 2)] ?? 0, 0.01);
    if (changes[i] > Math.max(JUMP_TIMES * usual, usual + JUMP_MIN)) jumps.push({ t: Math.round(t * 100) / 100, times: Math.round(changes[i] / usual) });
  }
  return jumps;
}

/** Does a legend entry's ids belong to this subject spec ("mei", "mei:face", "#go_board", "/scope#id", or "a|b" = either)? */
function matches(spec: string, ids: string[]): boolean {
  if (spec.includes('|')) return spec.split('|').some((s) => matches(s, ids));
  if (spec.includes('#')) return ids.some((id) => id === spec || (spec.startsWith('#') && id.endsWith(spec)));
  const who = spec.split(':')[0];
  return ids.includes(`actor:${who}`);
}

export function checkShots(videoDir: string): ShotCheckResult {
  const manifest = JSON.parse(fs.readFileSync(path.join(videoDir, 'shot_manifest.json'), 'utf8'));
  const tags = JSON.parse(fs.readFileSync(path.join(videoDir, 'tags.json'), 'utf8'));
  const legend: Array<{ n: number; code?: string; ids: string[] }> = tags.legend;
  const frames: Array<{ t: number; tags: number[]; codes?: string[] }> = tags.frames;
  const end: number = manifest.scene?.duration ?? (frames.at(-1)?.t ?? 0);
  const cuts: Array<{ t: number; label?: string; subjects?: string[] }> = manifest.cuts ?? [];
  const out: CutCheck[] = cuts.map((c, i) => {
    const t1 = cuts[i + 1]?.t ?? end;
    const inCut = frames.filter((f) => f.t >= c.t && f.t < t1);
    const subjects = (c.subjects ?? []).map((spec) => {
      const matchingEntries = legend.filter((e) => matches(spec, e.ids));
      const ns = new Set(matchingEntries.map((e) => e.n));
      const codes = new Set(matchingEntries.map((e) => e.code).filter(Boolean) as string[]);
      const seen = inCut.filter(
        (f) => f.tags.some((n) => ns.has(n)) || (f.codes && f.codes.some((cd) => codes.has(cd)))
      ).length;
      return { spec, onScreen: inCut.length ? seen / inCut.length : 0 };
    });
    return { n: i + 1, t: c.t, label: c.label ?? `Cut ${i + 1}`, subjects };
  });
  const jumps = findJumps(videoDir, manifest, cuts.map((c) => c.t));
  const warnings = [
    ...out.flatMap((c) =>
      c.subjects
        .filter((s) => s.onScreen < ON_SCREEN_MIN)
        .map((s) => `cut ${c.n} "${c.label}" (${c.t.toFixed(1)} s): ${s.spec} on screen in ${Math.round(s.onScreen * 100)} % of its frames`)
    ),
    ...jumps.map((j) => `jump at ${j.t.toFixed(2)} s: the picture changes ${j.times}x more than usual in one frame, outside a cut`),
  ];
  return { cuts: out, jumps, jumpsChecked: (manifest.fps ?? 24) >= JUMP_MIN_FPS, warnings };
}
