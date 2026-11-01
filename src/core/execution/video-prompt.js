import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import sharp from 'sharp';
import { beatWindow, clipSeconds } from './routes.js';
import { bytesOf } from '../compose/service.js';

// The clip's video prompt (Nik 2026-10-31): ONE OpenAI vision call per director board, before the clip is prepared, writes that
// clip's prompt from the board picture and its time points; it replaces the hand-composed beat text. The preset (the instructions)
// is a versioned file, prompts/video-prompt/vN.md (Nik edits it; a new version is a new file). OpenAI only, never xAI.
// Frozen on the wave's clip item (waves.js), shown before approval, used as written at prepare.
export const VIDEO_PROMPT_MODEL = 'gpt-6-luna', VIDEO_PROMPT_EFFORT = 'medium', VIDEO_PROMPT_MAX_CHARS = 2400;
const DIR = new URL('../../../prompts/video-prompt/', import.meta.url);
const fail = (message, status = 502, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

// { version: 'v1', text }; the version is env VIDEO_PROMPT_PRESET, else the highest vN.md in the folder.
export function loadVideoPromptPreset(version = process.env.VIDEO_PROMPT_PRESET || null) {
  version ||= readdirSync(DIR).map(f => /^v(\d+)\.md$/.exec(f)?.[1]).filter(Boolean).map(Number).sort((a, b) => b - a).map(n => 'v' + n)[0];
  if (!/^v\d+$/.test(version ?? '')) throw fail('video_prompt_preset_unknown', 500, { version });
  return { version, text: readFileSync(new URL(version + '.md', DIR), 'utf8').replace(/\r\n/g, '\n').trim() };
}

const textOf = data => (data?.output ?? []).filter(o => o?.type === 'message').flatMap(o => o.content ?? []).filter(c => c?.type === 'output_text').map(c => c.text).join('\n');
// Plain text: no fences, emphasis or heading marks, one line, capped.
const plain = t => String(t ?? '').replace(/```/g, ' ').replace(/\*\*|__|^#+\s*/gm, '').replace(/\s+/g, ' ').trim().slice(0, VIDEO_PROMPT_MAX_CHARS).trim();

// null without OPENAI_API_KEY. ({ instructions, slices, image: image Buffer }) -> { text, model, usage, response_id }
export function openaiVideoPrompter(env, fetchImpl = globalThis.fetch) {
  if (!env.OPENAI_API_KEY) return null;
  const model = env.OPENAI_VIDEO_PROMPT_MODEL || VIDEO_PROMPT_MODEL;
  return async ({ instructions, slices, image }) => {
    const small = await sharp(image).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
    const r = await fetchImpl((env.OPENAI_BASE_URL || 'https://api.openai.com/v1') + '/responses', {
      method: 'POST', headers: { authorization: 'Bearer ' + env.OPENAI_API_KEY, 'content-type': 'application/json' }, signal: AbortSignal.timeout(120000),
      body: JSON.stringify({ model, reasoning: { effort: VIDEO_PROMPT_EFFORT }, instructions,
        prompt_cache_key: 'morpheus-video-prompt:' + createHash('sha256').update(String(instructions ?? '')).digest('hex').slice(0, 16),
        input: [{ role: 'user', content: [{ type: 'input_text', text: JSON.stringify(slices) }, { type: 'input_image', image_url: 'data:image/png;base64,' + small.toString('base64'), detail: 'high' }] }],
        max_output_tokens: 6000 }),
    });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw fail('video_prompt_failed', 502, { status: r.status, code: data?.error?.code ?? null });
    const text = plain(textOf(data));
    if (!text) throw fail('video_prompt_empty');
    return { text, model, usage: data.usage ?? null, response_id: data.id ?? null };
  };
}

const pretty = node => {
  const w = String(node ?? '').split('_').filter(Boolean);
  if (w.length > 1 && ['character', 'person', 'cast', 'location', 'prop'].includes(w[0])) w.shift();
  return w.map(x => x[0].toUpperCase() + x.slice(1)).join(' ');
};
const idOf = x => (x && typeof x === 'object' ? x.node ?? x.name : x);
const nonEmpty = o => Object.fromEntries(Object.entries(o).filter(([, v]) => v != null && v !== '' && !(Array.isArray(v) && !v.length)));

// What the model is told about each time point of the board, from Story Atom's board_inputs: its window, the verbatim words, the people
// by name, their movement for that time point and state when known. Nothing invented; empty fields are left out.
export function boardSlices(bi, seconds = clipSeconds(bi?.time_points?.length)) {
  const names = new Map();
  for (const x of [...(bi?.cast ?? []), ...(bi?.props ?? []), bi?.location]) if (x?.node && x?.name) names.set(x.node, x.name);
  const nameOf = x => (typeof x === 'object' && x?.name) || names.get(idOf(x)) || pretty(idOf(x));
  return (bi?.time_points ?? []).map((tp, idx) => {
    const [t0, t1] = beatWindow(idx, seconds);
    const movement = [], states = [];
    for (const c of bi.cast ?? []) {
      const who = nameOf(c);
      for (const m of c.motion ?? []) {
        const pt = (m.per_time_point ?? []).find(x => x.time_point === tp.time_point);
        if (pt) movement.push(nonEmpty({ who, movement: pt.movement ?? m.movement, intensity: pt.intensity ?? m.intensity }));
      }
      for (const s of c.states ?? []) {
        if (Array.isArray(s.time_points) && !s.time_points.includes(tp.time_point)) continue;
        states.push(nonEmpty({ who, state: s.name ?? s.state, wardrobe: s.wardrobe, condition: s.condition }));
      }
    }
    return nonEmpty({
      window: `${t0}-${t1}s`, verbatim: tp.source, action: tp.action && tp.action !== tp.source ? tp.action : null,
      dialogue: (tp.dialogue ?? []).map(d => nonEmpty({ speaker: d.speaker, line: d.line })),
      cast: (tp.cast ?? []).map(nameOf), props: (tp.props ?? []).map(nameOf), location: tp.location ? nameOf(tp.location) : null, time_of_day: tp.time_of_day,
      movement, states,
    });
  });
}

export const basisOf = ({ preset_version, director_board, slices }) => createHash('sha256').update(JSON.stringify({ preset_version, director_board, slices })).digest('hex');

// One board's prompt: null (the caller falls back to the old composition) without a prompter or a director board; the earlier record of
// the same basis when reuse(basis) finds one (no call); else ONE call. A failed call throws; the caller decides (waves.js logs it).
export async function boardVideoPrompt(ctx, { project_id, workspace_id, bi, seconds, director_board, reuse = () => null }) {
  const skip = reason => { ctx.log?.({ event: 'video_prompt_skipped', board: bi?.node ?? null, reason }); return null; };
  if (!ctx.videoPrompter) return skip('no_prompter');
  if (!director_board) return skip('no_director_board');
  const preset = loadVideoPromptPreset(), slices = boardSlices(bi, seconds);
  const basis = basisOf({ preset_version: preset.version, director_board, slices });
  const earlier = reuse(basis);
  if (earlier) return earlier;
  const image = await bytesOf(ctx, project_id, director_board, { tagged: false });
  const made = await ctx.videoPrompter({ instructions: preset.text, slices, image });
  ctx.log?.({ event: 'video_prompt_made', board: bi.node, model: made.model, basis, usage: made.usage ?? null });
  return { text: made.text, preset: preset.version, model: made.model, basis, director_board, made_at: new Date().toISOString() };
}
