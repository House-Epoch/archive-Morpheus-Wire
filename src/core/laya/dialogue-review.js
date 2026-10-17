import { createHash } from 'node:crypto';
import { tokenizeSource } from './clock.js';
import { proposeDialogueContinuations } from './dialogue.js';

// Source-exposure offsets use exactly the same whitespace-v1 tokenizer as
// clock.js. Windows provide CONTEXT; they never replace evidence coordinates.
function sourceTokens(source) {
  if (!source || typeof source.sourceId !== 'string' || !source.sourceId ||
      typeof source.revision !== 'string' || !source.revision ||
      typeof source.text !== 'string') throw Error('dialogue_source_invalid');
  return tokenizeSource(source.text);
}

function checkedRange(start, end, total) {
  return Number.isSafeInteger(start) && Number.isSafeInteger(end) &&
    start >= 0 && start < end && end <= total;
}

function sliceRange(source, tokens, start, end) {
  if (!checkedRange(start, end, tokens.length)) throw Error('dialogue_range_invalid');
  const char_start = tokens[start].start, char_end = tokens[end - 1].end;
  return { token_start: start, token_end: end, char_start, char_end,
    text: source.text.slice(char_start, char_end) };
}

// Default to 250 source tokens, preserving room in Laya's 512-token budget\n// for questions and other context. Larger windows require explicit tuning.
// A long line cannot be squeezed into a shorter window without hiding evidence.
export function dialogueSourceWindow(source, tokenStart, tokenEnd,
    { windowTokens = 250 } = {}) {
  const tokens = sourceTokens(source);
  if (!checkedRange(tokenStart, tokenEnd, tokens.length) ||
      !Number.isSafeInteger(windowTokens) || windowTokens < 1 ||
      windowTokens > 1000 || tokenEnd - tokenStart > windowTokens) {
    throw Error('dialogue_window_invalid');
  }
  let start = Math.max(0, tokenStart - Math.floor((windowTokens - (tokenEnd - tokenStart)) / 2));
  let end = Math.min(tokens.length, start + windowTokens);
  start = Math.max(0, end - windowTokens);
  const slice = sliceRange(source, tokens, start, end);
  return Object.freeze({
    source_id: source.sourceId, source_revision: source.revision,
    ...slice, exact_evidence: sliceRange(source, tokens, tokenStart, tokenEnd),
  });
}

function fragmentId(f, index) {
  if (f.fragment_id) return f.fragment_id;
  return 'utterance_' + createHash('sha256')
    .update(JSON.stringify([f.source_id, f.source_revision, f.point_id,
      f.token_start, f.token_end, index])).digest('hex').slice(0, 18);
}

function prepareFragments(source, points, observations, tokens) {
  const pointMap = new Map(points.map(p => [p.id, p]));
  if (pointMap.size !== points.length) throw Error('dialogue_points_invalid');
  const ids = new Set();
  const fragments = observations.filter(o => o?.level === 6 && o?.kind === 'dialogue')
    .map((f, index) => {
      const point = pointMap.get(f.point_id);
      if (!point || point.source_id !== source.sourceId ||
          point.source_revision !== source.revision ||
          !checkedRange(f.token_start, f.token_end, tokens.length) ||
          f.token_start < point.token_start || f.token_end > point.token_end ||
          f.source_id !== source.sourceId || f.source_revision !== source.revision) {
        throw Error('dialogue_evidence_invalid');
      }
      const fragment_id = fragmentId(f, index);
      if (ids.has(fragment_id)) throw Error('dialogue_fragment_duplicate');
      ids.add(fragment_id);
      return Object.freeze({
        ...f, fragment_id,
        exact_source: sliceRange(source, tokens, f.token_start, f.token_end),
      });
    });
  return fragments.sort((a, b) => a.token_start - b.token_start ||
    a.token_end - b.token_end || a.fragment_id.localeCompare(b.fragment_id));
}

// Pass 1: an injected decision head inspects the *source* around each
// eligible adjacent pair. It is not permitted to rewrite source content.
// A positive answer yields a provisional Line, never a canonical Dialogue.
export async function reconstructDialogueLines({
  source, points, observations, judgeContinuity, windowTokens = 250, signal,
} = {}) {
  if (!Array.isArray(points) || !Array.isArray(observations) ||
      typeof judgeContinuity !== 'function') throw Error('dialogue_reconstruction_invalid');
  const tokens = sourceTokens(source);
  const fragments = prepareFragments(source, points, observations, tokens);
  const possible = proposeDialogueContinuations(fragments, points);
  const decisions = [];
  const joined = new Set();
  for (const pair of possible) {
    if (signal?.aborted) throw signal.reason || Error('aborted');
    const from = fragments.find(f => f.fragment_id === pair.from_fragment);
    const to = fragments.find(f => f.fragment_id === pair.to_fragment);
    if (!from || !to) throw Error('dialogue_pair_missing');
    const context = dialogueSourceWindow(source, from.token_start,
      to.token_end, { windowTokens });
    const decision = await judgeContinuity({
      from, to, context, proposal: pair, signal,
    });
    if (decision != null &&
        (typeof decision !== 'object' ||
          ![true, false, null].includes(decision.same_utterance) ||
          (decision.same_utterance === true &&
            (!Array.isArray(decision.evidence) || !decision.evidence.length ||
             decision.evidence.some(e => typeof e !== 'string' || !e))))) {
      throw Error('dialogue_join_decision_invalid');
    }
    const same = decision?.same_utterance === true;
    if (same) joined.add(from.fragment_id + '\u0000' + to.fragment_id);
    decisions.push(Object.freeze({
      ...pair, join_proposed: same, evidence: [...pair.evidence],
      explanation: decision?.evidence || [],
      review_status: same ? 'join_proposed' : 'separate_or_unresolved',
      decision_source: decision?.resolution_path || 'unspecified',
      window: { token_start: context.token_start,
        token_end: context.token_end },
    }));
  }

  const groups = [];
  let group = [];
  for (const f of fragments) {
    if (!group.length) { group = [f]; continue; }
    const prev = group.at(-1);
    if (joined.has(prev.fragment_id + '\u0000' + f.fragment_id)) group.push(f);
    else { groups.push(group); group = [f]; }
  }
  if (group.length) groups.push(group);

  const lines = groups.map(g => {
    const first = g[0], last = g.at(-1);
    const exact_source = sliceRange(source, tokens, first.token_start, last.token_end);
    const point_ids = [...new Set(g.map(x => x.point_id))];
    const line_id = 'line_' + createHash('sha256')
      .update(JSON.stringify([source.sourceId, source.revision,
        g.map(x => x.fragment_id)])).digest('hex').slice(0, 18);
    return Object.freeze({
      line_id, stage: 'line_proposal', source_id: source.sourceId,
      source_revision: source.revision,
      original_fragment_ids: g.map(x => x.fragment_id),
      point_ids, ...exact_source, // exact text, NOT paraphrased fragments
      delivery: g.every(x => x.delivery === first.delivery)
        ? (first.delivery || 'unknown') : 'unknown',
      speaker_id: null, needs_speaker: true,
      source_spans: g.map(x => [x.token_start, x.token_end]),
    });
  });
  return Object.freeze({
    status: 'proposals_only', lines, fragments, continuity_decisions: decisions,
    original_point_ids: points.map(p => p.id),
  });
}

// Pass 2: propose speaker attribution using the latest standing graph.
// The callback cannot mint a character: its ID must already exist in graph.
// No threshold is silently treated as calibrated confidence, and no writes.
export async function proposeDialogueSpeakers({
  source, lines, standingGraph, chooseSpeaker, windowTokens = 250, signal,
} = {}) {
  if (!Array.isArray(lines) || !standingGraph ||
      !Array.isArray(standingGraph.characters) ||
      typeof chooseSpeaker !== 'function') throw Error('dialogue_attribution_invalid');
  const known = new Map();
  for (const c of standingGraph.characters) {
    const id = c?.cid || c?.id;
    if (typeof id !== 'string' || !id ||
        typeof c.label !== 'string' || !c.label || known.has(id)) {
      throw Error('dialogue_character_invalid');
    }
    known.set(id, { id, label: c.label });
  }
  const result = [];
  for (const line of lines) {
    if (signal?.aborted) throw signal.reason || Error('aborted');
    if (line.stage !== 'line_proposal' ||
        line.source_id !== source.sourceId ||
        line.source_revision !== source.revision) throw Error('dialogue_line_invalid');
    const context = dialogueSourceWindow(source, line.token_start, line.token_end,
      { windowTokens });
    const decision = await chooseSpeaker({
      line, context, characters: [...known.values()], standingGraph, signal,
    });
    const id = decision?.speaker_id;
    const confidence = decision?.confidence;
    if (decision != null && (typeof decision !== 'object' ||
        (confidence !== undefined && (typeof confidence !== 'number' ||
        !Number.isFinite(confidence) || confidence < 0 || confidence > 1)))) {
      throw Error('dialogue_speaker_decision_invalid');
    }
    // If no such canonical character is in the graph, abstain.
    const resolved = typeof id === 'string' && known.has(id);
    result.push(Object.freeze({
      line_id: line.line_id, stage: 'dialogue_attribution_proposal',
      speaker_candidate_id: resolved ? id : null,
      status: resolved ? 'speaker_proposed' : 'speaker_unresolved',
      confidence: confidence ?? null,
      decision_source: decision?.resolution_path || 'unspecified',
      decision_evidence: Array.isArray(decision?.evidence) ? [...decision.evidence] : [],
      source_id: line.source_id, source_revision: line.source_revision,
      point_ids: [...line.point_ids],
      exact_source_text: line.text,
      source_spans: [...line.source_spans],
      context_window: { token_start: context.token_start,
        token_end: context.token_end },
      // A canonical story-Time anchor is a separate resolved contract.
      canonical_time_point_id: null,
      canonical_write_eligible: false,
    }));
  }
  return Object.freeze(result);
}
