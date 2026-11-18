import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import sharp from 'sharp';
import { beatWindow, clipSeconds } from './routes.js';
import { deliveryOf } from './audio-segment.js';
import { bytesOf } from '../compose/service.js';

// The clip's video prompt (Nik 2026-10-31): OpenAI vision call per director board, before the clip is prepared, writes that
// clip's prompt from the board picture and its time points; it replaces the hand-composed beat text. The preset (the instructions)
// is a versioned file, prompts/video-prompt/vN.md (Nik edits it; a new version is a new file). OpenAI only, never xAI.
// Frozen on the wave's clip item (waves.js), shown before approval, used as written at prepare.
export const VIDEO_PROMPT_MODEL = 'gpt-6-luna', VIDEO_PROMPT_EFFORT = 'medium', VIDEO_PROMPT_MAX_CHARS = 2400;
const DIR = new URL('../../../prompts/video-prompt/', import.meta.url);
const fail = (message, status = 502, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

export const AUDIT_BOARD_SLICES_INSTRUCTIONS = [
  'You are Step 1 (Slice Audit & Continuity Repair) of the video prompt pipeline.',
  'Read the active `board` slices together with `context_before`, `skipped`, `context_after`, `allowed_dialogue`, and `forbidden_context_dialogue`.',
  '1. Resolve any missing subject or pronoun in a mid-sentence `board` slice using the immediately preceding `context_before` or `skipped` beat so the true doer is named explicitly.',
  '2. Complete any truncated split dialogue line using `allowed_dialogue`, and strip any line belonging to `forbidden_context_dialogue`.',
  '3. Compute `entry_state` (incoming pose/action continuity entering window 1) and `exit_state` (outgoing hand-off pose/action at the end of the final window without resolving `context_after` early).',
  '4. Return JSON only: {"repaired_slices":[...],"entry_state":"...","exit_state":"...","issues":["..."]}.',
].join('\n');

// { version: 'v2', text }; a leading vault index header (--- ... ---) is not prompt text and is stripped; the version is env VIDEO_PROMPT_PRESET, else the highest vN.md in the folder.
export function loadVideoPromptPreset(version = process.env.VIDEO_PROMPT_PRESET || null) {
  version ||= readdirSync(DIR).map(f => /^v(\d+)\.md$/.exec(f)?.[1]).filter(Boolean).map(Number).sort((a, b) => b - a).map(n => 'v' + n)[0];
  if (!/^v\d+$/.test(version ?? '')) throw fail('video_prompt_preset_unknown', 500, { version });
  return { version, text: readFileSync(new URL(version + '.md', DIR), 'utf8').replace(/\r\n/g, '\n').replace(/^---\n[\s\S]*?\n---\n/, '').trim() };
}

const textOf = data => (data?.output ?? []).filter(o => o?.type === 'message').flatMap(o => o.content ?? []).filter(c => c?.type === 'output_text').map(c => c.text).join('\n');
// Plain text: no fences, emphasis or heading marks, one line, capped.
const plain = t => String(t ?? '').replace(/```/g, ' ').replace(/\*\*|__|^#+\s*/gm, '').replace(/\s+/g, ' ').trim().slice(0, VIDEO_PROMPT_MAX_CHARS).trim();

// null without OPENAI_API_KEY. ({ step, instructions, slices, image: image Buffer }) -> { text, model, usage, response_id, issues? }
export function openaiVideoPrompter(env, fetchImpl = globalThis.fetch) {
  if (!env.OPENAI_API_KEY) return null;
  const model = env.OPENAI_VIDEO_PROMPT_MODEL || VIDEO_PROMPT_MODEL;
  const callOne = async ({ step, instructions, slices, image }) => {
    const content = [{ type: 'input_text', text: JSON.stringify(slices) }];
    if (image) {
      const small = await sharp(image).resize(2048, 2048, { fit: 'inside', withoutEnlargement: true }).png().toBuffer();
      content.push({ type: 'input_image', image_url: 'data:image/png;base64,' + small.toString('base64'), detail: 'high' });
    }
    const r = await fetchImpl((env.OPENAI_BASE_URL || 'https://api.openai.com/v1') + '/responses', {
      method: 'POST', headers: { authorization: 'Bearer ' + env.OPENAI_API_KEY, 'content-type': 'application/json' }, signal: AbortSignal.timeout(120000),
      body: JSON.stringify({ model, reasoning: { effort: VIDEO_PROMPT_EFFORT }, instructions,
        prompt_cache_key: 'morpheus-video-prompt:' + createHash('sha256').update(String(instructions ?? '')).digest('hex').slice(0, 16),
        input: [{ role: 'user', content }],
        max_output_tokens: 6000 }),
    });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw fail('video_prompt_failed', 502, { status: r.status, code: data?.error?.code ?? null });
    const raw = textOf(data);
    const text = step === 'audit' ? String(raw ?? '').trim() : plain(raw);
    if (!text) throw fail('video_prompt_empty');
    return { text, model, usage: data.usage ?? null, response_id: data.id ?? null };
  };
  return async ({ step, instructions, slices, image }) => {
    if (step !== 'audit' && slices?.has_radius && !slices?.audited) {
      const audited = await auditBoardSlices(slices, { prompter: callOne });
      const res = await callOne({ instructions, slices: audited.slices, image });
      return audited.issues?.length ? { ...res, issues: audited.issues } : res;
    }
    return callOne({ step, instructions, slices, image });
  };
}

const pretty = node => {
  const w = String(node ?? '').split('_').filter(Boolean);
  if (w.length > 1 && ['character', 'person', 'cast', 'location', 'prop'].includes(w[0])) w.shift();
  return w.map(x => x[0].toUpperCase() + x.slice(1)).join(' ');
};
const idOf = x => (x && typeof x === 'object' ? x.node ?? x.name : x);
const nonEmpty = o => Object.fromEntries(Object.entries(o).filter(([, v]) => v != null && v !== '' && !(Array.isArray(v) && !v.length)));

const MID_SENTENCE_START_RE = /^(?:[a-z]|(?:and|but|then|while|as|carrying|holding|dropping|tossing|setting|sliding|turning|stepping|walking|running|he|she|they|him|her)\b)/;

function attachSliceMeta(items, meta) {
  const descriptors = {};
  for (const [k, v] of Object.entries(meta)) {
    descriptors[k] = { value: v, enumerable: false, configurable: true, writable: true };
  }
  if (meta.has_radius || meta.workspace_aspect_ratio) {
    descriptors.toJSON = {
      enumerable: false,
      configurable: true,
      writable: true,
      value() {
        return nonEmpty({
          location_name: this.location_name,
          workspace_aspect_ratio: this.workspace_aspect_ratio,
          entry_state: this.entry_state,
          exit_state: this.exit_state,
          context_before: this.context_before,
          skipped: this.skipped,
          board: [...this],
          context_after: this.context_after,
          allowed_dialogue: this.allowed_dialogue,
          forbidden_context_dialogue: this.forbidden_context_dialogue,
          cut_from: this.cut_from,
          cut_to: this.cut_to,
        });
      },
    };
  }
  Object.defineProperties(items, descriptors);
  return items;
}

// What the model is told about each time point of the board, from Story Atom's board_inputs: its window, the verbatim words, the people
// by name, their movement for that time point and state when known, plus surrounding 3-beat context and dialogue allowlists when present.
export function boardSlices(bi, seconds = clipSeconds(bi?.time_points?.length, bi?.duration_seconds ?? bi?.pick?.duration_seconds), workspace_aspect_ratio = undefined) {
  const names = new Map();
  for (const x of [...(bi?.cast ?? []), ...(bi?.props ?? []), bi?.location]) if (x?.node && x?.name) names.set(x.node, x.name);
  const nameOf = x => (typeof x === 'object' && x?.name) || names.get(idOf(x)) || pretty(idOf(x));
  const topPlaceNode = bi?.location?.node ?? null;
  const topPlaceName = bi?.location?.name ?? (topPlaceNode ? nameOf(topPlaceNode) : null);

  const allowed_dialogue = [];
  const items = (bi?.time_points ?? []).map((tp, idx) => {
    const [t0, t1] = beatWindow(idx, seconds, bi?.time_points?.length);
    const window = `${t0}-${t1}s`;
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
    const isSublocation = Boolean(
      tp.sublocation_name ||
      tp.parent_location ||
      (topPlaceNode && tp.location && tp.location !== topPlaceNode)
    );
    const locName = isSublocation
      ? (topPlaceName || (tp.parent_location ? nameOf(tp.parent_location) : nameOf(tp.location)))
      : (tp.location ? nameOf(tp.location) : topPlaceName);
    const sublocName = isSublocation ? (tp.sublocation_name ?? nameOf(tp.location)) : null;

    const dlg = (tp.dialogue ?? []).map(d => {
      const fullLine = d.full_line ?? d.line;
      const deliv = deliveryOf(d);
      if (fullLine) {
        allowed_dialogue.push(nonEmpty({ window, speaker: d.speaker ? nameOf(d.speaker) : undefined, delivery: deliv, line: fullLine }));
      }
      return nonEmpty({
        speaker: d.speaker,
        line: d.line,
        ...(d.full_line && d.full_line !== d.line ? { full_line: d.full_line } : {}),
        ...(d.delivery || deliv !== 'on_camera' ? { delivery: deliv } : {}),
      });
    });

    return nonEmpty({
      window,
      verbatim: tp.source,
      action: tp.action && tp.action !== tp.source ? tp.action : null,
      dialogue: dlg,
      cast: (tp.cast ?? []).map(nameOf),
      props: (tp.props ?? []).map(nameOf),
      location: locName,
      ...(sublocName && sublocName !== locName ? { sublocation: sublocName } : {}),
      time_of_day: tp.time_of_day,
      movement,
      states,
    });
  });

  const mapContext = (list = []) => list.map(t => nonEmpty({
    time_point: t.time_point,
    after_time_point: t.after_time_point,
    source: t.source,
    action: t.action && t.action !== t.source ? t.action : null,
    dialogue: (t.dialogue ?? []).filter(d => !d.merged_into).map(d => nonEmpty({ speaker: d.speaker, line: d.line, delivery: deliveryOf(d) })),
    cast: (t.cast ?? []).map(nameOf),
    context_only: true,
  }));

  const context_before = mapContext(bi?.context_before);
  const skipped = mapContext(bi?.skipped);
  const context_after = mapContext(bi?.context_after);

  const allowedLineSet = new Set(allowed_dialogue.map(d => String(d.line ?? '').trim()));
  const forbidden_context_dialogue = [];
  for (const [source_kind, list] of [['context_before', bi?.context_before ?? []], ['skipped', bi?.skipped ?? []], ['context_after', bi?.context_after ?? []]]) {
    for (const t of list) {
      for (const d of t.dialogue ?? []) {
        const line = String(d?.line ?? '').trim();
        if (!line || d?.merged_into || allowedLineSet.has(line)) continue;
        if ([...allowedLineSet].some(a => a.includes(line))) continue;
        forbidden_context_dialogue.push(nonEmpty({ time_point: t.time_point, source_kind, speaker: d.speaker, line }));
      }
    }
  }

  const hasSplitDialogue = (bi?.time_points ?? []).some(tp => (tp.dialogue ?? []).some(d => d.full_line && d.full_line !== d.line));
  const hasMidSentence = items.some(s => MID_SENTENCE_START_RE.test(String(s.verbatim ?? '').trim())) && (context_before.length > 0 || skipped.length > 0);
  const has_radius = Boolean(
    context_before.length ||
    skipped.length ||
    context_after.length ||
    bi?.cut_from ||
    bi?.cut_to ||
    bi?.entry_state ||
    bi?.exit_state ||
    hasSplitDialogue ||
    hasMidSentence
  );

  return attachSliceMeta(items, {
    board: [...items],
    location_name: topPlaceName ?? items[0]?.location ?? null,
    ...(workspace_aspect_ratio ? { workspace_aspect_ratio } : {}),
    allowed_dialogue,
    forbidden_context_dialogue,
    context_before,
    skipped,
    context_after,
    cut_from: bi?.cut_from ?? null,
    cut_to: bi?.cut_to ?? null,
    entry_state: bi?.entry_state ?? null,
    exit_state: bi?.exit_state ?? null,
    issues: [],
    has_radius,
  });
}

function subjectFromBeat(beat, castNames = []) {
  if (!beat) return null;
  const text = String(beat.action || beat.source || '').trim();
  for (const name of castNames) {
    if (name && new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(text)) return name;
  }
  if (Array.isArray(beat.cast) && beat.cast.length === 1) return beat.cast[0];
  return null;
}

function repairSubjectText(text, subject) {
  const t = String(text ?? '').trim();
  if (!t || !subject) return t;
  if (new RegExp(`^${subject.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(t)) return t;
  if (/^(?:and|but|then)\s+/i.test(t)) return `${subject} ${t.replace(/^(?:and|but|then)\s+/i, '')}`;
  if (/^(?:he|she|they)\s+/i.test(t)) return `${subject} ${t.replace(/^(?:he|she|they)\s+/i, '')}`;
  if (/^[a-z]/.test(t)) return `${subject} ${t}`;
  return t;
}

/**
 * Step 1 of the Two-Step `gpt-6-luna` flow: audits & repairs active board slices using the 3-beat radius context
 * (`context_before`, `skipped`, `context_after`), reconstructs split dialogue from `allowed_dialogue`, strips leaked
 * `forbidden_context_dialogue`, resolves missing mid-sentence subjects/doers, computes `entry_state` and `exit_state`,
 * and records `issues` for the conversation.
 */
export async function auditBoardSlices(slicesOrBi, { bi = null, prompter = null, seconds } = {}) {
  const baseSlices = Array.isArray(slicesOrBi) ? slicesOrBi : boardSlices(slicesOrBi, seconds);
  const sourceBi = bi ?? (!Array.isArray(slicesOrBi) ? slicesOrBi : null);
  const castNames = [...new Set([
    ...(sourceBi?.cast ?? []).map(c => c.name).filter(Boolean),
    ...baseSlices.flatMap(s => s.cast ?? []),
    ...(baseSlices.context_before ?? []).flatMap(c => c.cast ?? []),
    ...(baseSlices.skipped ?? []).flatMap(c => c.cast ?? []),
  ])];

  const issues = [...(baseSlices.issues ?? [])];
  const forbiddenLines = (baseSlices.forbidden_context_dialogue ?? []).map(f => String(f.line ?? '').trim()).filter(Boolean);

  const repairedItems = baseSlices.map((s, idx) => {
    const item = {
      ...s,
      ...(s.dialogue ? { dialogue: s.dialogue.map(d => ({ ...d })) } : {}),
    };
    const tpId = sourceBi?.time_points?.[idx]?.time_point ?? null;
    const prevTpId = idx > 0 ? sourceBi?.time_points?.[idx - 1]?.time_point ?? null : null;
    const prevContext = idx === 0
      ? (baseSlices.context_before ?? []).at(-1)
      : (baseSlices.skipped ?? []).filter(sk => !prevTpId || sk.after_time_point === prevTpId).at(-1);

    // 1. Complete split dialogue from full_line / allowed_dialogue
    if (item.dialogue?.length) {
      item.dialogue = item.dialogue.filter(d => {
        const line = String(d.line ?? '').trim();
        if (forbiddenLines.includes(line)) {
          issues.push(`Removed leaked context dialogue "${line}" from ${item.window}.`);
          return false;
        }
        return true;
      }).map(d => {
        const full = d.full_line || (baseSlices.allowed_dialogue ?? []).find(a => a.window === item.window && a.line && a.line !== d.line && a.line.includes(d.line))?.line;
        if (full && full !== d.line) {
          issues.push(`Reconstructed split dialogue for ${d.speaker || 'speaker'} in ${item.window}: "${full}".`);
          const { full_line: _, ...rest } = d;
          return { ...rest, line: full };
        }
        const { full_line: _, ...rest } = d;
        return rest;
      });
      if (!item.dialogue.length) delete item.dialogue;
    }

    // 2. Strip any forbidden context dialogue from verbatim/action text
    for (const fLine of forbiddenLines) {
      const esc = fLine.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const re = new RegExp(`["\\u201C']?${esc}["\\u201D']?`, 'gi');
      if (item.verbatim && re.test(item.verbatim)) {
        item.verbatim = item.verbatim.replace(re, '').replace(/\s+/g, ' ').trim();
        issues.push(`Stripped forbidden context dialogue "${fLine}" from ${item.window} verbatim text.`);
      }
      if (item.action && re.test(item.action)) {
        item.action = item.action.replace(re, '').replace(/\s+/g, ' ').trim();
      }
    }

    // 3. Resolve missing mid-sentence subject/doer from preceding context_before or skipped beat
    const needsSubject = MID_SENTENCE_START_RE.test(String(item.verbatim ?? '').trim()) || MID_SENTENCE_START_RE.test(String(item.action ?? '').trim());
    if (needsSubject && prevContext) {
      const subject = subjectFromBeat(prevContext, castNames);
      if (subject) {
        const nextVerbatim = repairSubjectText(item.verbatim, subject);
        const nextAction = item.action ? repairSubjectText(item.action, subject) : null;
        if (nextVerbatim !== item.verbatim || nextAction !== item.action) {
          item.verbatim = nextVerbatim;
          if (nextAction) item.action = nextAction;
          item.doer = subject;
          if ( Array.isArray(item.cast) && !item.cast.includes(subject) ) item.cast = [subject, ...item.cast];
          issues.push(`Resolved missing subject "${subject}" in ${item.window}${tpId ? ` (${tpId})` : ''} from preceding context (${prevContext.time_point}).`);
        }
      }
    }
    return item;
  });

  for (const sk of baseSlices.skipped ?? []) {
    issues.push(`Skipped ${sk.time_point} inside board span${sk.after_time_point ? ` after ${sk.after_time_point}` : ''}: context-only beat must not be depicted.`);
  }
  if (baseSlices.cut_from) {
    issues.push(`Non-consecutive cut from ${baseSlices.cut_from.time_point} entering ${repairedItems[0]?.window ?? '0-8s'}.`);
  }

  let entry_state = baseSlices.entry_state ?? null;
  if (!entry_state) {
    const lastBefore = (baseSlices.context_before ?? []).at(-1);
    if (lastBefore) entry_state = `Continuing from ${lastBefore.time_point}: ${lastBefore.action || lastBefore.source}`;
    else if (baseSlices.cut_from) entry_state = `Cut from ${baseSlices.cut_from.time_point}: ${baseSlices.cut_from.action || baseSlices.cut_from.source}`;
  }

  let exit_state = baseSlices.exit_state ?? null;
  if (!exit_state) {
    const firstAfter = (baseSlices.context_after ?? [])[0];
    if (firstAfter) {
      exit_state = `Hold open hand-off toward ${firstAfter.time_point} (${firstAfter.action || firstAfter.source}) without performing or resolving ${firstAfter.time_point} early.`;
      const lastSlice = repairedItems.at(-1);
      if (lastSlice?.verbatim && !/[.!?…"”']$/.test(lastSlice.verbatim.trim())) {
        issues.push(`Final window (${lastSlice.window}) ends mid-sentence before ${firstAfter.time_point}; hold open on exit_state.`);
      }
    } else if (baseSlices.cut_to) {
      exit_state = `Hold final pose cleanly before cut to ${baseSlices.cut_to.time_point}.`;
    }
  }

  let finalItems = repairedItems;
  let finalIssues = issues;
  if (typeof prompter === 'function') {
    const draft = attachSliceMeta(repairedItems, {
      board: [...repairedItems],
      location_name: baseSlices.location_name,
      allowed_dialogue: baseSlices.allowed_dialogue,
      forbidden_context_dialogue: baseSlices.forbidden_context_dialogue,
      context_before: baseSlices.context_before,
      skipped: baseSlices.skipped,
      context_after: baseSlices.context_after,
      cut_from: baseSlices.cut_from,
      cut_to: baseSlices.cut_to,
      entry_state,
      exit_state,
      issues,
      has_radius: true,
      audited: true,
    });
    const auditRes = await prompter({ step: 'audit', instructions: AUDIT_BOARD_SLICES_INSTRUCTIONS, slices: draft });
    if (auditRes?.repaired_slices && Array.isArray(auditRes.repaired_slices)) {
      finalItems = auditRes.repaired_slices;
    } else if (typeof auditRes?.text === 'string' && auditRes.text.trim().startsWith('{')) {
      try {
        const parsed = JSON.parse(auditRes.text);
        const nextSlices = parsed.repaired_slices ?? parsed.slices;
        if (Array.isArray(nextSlices) && nextSlices.length === repairedItems.length) {
          finalItems = nextSlices;
        }
        if (typeof parsed.entry_state === 'string' && parsed.entry_state.trim()) entry_state = parsed.entry_state.trim();
        if (typeof parsed.exit_state === 'string' && parsed.exit_state.trim()) exit_state = parsed.exit_state.trim();
        if (Array.isArray(parsed.issues)) {
          finalIssues = parsed.issues;
        }
      } catch { /* non-JSON response from a single-step mock prompter; keep deterministic repairs */ }
    }
    if (Array.isArray(auditRes?.issues)) {
      finalIssues = auditRes.issues;
    }
  }

  const slices = attachSliceMeta(finalItems, {
    board: [...finalItems],
    location_name: baseSlices.location_name,
    workspace_aspect_ratio: baseSlices.workspace_aspect_ratio,
    allowed_dialogue: baseSlices.allowed_dialogue,
    forbidden_context_dialogue: baseSlices.forbidden_context_dialogue,
    context_before: baseSlices.context_before,
    skipped: baseSlices.skipped,
    context_after: baseSlices.context_after,
    cut_from: baseSlices.cut_from,
    cut_to: baseSlices.cut_to,
    entry_state,
    exit_state,
    issues: finalIssues,
    has_radius: baseSlices.has_radius,
    audited: typeof prompter === 'function',
  });

  return { slices, repaired_slices: finalItems, entry_state, exit_state, issues: finalIssues };
}
export const auditSlices = auditBoardSlices;

export const basisOf = ({ preset_version, director_board, slices }) => createHash('sha256').update(JSON.stringify({ preset_version, director_board, slices })).digest('hex');

// One board's prompt: null (the caller falls back to the old composition) without a prompter or a director board; the earlier record of
// the same basis when reuse(basis) finds one (no call); else Step 1 (audit when radius context is present) + Step 2 (vision prompt).
export async function boardVideoPrompt(ctx, { project_id, workspace_id, bi, seconds, director_board, workspace_aspect_ratio, reuse = () => null }) {
  const skip = reason => { ctx.log?.({ event: 'video_prompt_skipped', board: bi?.node ?? null, reason }); return null; };
  if (!ctx.videoPrompter) return skip('no_prompter');
  if (!director_board) return skip('no_director_board');
  const preset = loadVideoPromptPreset(), rawSlices = boardSlices(bi, seconds, workspace_aspect_ratio);
  const basis = basisOf({ preset_version: preset.version, director_board, slices: rawSlices });
  const earlier = reuse(basis);
  if (earlier) return earlier;
  let slices = rawSlices;
  let issues = [];
  if (rawSlices.has_radius) {
    // The slice auditor runs without a model: there is no paid auditor on any route (ctx.videoSliceAuditor was never wired).
    const audited = await auditBoardSlices(rawSlices, { bi, prompter: null, seconds });
    slices = audited.slices;
    issues = audited.issues;
  }
  const image = await bytesOf(ctx, project_id, director_board, { tagged: false });
  const made = await ctx.videoPrompter({ instructions: preset.text, slices, image });
  if (Array.isArray(made?.issues) && made.issues.length) issues = made.issues;
  ctx.log?.({ event: 'video_prompt_made', board: bi.node, model: made.model, basis, usage: made.usage ?? null, ...(issues.length ? { issues } : {}) });
  return {
    text: made.text,
    preset: preset.version,
    model: made.model,
    basis,
    director_board,
    made_at: new Date().toISOString(),
    ...(issues.length ? { issues } : {}),
  };
}
