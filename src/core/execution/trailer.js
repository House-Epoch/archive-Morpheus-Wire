import { createHash } from 'node:crypto';
import { BOARD_MAX_FRAMES, DEFAULT_BOARD_FRAMES, SECONDS_PER_TIME_POINT } from './routes.js';
// The deterministic fallback planner (no model answer) picks windows of the default board size; a model's pick keeps its own size (1 to 6 frames).
const FALLBACK_BOARD_FRAMES = DEFAULT_BOARD_FRAMES;
import { linkMedia } from './links.js';

export const TRAILER_MODEL = 'gpt-6-luna', TRAILER_EFFORT = 'high';
export const TRAILER_ROLES = Object.freeze(['hook', 'world', 'inciting', 'setup', 'escalation', 'turn', 'button', 'premise']);
export const DEFAULT_TRAILER_ARC = Object.freeze(['hook', 'setup', 'turn', 'escalation', 'button']);
const fail = (message, status = 409, details) => Object.assign(Error(message), { status, ...(details ? { details } : {}) });

const runsByRepo = new WeakMap();
const fallbackRuns = new Map();
function runsFor(ctx) {
  const key = ctx?.repo;
  if (!key || typeof key !== 'object') return fallbackRuns;
  let map = runsByRepo.get(key);
  if (!map) {
    map = new Map();
    runsByRepo.set(key, map);
  }
  return map;
}

const textOf = data => (data?.output ?? []).filter(o => o?.type === 'message').flatMap(o => o.content ?? []).filter(c => c?.type === 'output_text').map(c => c.text).join('\n');
const parseJson = text => {
  const s = String(text ?? '').trim();
  const m = /```(?:json)?\s*([\s\S]*?)```/i.exec(s);
  const raw = m ? m[1].trim() : s;
  const start = raw.indexOf('{'), end = raw.lastIndexOf('}');
  return JSON.parse(start >= 0 && end > start ? raw.slice(start, end + 1) : raw);
};

export function openaiTrailerPlanner(env, fetchImpl = globalThis.fetch) {
  if (!env?.OPENAI_API_KEY) return null;
  const model = env.OPENAI_TRAILER_MODEL || TRAILER_MODEL;
  return async ({ instructions, payload }) => {
    let r;
    try {
      r = await fetchImpl((env.OPENAI_BASE_URL || 'https://api.openai.com/v1') + '/responses', {
        method: 'POST',
        headers: { authorization: 'Bearer ' + env.OPENAI_API_KEY, 'content-type': 'application/json' },
        signal: AbortSignal.timeout(Number(env.OPENAI_TRAILER_TIMEOUT_MS) || 120000),
        body: JSON.stringify({
          model,
          reasoning: { effort: TRAILER_EFFORT },
          instructions,
          prompt_cache_key: 'morpheus-trailer-planner:' + createHash('sha256').update(String(instructions ?? '')).digest('hex').slice(0, 16),
          input: [{ role: 'user', content: [{ type: 'input_text', text: JSON.stringify(payload) }] }],
          max_output_tokens: 8000,
        }),
      });
    } catch (error) {
      throw fail('trailer_planner_failed', 502, { reason: error?.message || 'request_failed' });
    }
    const data = await r.json().catch(() => null);
    if (!r.ok) throw fail('trailer_planner_failed', 502, { status: r.status, code: data?.error?.code ?? null });
    let parsed;
    try {
      parsed = parseJson(textOf(data));
    } catch (error) {
      throw fail('trailer_planner_failed', 502, { reason: 'invalid_planner_json' });
    }
    return { parsed, model, usage: data?.usage ?? null, response_id: data?.id ?? null };
  };
}

export const TRAILER_PLANNER_INSTRUCTIONS = [
  'You are a trailer editor selecting complete board beats for a trailer workspace.',
  'A board is 1 to 6 consecutive time points in the same top-level location, one storyboard frame per time point, and 1 clip comes from 1 board. Time points are sequential narrative beats with no fixed duration in the graph; clip duration_seconds belongs to each board pick so the board_budget picks sum to target_seconds.',
  'Size each pick to its beat: as many time points (1 to 6) as the moment needs.',
  'Structure picks in trailer arc order: hook -> setup/world/inciting -> turn -> escalation -> button, stopping before the spoiler_line unless allow_late_story is true.',
  'Never cut a beat mid-sentence or split a spoken dialogue line across a pick boundary.',
  'Never repeat any time point across picks.',
  'When include_narration is true, write a narration_script ([{ span_index, after_pick_id, at_seconds, line, voice_direction }]) that bridges cuts in trailer tone, avoids spoilers past the turn, and never repeats words from on_screen_dialogue.',
  'Return strict JSON: { "picks": [{ "pick_id", "role", "beat", "time_points", "duration_seconds", "reason", "narration_span"? }], "narration_script": [...] }.',
].join(' ');

function topLocOf(locId, locParents) {
  let cur = locId || null;
  const seen = new Set();
  while (cur && locParents.get(cur) && !seen.has(cur)) {
    seen.add(cur);
    cur = locParents.get(cur);
  }
  return cur;
}

function normTimePoints(rawTps = [], nodes = []) {
  const locParents = new Map();
  const names = new Map();
  for (const n of nodes) {
    const id = n.id ?? n.node;
    if (!id) continue;
    if (n.name) names.set(id, n.name);
    if (n.kind === 'locations' && n.fields?.parent) locParents.set(id, n.fields.parent);
  }
  return rawTps.map((t, idx) => {
    const id = t.time_point ?? t.id ?? `time_point_${String(idx + 1).padStart(4, '0')}`;
    const rawLoc = t.parent_location || t.location || null;
    const location = topLocOf(rawLoc, locParents);
    const verbatim = String(t.verbatim ?? t.source ?? t.text ?? t.action ?? '').trim();
    const action = String(t.action ?? t.verbatim ?? t.source ?? t.text ?? '').trim();
    const dialogue = Array.isArray(t.dialogue)
      ? t.dialogue
          .map(d => (typeof d === 'string' ? { line: d } : d))
          .filter(d => d && typeof d.line === 'string' && d.line.trim())
          .map(d => ({ ...(d.speaker ? { speaker: names.get(d.speaker) || d.speaker } : {}), line: d.line.trim() }))
      : [];
    const cast = Array.isArray(t.cast) ? t.cast.filter(Boolean) : [];
    return { id, index: idx, location, raw_location: t.location || null, verbatim, action, dialogue, cast };
  });
}

// Checks whether tpA -> tpB is mid-sentence or splits an open dialogue quote across adjacent time points in the same location.
function splitsSentenceOrDialogue(tpA, tpB) {
  if (!tpA || !tpB) return false;
  if (tpA.location && tpB.location && tpA.location !== tpB.location) return false;
  const aText = tpA.verbatim || tpA.action || '';
  const bText = tpB.verbatim || tpB.action || '';
  if (aText && !/[.!?…"”'’)\]]\s*$/.test(aText)) return true;
  if (bText && /^[a-z,;:]/.test(bText)) return true;
  const openQuotesA = (aText.match(/["“”]/g) || []).length % 2 === 1;
  if (openQuotesA) return true;
  const aLast = tpA.dialogue?.at(-1), bFirst = tpB.dialogue?.[0];
  if (aLast && !/[.!?…"”'’]\s*$/.test(aLast.line)) return true;
  if (bFirst && /^[a-z]/.test(bFirst.line) && (!aLast || aLast.speaker === bFirst.speaker)) return true;
  return false;
}

const tpNum = id => Number(/^time_point_(\d+)$/.exec(String(id || ''))?.[1] || 0);
const areConsecutiveTps = (tpA, tpB) => { const a = tpNum(tpA?.id ?? tpA), b = tpNum(tpB?.id ?? tpB); return !a || !b || (b - a === 1); };

/**
 * Expands a seed index (or range) into a complete beat of up to maxLen (1 to 6; default 4) consecutive time points in the same location.
 * First heals any split sentence/dialogue boundary; then, if fillFullBoard is true, expands within the same scene up to maxLen
 * (used by the deterministic fallback planner; a model pick is passed with fillFullBoard false and keeps its own size).
 */
export function expandCompleteBeat(tps, startIdx, endIdx = startIdx, maxLen = DEFAULT_BOARD_FRAMES, used = new Set(), fillFullBoard = true) {
  let lo = startIdx, hi = Math.min(tps.length - 1, Math.max(startIdx, endIdx));
  if (lo < 0 || lo >= tps.length) return [];
  if ((hi - lo + 1) > maxLen) hi = lo + maxLen - 1;
  const loc = tps[lo]?.location || null;
  const sameLoc = idx => {
    const l = tps[idx]?.location || null;
    return !loc || !l || l === loc;
  };
  for (let i = lo + 1; i <= hi; i++) {
    if (!sameLoc(i) || !areConsecutiveTps(tps[i - 1], tps[i]) || used.has(tps[i].id)) {
      hi = i - 1;
      break;
    }
  }
  while (lo > 0 && (hi - lo + 1) < maxLen && !used.has(tps[lo - 1].id) && sameLoc(lo - 1) && areConsecutiveTps(tps[lo - 1], tps[lo]) && splitsSentenceOrDialogue(tps[lo - 1], tps[lo])) {
    lo--;
  }
  while (hi + 1 < tps.length && (hi - lo + 1) < maxLen && !used.has(tps[hi + 1].id) && sameLoc(hi + 1) && areConsecutiveTps(tps[hi], tps[hi + 1]) && splitsSentenceOrDialogue(tps[hi], tps[hi + 1])) {
    hi++;
  }
  if (fillFullBoard && (hi - lo + 1) < maxLen) {
    while (hi + 1 < tps.length && (hi - lo + 1) < maxLen && !used.has(tps[hi + 1].id) && sameLoc(hi + 1) && areConsecutiveTps(tps[hi], tps[hi + 1])) {
      hi++;
    }
    while (lo > 0 && (hi - lo + 1) < maxLen && !used.has(tps[lo - 1].id) && sameLoc(lo - 1) && areConsecutiveTps(tps[lo - 1], tps[lo])) {
      lo--;
    }
  }
  return tps.slice(lo, hi + 1);
}

const STOP_WORDS = new Set(['the', 'and', 'for', 'that', 'this', 'with', 'from', 'into', 'over', 'under', 'through', 'before', 'after', 'every', 'when', 'where', 'what', 'while', 'their', 'there', 'here', 'have', 'will', 'your', 'they', 'them', 'were', 'been', 'only', 'just', 'like', 'some', 'more', 'than', 'then', 'very', 'into', 'upon', 'about']);
const contentWords = text => (String(text ?? '').toLowerCase().match(/[a-z]{3,}/g) || []).filter(w => !STOP_WORDS.has(w));

function sanitizeNarrationLine(line, forbiddenWords, role, index) {
  const words = String(line ?? '').trim().split(/\s+/).filter(Boolean);
  const filtered = words.filter(w => {
    const clean = w.toLowerCase().replace(/[^a-z]/g, '');
    return clean.length < 3 || !forbiddenWords.has(clean);
  });
  let out = filtered.join(' ').replace(/\s+([,.;!?])/g, '$1').trim();
  const hasForbidden = contentWords(out).some(w => forbiddenWords.has(w));
  if (!out || out.split(/\s+/).length < 4 || hasForbidden) {
    const fallbacks = [
      'One quiet choice changes everything.',
      'Beneath the surface, the pressure rises.',
      'Every secret demands a reckoning.',
      'No turning back once the line is crossed.',
      'Before dawn, the truth comes due.',
    ];
    for (const cand of fallbacks) {
      if (!contentWords(cand).some(w => forbiddenWords.has(w))) return cand;
    }
    return `Moment ${index + 1} shifts the balance.`;
  }
  return out;
}

function computeSpoilerCutoff(tps) {
  const n = tps.length;
  if (n < 8) return { cutoffIndex: n, beforeTimePoint: null };
  const idx = Math.floor(n * 0.75);
  return { cutoffIndex: idx, beforeTimePoint: tps[idx]?.id ?? null };
}

function groupContiguousSegments(tps) {
  const segments = [];
  for (const tp of tps) {
    const cur = segments.at(-1), prev = cur?.at(-1);
    const sameLoc = !prev || !prev.location || !tp.location || prev.location === tp.location;
    if (cur && sameLoc && areConsecutiveTps(prev, tp)) cur.push(tp);
    else segments.push([tp]);
  }
  return segments;
}

function selectCandidateWindows(eligibleTps, maxWindows = 12) {
  const segments = groupContiguousSegments(eligibleTps);
  const windows = [];
  for (const seg of segments) {
    if (seg.length < FALLBACK_BOARD_FRAMES) continue;
    let bestInSeg = null;
    for (let s = 0; s <= seg.length - FALLBACK_BOARD_FRAMES; s++) {
      const win = seg.slice(s, s + FALLBACK_BOARD_FRAMES);
      const openStart = s > 0 && splitsSentenceOrDialogue(seg[s - 1], win[0]);
      const openEnd = (s + FALLBACK_BOARD_FRAMES < seg.length) && splitsSentenceOrDialogue(win[FALLBACK_BOARD_FRAMES - 1], seg[s + FALLBACK_BOARD_FRAMES]);
      const score = 10 + (win[0].location ? 20 : 0) + (win.some(t => t.dialogue?.length > 0) ? 25 : 0) + (win.every(t => (t.action || t.verbatim).length >= 10) ? 20 : 0) + (!openStart && !openEnd ? 25 : 0) + (win.some(t => t.cast?.length > 0) ? 10 : 0);
      if (!bestInSeg || score > bestInSeg.score) bestInSeg = { win, score };
    }
    if (bestInSeg) windows.push(bestInSeg.win);
  }
  if (windows.length <= maxWindows) return windows;
  const sampled = [];
  for (let i = 0; i < maxWindows; i++) {
    const idx = maxWindows === 1 ? 0 : Math.round((i / (maxWindows - 1)) * (windows.length - 1));
    if (!sampled.includes(windows[idx])) sampled.push(windows[idx]);
  }
  return sampled;
}

function hydrateTpFromMap(t, mapTp) {
  const base = typeof t === 'string' ? { time_point: t } : (t || {});
  if (!mapTp) return base;
  const id = base.time_point ?? base.id ?? mapTp.id;
  const location = base.location || mapTp.place || mapTp.location || null;
  const parent_location = base.parent_location || mapTp.parent_location || null;
  const verbatim = (base.verbatim || base.source || mapTp.clean_text || mapTp.text || '').trim();
  const action = (base.action || mapTp.resolved_action || mapTp.action || verbatim).trim();
  const dialogue = Array.isArray(base.dialogue) && base.dialogue.length
    ? base.dialogue
    : (Array.isArray(mapTp.dialogue)
        ? mapTp.dialogue.map(d => (typeof d === 'string' ? { line: d } : d)).filter(d => d && typeof d.line === 'string' && d.line.trim()).map(d => ({ ...(d.speaker_name || d.speaker ? { speaker: d.speaker_name || d.speaker } : {}), line: d.line.trim() }))
        : []);
  const cast = Array.isArray(base.cast) && base.cast.length ? base.cast : (Array.isArray(mapTp.cast) ? mapTp.cast : []);
  return { ...base, time_point: id, location, ...(parent_location ? { parent_location } : {}), verbatim, action, dialogue, cast };
}

function deterministicTrailerPlan(eligible, targetCount, includeNarration, targetSeconds = 60, explicitBoardBudget = null) {
  const used = new Set();
  const picks = [];
  const n = eligible.length;
  const boardBudget = Number(explicitBoardBudget) > 0 ? Number(explicitBoardBudget) : Math.max(1, Math.ceil(targetCount / FALLBACK_BOARD_FRAMES));
  const perPickSeconds = Math.max(4, Math.min(30, Math.round(Number(targetSeconds || 60) / Math.max(1, boardBudget))));
  const candWindows = selectCandidateWindows(eligible, Math.max(boardBudget, DEFAULT_TRAILER_ARC.length));
  if (candWindows.length >= 1) {
    const count = Math.min(boardBudget, candWindows.length);
    const windowSeconds = Math.max(4, Math.min(30, Math.round(Number(targetSeconds || 60) / Math.max(1, count))));
    for (let i = 0; i < count; i++) {
      const idx = count === 1 ? 0 : Math.round((i / (count - 1)) * (candWindows.length - 1));
      const beat = candWindows[idx].filter(b => !used.has(b.id)).slice(0, FALLBACK_BOARD_FRAMES);
      if (!beat.length) continue;
      for (const b of beat) used.add(b.id);
      const role = DEFAULT_TRAILER_ARC[Math.min(picks.length, DEFAULT_TRAILER_ARC.length - 1)];
      picks.push({
        pick_id: `pick_${picks.length + 1}_${role}`,
        role,
        beat: beat[0].action || beat[0].verbatim || `${role} beat`,
        time_points: beat.map(b => b.id),
        duration_seconds: windowSeconds,
        reason: `Complete ${role} beat at ${beat[0].location || 'scene'} (${beat.length} frames, ${windowSeconds}s).`,
      });
    }
    if (picks.length) return { picks, narration_script: includeNarration ? [] : [] };
  }
  const desiredPicks = Math.min(Math.max(DEFAULT_TRAILER_ARC.length, boardBudget), Math.max(2, boardBudget), n);
  const anchors = [];
  for (let i = 0; i < desiredPicks; i++) {
    const frac = desiredPicks === 1 ? 0 : i / (desiredPicks - 1);
    anchors.push(Math.min(n - 1, Math.round(frac * (n - 1))));
  }

  let totalTps = 0;
  for (let i = 0; i < anchors.length && totalTps < targetCount; i++) {
    let seed = anchors[i];
    while (seed < n && used.has(eligible[seed].id)) seed++;
    if (seed >= n) {
      seed = eligible.findIndex(t => !used.has(t.id));
      if (seed < 0) break;
    }
    const remainingBudget = Math.max(1, targetCount - totalTps);
    const maxForPick = Math.min(FALLBACK_BOARD_FRAMES, remainingBudget);
    const beat = expandCompleteBeat(eligible, seed, seed, maxForPick, used, true);
    if (!beat.length) continue;
    for (const b of beat) used.add(b.id);
    totalTps += beat.length;
    const role = DEFAULT_TRAILER_ARC[Math.min(i, DEFAULT_TRAILER_ARC.length - 1)];
    const pick_id = `pick_${i + 1}_${role}`;
    picks.push({
      pick_id,
      role,
      beat: beat[0].action || beat[0].verbatim || `${role} beat`,
      time_points: beat.map(b => b.id),
      duration_seconds: perPickSeconds,
      reason: `Complete ${role} beat at ${beat[0].location || 'scene'} (${beat.length} frames, ${perPickSeconds}s).`,
    });
  }

  return { picks, narration_script: includeNarration ? [] : [] };
}

function finalizePicks(rawPicks, tps, targetCount, includeNarration, rawNarration = [], targetSeconds = 60) {
  const defaultPickSeconds = Math.max(4, Math.min(30, Math.round(Number(targetSeconds || 60) / Math.max(1, (rawPicks || []).length || 1))));
  const byId = new Map(tps.map(t => [t.id, t])), idxById = new Map(tps.map((t, i) => [t.id, i]));
  const used = new Set();
  const picks = [];

  for (const rp of rawPicks || []) {
    const reqIds = (Array.isArray(rp?.time_points) ? rp.time_points : []).filter(id => byId.has(id) && !used.has(id));
    if (!reqIds.length) continue;
    const firstIdx = idxById.get(reqIds[0]);
    const lastIdx = idxById.get(reqIds.at(-1));
    const remainingBudget = Math.max(1, targetCount - used.size);
    // The model's pick keeps its own size (1 to 6 frames); it is only healed where it splits a sentence or a spoken line, never padded to a size.
    const maxForPick = Math.min(BOARD_MAX_FRAMES, Math.max(reqIds.length, remainingBudget));
    const beat = expandCompleteBeat(tps, firstIdx, lastIdx, maxForPick, used, false);
    const finalBeat = beat.filter(b => !used.has(b.id)).slice(0, BOARD_MAX_FRAMES);
    if (!finalBeat.length) continue;
    for (const b of finalBeat) used.add(b.id);
    const role = TRAILER_ROLES.includes(rp.role) ? rp.role : DEFAULT_TRAILER_ARC[Math.min(picks.length, DEFAULT_TRAILER_ARC.length - 1)];
    const board_index = picks.length + 1;
    const pick_id = typeof rp.pick_id === 'string' && /^[a-z0-9_]+$/i.test(rp.pick_id) ? rp.pick_id : `pick_${board_index}_${role}`;
    const on_screen_dialogue = finalBeat.flatMap(b => b.dialogue || []);
    const location = finalBeat.find(b => b.location)?.location ?? null;
    const cast = [...new Set(finalBeat.flatMap(b => b.cast || []))];
    const beatSummary = typeof rp.beat === 'string' && rp.beat.trim()
      ? rp.beat.trim()
      : (finalBeat[0].action || finalBeat[0].verbatim || `${role} beat`).slice(0, 140);
    const cells = finalBeat.map((b, cIdx) => ({
      cell: cIdx + 1,
      time_point: b.id,
      preview: (b.action || b.verbatim || '').slice(0, 140),
    }));
    picks.push({
      pick_id,
      board_index,
      role,
      beat: beatSummary,
      time_points: finalBeat.map(b => b.id),
      frames: finalBeat.length,
      cells,
      location,
      cast,
      on_screen_dialogue,
      duration_seconds: Number(rp.duration_seconds) > 0 ? Number(rp.duration_seconds) : defaultPickSeconds,
      reason: typeof rp.reason === 'string' && rp.reason.trim()
        ? rp.reason.trim()
        : `Complete ${role} beat (${finalBeat.length} frames, ${Number(rp.duration_seconds) > 0 ? Number(rp.duration_seconds) : defaultPickSeconds}s).`,
    });
    if (used.size >= targetCount) break;
  }

  const allDialogueWords = new Set(
    picks.flatMap(p => p.on_screen_dialogue.flatMap(d => contentWords(d.line)))
  );

  const narration_script = [];
  if (includeNarration && picks.length > 0) {
    let elapsed = 0;
    const pickStartSec = new Map();
    for (const p of picks) {
      pickStartSec.set(p.pick_id, elapsed);
      elapsed += Number(p.duration_seconds) > 0 ? Number(p.duration_seconds) : p.time_points.length * SECONDS_PER_TIME_POINT;
    }
    const turnIdx = Math.max(0, picks.findIndex(p => p.role === 'turn'));
    const rawSpans = Array.isArray(rawNarration) && rawNarration.length ? rawNarration : picks.slice(0, Math.min(3, picks.length)).map((p, i) => ({
      span_index: i + 1,
      after_pick_id: p.pick_id,
      at_seconds: pickStartSec.get(p.pick_id) ?? 0,
      line: '',
      voice_direction: i === 0 ? 'low, intriguing trailer narrator' : 'tense, measured trailer cadence',
    }));

    for (const [i, s] of rawSpans.entries()) {
      const targetPick = picks.find(p => p.pick_id === s.after_pick_id) || picks[Math.min(i, turnIdx >= 0 ? turnIdx : picks.length - 1)];
      const at_seconds = typeof s.at_seconds === 'number' && s.at_seconds >= 0 ? s.at_seconds : (pickStartSec.get(targetPick.pick_id) ?? 0);
      const line = sanitizeNarrationLine(s.line, allDialogueWords, targetPick.role, i);
      const voice_direction = typeof s.voice_direction === 'string' && s.voice_direction.trim() ? s.voice_direction.trim() : 'measured cinematic trailer narrator';
      const entry = {
        span_index: i + 1,
        after_pick_id: targetPick.pick_id,
        at_seconds,
        line,
        voice_direction,
      };
      narration_script.push(entry);
      if (!targetPick.narration_span) {
        targetPick.narration_span = { span_index: entry.span_index, at_seconds: entry.at_seconds, line: entry.line, voice_direction: entry.voice_direction };
      }
    }
  }

  return { picks, narration_script };
}

async function findReuseCandidates(ctx, project_id, workspace_id, picks) {
  if (!ctx?.repo?.media) return [];
  const reuse_candidates = [];
  for (const p of picks) {
    for (const tp of p.time_points) {
      const res = await ctx.repo.media(ctx.owner, 'node_links', { project_id, node: tp }).catch(() => ({ links: [] }));
      const links = Array.isArray(res?.links) ? res.links : [];
      for (const l of links) {
        if (!l || l.is_stale || l.variant !== 'clean' || !l.is_current) continue;
        if (!['frame', 'clip'].includes(l.role)) continue;
        if (l.workspace_id && l.workspace_id === workspace_id) continue;
        reuse_candidates.push({
          pick_id: p.pick_id,
          time_point: tp,
          role: l.role,
          slot: l.slot || (l.role === 'frame' ? 'storyboard_frame' : 'clip'),
          media_id: l.media_id,
          source_workspace_id: l.workspace_id || null,
        });
      }
    }
  }
  return reuse_candidates;
}

async function computeTrailerArrangement(ctx, { project_id, workspace_id, target_seconds = 60, board_budget = null, include_narration = true, time_points = [], nodes = [], spoiler_line = null, allow_late_story = false }, runId) {
  const requestedBoards = Number(board_budget) > 0 ? Math.max(1, Math.min(16, Math.round(Number(board_budget)))) : Math.max(1, Math.min(8, Math.round(Number(target_seconds || 60) / 15)));
  const targetCount = Math.max(FALLBACK_BOARD_FRAMES, requestedBoards * FALLBACK_BOARD_FRAMES);
  let rawTps = Array.isArray(time_points) ? time_points : [];
  let rawNodes = Array.isArray(nodes) ? nodes : [];
  const callerPassedTps = rawTps.length > 0;
  let canonicalSpoilerLine = spoiler_line || null;

  if (ctx?.storyAtom?.storyMap) {
    const map = await ctx.storyAtom.storyMap(ctx.owner, project_id).catch(() => null);
    if (map) {
      canonicalSpoilerLine = canonicalSpoilerLine ?? map.spoiler_line?.before_time_point ?? null;
      if (!rawNodes.length) {
        const locNodes = (Array.isArray(map.location_roster) ? map.location_roster : []).map(l => ({ id: l.id, kind: 'locations', name: l.name }));
        const castNodes = (Array.isArray(map.cast_roster) ? map.cast_roster : []).map(c => ({ id: c.id, kind: 'characters', name: c.name }));
        rawNodes = [...locNodes, ...castNodes];
      }
      if (Array.isArray(map.time_points) && map.time_points.length) {
        if (!callerPassedTps) {
          rawTps = map.time_points.map(mt => hydrateTpFromMap(null, mt));
        } else {
          const mapById = new Map(map.time_points.map(mt => [mt.id, mt]));
          rawTps = rawTps.map(t => hydrateTpFromMap(t, mapById.get(typeof t === 'string' ? t : (t?.time_point ?? t?.id))));
        }
      }
    }
  }
  if (!rawTps.length && ctx?.storyAtom?.requiredMedia) {
    const req = await ctx.storyAtom.requiredMedia(ctx.owner, project_id, workspace_id).catch(() => []);
    const seen = new Set();
    const boardItems = req.filter(it => it?.kind === 'board' || it?.slot === 'storyboard' || it?.kind === 'clip');
    for (const item of (boardItems.length ? boardItems : req)) {
      for (const tp of item.time_points || (item.time_point ? [item.time_point] : [])) {
        if (tp && !seen.has(tp)) {
          seen.add(tp);
          rawTps.push({ time_point: tp });
        }
      }
    }
  }
  rawTps.sort((a, b) => (tpNum(a?.time_point ?? a?.id) - tpNum(b?.time_point ?? b?.id)) || String(a?.time_point ?? a?.id ?? '').localeCompare(String(b?.time_point ?? b?.id ?? '')));
  const tps = normTimePoints(rawTps, rawNodes);
  if (!tps.length) throw fail('trailer_time_points_required', 400);

  const rawCutoff = computeSpoilerCutoff(tps);
  const beforeTimePoint = canonicalSpoilerLine ?? rawCutoff.beforeTimePoint;
  const allowLate = Boolean(allow_late_story);
  const spoilerCut = beforeTimePoint && tpNum(beforeTimePoint) > 0
    ? tps.filter(t => tpNum(t.id) < tpNum(beforeTimePoint))
    : tps.slice(0, rawCutoff.cutoffIndex);
  const eligibleTps = allowLate ? tps : (spoilerCut.length ? spoilerCut : tps);

  const planner = ctx?.trailerPlanner || openaiTrailerPlanner(ctx?.env || ctx?.config?.env || process.env);
  let rawPlan = null, model = 'deterministic-arc-v1';
  if (planner) {
    let res;
    try {
      res = await planner({
        instructions: TRAILER_PLANNER_INSTRUCTIONS,
        payload: {
          target_seconds,
          target_time_points: targetCount,
          board_budget: requestedBoards,
          spoiler_line: beforeTimePoint,
          allow_late_story: allowLate,
          include_narration,
          time_points: eligibleTps,
        },
      });
    } catch (error) {
      if (error?.message === 'trailer_planner_failed') throw error;
      throw fail('trailer_planner_failed', 502, { reason: error?.message || 'planner_error' });
    }
    if (!res?.parsed || !Array.isArray(res.parsed.picks) || !res.parsed.picks.length) {
      throw fail('trailer_planner_failed', 502, { reason: 'empty_picks' });
    }
    rawPlan = res.parsed;
    model = res.model || TRAILER_MODEL;
  } else {
    rawPlan = deterministicTrailerPlan(eligibleTps, targetCount, include_narration, target_seconds, requestedBoards);
  }

  const { picks, narration_script } = finalizePicks(rawPlan.picks, eligibleTps.length ? eligibleTps : tps, targetCount, include_narration, rawPlan.narration_script, target_seconds);
  const actualPerPickSeconds = Math.max(4, Math.min(30, Math.round(Number(target_seconds || 60) / Math.max(1, picks.length))));
  for (const p of picks) {
    if (!rawPlan.picks?.some(rp => rp.pick_id === p.pick_id && Number(rp.duration_seconds) > 0)) {
      p.duration_seconds = actualPerPickSeconds;
    }
  }
  const orderedTimePoints = picks.flatMap(p => p.time_points);
  const main_cast = [...new Set(picks.flatMap(p => p.cast))];
  const locations = [...new Set(picks.map(p => p.location).filter(Boolean))];
  const brief = {
    logline: picks.map(p => p.beat).filter(Boolean).slice(0, 3).join(' -> '),
    main_cast,
    locations,
    spoiler_line: beforeTimePoint,
    target_seconds: Number(target_seconds || 60),
    board_budget: picks.length,
  };
  const approval_table = picks.map((p, idx) => ({
    board: idx + 1,
    pick_id: p.pick_id,
    role: p.role,
    time_points: p.time_points,
    frames: p.time_points.length,
    duration_seconds: p.duration_seconds,
    beat: p.beat,
    reason: p.reason,
    on_screen_dialogue: p.on_screen_dialogue.map(d => (d.speaker ? `${d.speaker}: "${d.line}"` : `"${d.line}"`)),
    narration: p.narration_span?.line ?? null,
  }));
  const arrangement = {
    target_seconds: Number(target_seconds || 60),
    spoiler_line: beforeTimePoint,
    picks,
    narration_script,
  };
  const reuse_candidates = await findReuseCandidates(ctx, project_id, workspace_id, picks);

  return {
    project_id,
    workspace_id,
    run: runId,
    run_id: runId,
    status: 'done',
    state: 'ready',
    done: true,
    model,
    target_seconds: arrangement.target_seconds,
    estimated_seconds: picks.reduce((sum, p) => sum + (Number(p.duration_seconds) > 0 ? Number(p.duration_seconds) : 0), 0) || Number(target_seconds || 60),
    brief,
    approval_table,
    time_points: orderedTimePoints,
    arrangement,
    picks,
    narration_script,
    reuse_candidates,
    next_action: {
      kind: 'save_arrangement',
      tool: 'story_atom_workspace',
      arguments: {
        project_id,
        workspace_id,
        action: 'arrangement',
        arrangement,
      },
    },
  };
}

export async function pickTrailerArrangement(ctx, p) {
  const runs = runsFor(ctx);
  let entry = null;

  if (p.run) {
    entry = runs.get(p.run);
    if (!entry || entry.owner !== ctx?.owner || entry.project_id !== p.project_id || entry.workspace_id !== p.workspace_id) {
      throw fail('trailer_run_not_found', 404);
    }
  } else {
    const reqHash = createHash('sha256').update(JSON.stringify({
      owner: ctx?.owner || '',
      project_id: p.project_id,
      workspace_id: p.workspace_id,
      target_seconds: p.target_seconds ?? 60,
      board_budget: p.board_budget ?? null,
      include_narration: p.include_narration ?? true,
      allow_late_story: Boolean(p.allow_late_story),
      spoiler_line: p.spoiler_line ?? null,
      time_points: p.time_points ?? [],
      nodes: p.nodes ?? [],
    })).digest('hex').slice(0, 16);
    const runId = 'trailer_run_' + reqHash;
    const existing = runs.get(runId);
    if (existing && (existing.status === 'running' || existing.status === 'done')) {
      entry = existing;
    } else {
      if (runs.size >= 256) runs.delete(runs.keys().next().value);
      entry = {
        run: runId,
        owner: ctx?.owner,
        project_id: p.project_id,
        workspace_id: p.workspace_id,
        status: 'running',
        result: null,
        error: null,
      };
      entry.promise = computeTrailerArrangement(ctx, p, runId).then(
        res => { entry.status = 'done'; entry.result = res; },
        err => { entry.status = 'failed'; entry.error = err; },
      );
      runs.set(runId, entry);
    }
  }

  const envWait = ctx?.env?.TRAILER_WAIT_MS ?? ctx?.config?.env?.TRAILER_WAIT_MS ?? process.env.TRAILER_WAIT_MS;
  const waitMs = p.wait_ms !== undefined ? Number(p.wait_ms) : (envWait !== undefined ? Number(envWait) : 2000);
  if (entry.status === 'running') {
    if (waitMs > 0) {
      let timer;
      await Promise.race([
        entry.promise,
        new Promise(resolve => { timer = setTimeout(resolve, waitMs); }),
      ]).finally(() => clearTimeout(timer));
    } else {
      await new Promise(resolve => setImmediate(resolve));
    }
  }

  if (entry.status === 'failed') {
    runs.delete(entry.run);
    throw entry.error;
  }
  if (entry.status === 'done') {
    return entry.result;
  }

  return {
    project_id: p.project_id,
    workspace_id: p.workspace_id,
    run: entry.run,
    run_id: entry.run,
    status: 'running',
    state: 'running',
    done: false,
    model: TRAILER_MODEL,
    target_seconds: Number(p.target_seconds || 60),
    estimated_seconds: Number(p.target_seconds || 60),
    picks: [],
    time_points: [],
    reuse_candidates: [],
    next_action: {
      kind: 'poll',
      tool: 'plan_trailer',
      arguments: {
        project_id: p.project_id,
        workspace_id: p.workspace_id,
        run: entry.run,
      },
      after_ms: 2000,
    },
  };
}

export async function importWorkspaceMedia(ctx, { project_id, workspace_id, source_workspace_id, media_id, node, role, slot = null, time_point = null, idempotency_key }) {
  if (workspace_id === source_workspace_id) throw fail('same_workspace_import_invalid', 400);
  const media = await ctx.repo.media(ctx.owner, 'media_capability', { project_id, media_id });
  if (media.status !== 'ready' || media.variant !== 'clean') throw fail('media_not_ready', 409);
  const resolvedSlot = slot || (role === 'frame' ? 'storyboard_frame' : role === 'clip' ? 'clip' : undefined);
  const targetTp = time_point ?? (String(node).startsWith('time_point_') ? node : undefined);
  const linked = await linkMedia(ctx, project_id, {
    node,
    media_id,
    role,
    ...(resolvedSlot ? { slot: resolvedSlot } : {}),
    workspace_id,
    ...(targetTp ? { time_point: targetTp } : {}),
    rebase: false,
    association_meta: {
      imported_from_workspace: source_workspace_id,
      independent_copy: true,
    },
  }, { idempotency_key });

  return {
    project_id,
    workspace_id,
    source_workspace_id,
    node,
    media_id,
    role,
    slot: resolvedSlot || null,
    time_point: targetTp || null,
    links: linked.links,
    held: linked.held,
  };
}
