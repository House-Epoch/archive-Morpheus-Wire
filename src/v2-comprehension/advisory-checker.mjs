/**
 * Nonblocking Advisory Checker (`blocking: false`) for Story Atom v2 (PLAN-022 Goal 9).
 *
 * - Keeps `origin: "checker"` strictly distinct from `origin: "model"`.
 * - Validates anchors, Dual Link Index (`ent_<ulid>` vs `@card`), positive durations,
 *   continuity boundaries, and quoted dialogue recall.
 * - Emits actionable `story.advisory_notice/1` payloads with `whereToFix`, `howToFix`,
 *   and `suggestedPatches` without triggering automatic paid retries.
 */
import {
  validateContract,
  validateDualLinkIndex,
} from './contracts.mjs';

const VALID_BOUNDARIES = new Set(['starts', 'continues', 'ends', 'complete', 'unknown']);

function extractWords(text) {
  return (String(text || '').toLowerCase().match(/[a-z0-9']+/g) || []);
}

function makeNotice({
  noticeId,
  projectId,
  code,
  message,
  tpIds,
  whereToFix,
  howToFix,
  suggestedPatches,
}) {
  const notice = {
    contract: 'story.advisory_notice/1',
    noticeId,
    projectId,
    origin: 'checker',
    blocking: false,
    code,
    message,
    tpIds,
    whereToFix,
    howToFix,
    suggestedPatches,
  };
  const check = validateContract('story.advisory_notice/1', notice);
  if (!check.valid) {
    throw new Error(`Invalid checker story.advisory_notice/1: ${check.errors.map((e) => `${e.jsonPath} ${e.message}`).join('; ')}`);
  }
  return notice;
}

/**
 * Runs deterministic nonblocking advisory checks across TimePoints and returns
 * separated `notices` (`origin: "checker"`) and `modelNotices` (`origin: "model"`).
 */
export function runAdvisoryChecks({
  projectId,
  frozenBundle,
  timePoints,
  modelNotices = [],
  cardsIndex = new Set(),
  cardReferences = [],
  sliceLookup = null,
  expectedTpIds = null,
  timeAnchorMode = null,
}) {
  const entitiesById = new Map((frozenBundle?.lexicon?.entities || []).map(e => [e.entityId, e]));
  const classLexiconIds = new Set(
    (frozenBundle?.lexicon?.entities || []).map((e) => e.entityId),
  );
  const cardsSet = cardsIndex instanceof Set
    ? cardsIndex
    : new Set(cardsIndex instanceof Map ? cardsIndex.keys() : Array.isArray(cardsIndex) ? cardsIndex : []);

  const notices = [];
  let seq = 0;
  const nextId = (prefix) => {
    seq += 1;
    return `chk_${prefix}_${String(seq).padStart(4, '0')}`;
  };

  const seenCounts = new Map();

  for (const tp of timePoints || []) {
    const tpId = tp.tp_id;
    seenCounts.set(tpId, (seenCounts.get(tpId) || 0) + 1);

    // 1. Positive duration check
    if (typeof tp.duration_seconds !== 'number' || !Number.isFinite(tp.duration_seconds) || tp.duration_seconds <= 0) {
      notices.push(makeNotice({
        noticeId: nextId('dur'),
        projectId,
        code: 'invalid_duration_seconds',
        message: `TimePoint "${tpId}" has non-positive or non-finite duration_seconds (${tp.duration_seconds}).`,
        tpIds: [tpId],
        whereToFix: {
          primaryCardId: tpId,
          primaryCardType: 'time_point',
          primaryFacet: 'duration_seconds',
        },
        howToFix: `Set duration_seconds on "${tpId}" to a positive float matching its spoken/action beat.`,
        suggestedPatches: [
          { operation: 'replace', cardId: tpId, facet: 'duration_seconds', suggestedValueHint: 3.5 },
        ],
      }));
    }

    // 2. Time anchor consistency check
    const activeMode = timeAnchorMode ?? tp.timeAnchorMode;
    if ((activeMode === 'supplied_audio' || activeMode === 'audio_first_tts') && !tp.audio_anchor_asset_id) {
      notices.push(makeNotice({
        noticeId: nextId('anchor'),
        projectId,
        code: 'missing_audio_anchor_asset',
        message: `TimePoint "${tpId}" uses "${activeMode}" timeAnchorMode without a linked audio_anchor_asset_id.`,
        tpIds: [tpId],
        whereToFix: {
          primaryCardId: tpId,
          primaryCardType: 'time_point',
          primaryFacet: 'audio_anchor_asset_id',
        },
        howToFix: `Attach the measured audio asset ID for "${tpId}" (via supplied_audio or text2speech_v2 TTS) before visual generation.`,
        suggestedPatches: [
          { operation: 'replace', cardId: tpId, facet: 'audio_anchor_asset_id', suggestedValueHint: `asset_audio_${tpId}` },
        ],
      }));
    }

    // 3. Dual Link Index check for entity references on this TP
    const entityRefs = [];
    if (tp.location_entity_id !== null && tp.location_entity_id !== undefined) {
      entityRefs.push({ kind: 'entity', ref: tp.location_entity_id, facet: 'location_entity_id' });
    }
    for (const eid of tp.present_entity_ids || []) {
      entityRefs.push({ kind: 'entity', ref: eid, facet: 'present_entity_ids' });
    }
    for (const eid of tp.mentioned_entity_ids || []) {
      entityRefs.push({ kind: 'entity', ref: eid, facet: 'mentioned_entity_ids' });
    }
    for (const dlg of tp.dialogue || []) {
      const speaker = entitiesById.get(dlg.speaker_entity_id);
      if (speaker?.entityClass && !['character', 'creature', 'faction_cohort'].includes(speaker.entityClass)) {
        notices.push(makeNotice({
          noticeId: nextId('speaker_class'), projectId, code: 'non_character_speaker_review',
          message: `Dialogue on "${tpId}" names the ${speaker.entityClass} "${speaker.displayLabel ?? speaker.canonicalName}" as speaker; source attribution needs review.`,
          tpIds: [tpId],
          whereToFix: { primaryCardId: tpId, primaryCardType: 'time_point', primaryFacet: 'dialogue.speaker_entity_id' },
          howToFix: 'Check whether the source explicitly makes this entity speak. Keep supported personification; otherwise correct the speaker, or move unvoiced description to action_summary and remove that dialogue proposal.',
          suggestedPatches: [{ operation: 'patch', cardId: tpId, facet: 'dialogue', suggestedValueHint: { reviewSpeakerAndVoiceAttribution: true } }],
        }));
      }
      if (dlg.speaker_entity_id !== null && dlg.speaker_entity_id !== undefined) {
        entityRefs.push({ kind: 'entity', ref: dlg.speaker_entity_id, facet: 'dialogue.speaker_entity_id' });
      }
      if (!VALID_BOUNDARIES.has(dlg.utterance_boundary) || !VALID_BOUNDARIES.has(dlg.speaker_turn_boundary)) {
        notices.push(makeNotice({
          noticeId: nextId('dlg_boundary'),
          projectId,
          code: 'invalid_dialogue_boundary',
          message: `Dialogue entry on "${tpId}" uses invalid continuity boundary (${dlg.utterance_boundary}/${dlg.speaker_turn_boundary}).`,
          tpIds: [tpId],
          whereToFix: {
            primaryCardId: tpId,
            primaryCardType: 'time_point',
            primaryFacet: 'dialogue',
          },
          howToFix: 'Use starts | continues | ends | complete | unknown for utterance_boundary and speaker_turn_boundary.',
          suggestedPatches: [
            { operation: 'patch', cardId: tpId, facet: 'dialogue', suggestedValueHint: { utterance_boundary: 'complete' } },
          ],
        }));
      }
    }

    if (entityRefs.length > 0) {
      const dualRes = validateDualLinkIndex(
        entityRefs.map((r) => ({ kind: r.kind, ref: r.ref })),
        { classLexicon: classLexiconIds, cards: cardsSet },
      );
      if (!dualRes.valid) {
        for (const err of dualRes.errors) {
          const matched = entityRefs.find((r) => r.ref === err.ref);
          notices.push(makeNotice({
            noticeId: nextId('dual_link'),
            projectId,
            code: err.code,
            message: `TimePoint "${tpId}": ${err.detail}`,
            tpIds: [tpId],
            whereToFix: {
              primaryCardId: tpId,
              primaryCardType: 'time_point',
              primaryFacet: matched?.facet ?? 'present_entity_ids',
            },
            howToFix: 'Resolve entity link against frozen Class Lexicon ent_<ulid> or set nullable speaker/location field to null.',
            suggestedPatches: [
              { operation: 'replace', cardId: tpId, facet: matched?.facet ?? 'present_entity_ids', suggestedValueHint: null },
            ],
          }));
        }
      }
    }
  }

  // 4. Explicit card dual-link verification (e.g. @wardrobe, @state, @event)
  if (Array.isArray(cardReferences) && cardReferences.length > 0) {
    const cardRes = validateDualLinkIndex(cardReferences, { classLexicon: classLexiconIds, cards: cardsSet });
    if (!cardRes.valid) {
      for (const err of cardRes.errors) {
        notices.push(makeNotice({
          noticeId: nextId('card_link'),
          projectId,
          code: err.code,
          message: err.detail,
          tpIds: [],
          whereToFix: {
            primaryCardId: err.ref,
            primaryCardType: 'card',
            primaryFacet: 'links',
          },
          howToFix: 'Route @entity links to Class Lexicon (ent_<ulid>) and @card links to story_private.cards.',
          suggestedPatches: [
            { operation: 'replace', cardId: err.ref, facet: 'links', suggestedValueHint: null },
          ],
        }));
      }
    }
  }

  // 5. Coverage & duplicate TP check
  if (Array.isArray(expectedTpIds)) {
    for (const expectedId of expectedTpIds) {
      const count = seenCounts.get(expectedId) || 0;
      if (count === 0) {
        notices.push(makeNotice({
          noticeId: nextId('missing_tp'),
          projectId,
          code: 'missing_time_point',
          message: `Expected TimePoint "${expectedId}" was omitted from Step 2 batch output.`,
          tpIds: [expectedId],
          whereToFix: {
            primaryCardId: expectedId,
            primaryCardType: 'time_point',
            primaryFacet: 'tp_id',
          },
          howToFix: `Author or rerun Step 2 on single window ["${expectedId}"] manually.`,
          suggestedPatches: [
            { operation: 'add', cardId: expectedId, facet: 'time_point', suggestedValueHint: { tp_id: expectedId } },
          ],
        }));
      } else if (count > 1) {
        notices.push(makeNotice({
          noticeId: nextId('dup_tp'),
          projectId,
          code: 'duplicate_time_point',
          message: `TimePoint "${expectedId}" appeared ${count} times across batches.`,
          tpIds: [expectedId],
          whereToFix: {
            primaryCardId: expectedId,
            primaryCardType: 'time_point',
            primaryFacet: 'tp_id',
          },
          howToFix: `Deduplicate "${expectedId}" keeping only the owning core pool record (never margin copies).`,
          suggestedPatches: [
            { operation: 'remove', cardId: expectedId, facet: 'duplicate_entry' },
          ],
        }));
      }
    }
  }

  // 6. Quoted dialogue recall audit when sliceLookup is supplied (joining window text so cross-TP quotes match)
  let quotedDialogueRecall = null;
  if (sliceLookup && typeof sliceLookup === 'object') {
    const joinedSource = (timePoints || [])
      .map((tp) => sliceLookup[tp.tp_id]?.text)
      .filter((t) => typeof t === 'string' && t.length > 0)
      .join(' ');
    const srcQuoteWords = [];
    for (const m of joinedSource.matchAll(/"([^"]+)"/g)) {
      srcQuoteWords.push(...extractWords(m[1]));
    }
    const extQuoteWords = [];
    for (const tp of timePoints || []) {
      for (const dlg of tp.dialogue || []) {
        if (dlg.delivery_mode !== 'narration') {
          extQuoteWords.push(...extractWords(dlg.text));
        }
      }
    }
    if (srcQuoteWords.length > 0) {
      const sc = new Map();
      const ec = new Map();
      for (const w of srcQuoteWords) sc.set(w, (sc.get(w) || 0) + 1);
      for (const w of extQuoteWords) ec.set(w, (ec.get(w) || 0) + 1);
      let matched = 0;
      for (const [w, count] of sc.entries()) {
        matched += Math.min(count, ec.get(w) || 0);
      }
      quotedDialogueRecall = Number((matched / srcQuoteWords.length).toFixed(4));
      if (quotedDialogueRecall < 0.9) {
        notices.push(makeNotice({
          noticeId: nextId('quote_recall'),
          projectId,
          code: 'low_quoted_dialogue_recall',
          message: `Quoted dialogue recall (${(quotedDialogueRecall * 100).toFixed(1)}%) fell below 90% threshold.`,
          tpIds: (timePoints || []).slice(0, 3).map((t) => t.tp_id),
          whereToFix: {
            primaryCardId: timePoints?.[0]?.tp_id ?? 'tp_0001',
            primaryCardType: 'time_point',
            primaryFacet: 'dialogue',
          },
          howToFix: 'Inspect TimePoints containing double-quoted lines and restore missing verbatim dialogue fragments.',
          suggestedPatches: [
            { operation: 'patch', cardId: timePoints?.[0]?.tp_id ?? 'tp_0001', facet: 'dialogue', suggestedValueHint: { recall: quotedDialogueRecall } },
          ],
        }));
      }
    }
  }

  // A syntactic signal for review, not a claim that conversational semantics are proven.
  let previousSpoken = null;
  for (const tp of timePoints || []) {
    for (const dlg of tp.dialogue || []) {
      if (!['physically_spoken', 'quoted_speech'].includes(dlg.delivery_mode) || !dlg.speaker_entity_id) continue;
      if (previousSpoken && tp.sequence_ref && tp.sequence_ref === previousSpoken.tp.sequence_ref
        && dlg.speaker_entity_id === previousSpoken.dlg.speaker_entity_id
        && dlg.utterance_ref !== previousSpoken.dlg.utterance_ref
        && dlg.speaker_turn_ref && previousSpoken.dlg.speaker_turn_ref
        && dlg.speaker_turn_ref !== previousSpoken.dlg.speaker_turn_ref) {
        const tpIds = [...new Set([previousSpoken.tp.tp_id, tp.tp_id])];
        notices.push(makeNotice({
          noticeId: nextId('turn_split'), projectId, code: 'possible_fragmented_speaker_turn',
          message: `Consecutive utterances by the same speaker have different speaker-turn references near "${tp.tp_id}".`,
          tpIds,
          whereToFix: { primaryCardId: tp.tp_id, primaryCardType: 'time_point', primaryFacet: 'dialogue.speaker_turn_ref' },
          howToFix: 'Review the source conversational beat. If another speaker or a new conversation did not intervene, retain separate utterance references and use one source-start speaker-turn reference with coherent boundaries. Keep separate turns when the source supports them.',
          suggestedPatches: [{ operation: 'patch', cardId: tp.tp_id, facet: 'dialogue', suggestedValueHint: { candidateSpeakerTurnRef: previousSpoken.dlg.speaker_turn_ref } }],
        }));
      }
      previousSpoken = { tp, dlg };
    }
  }

  // Strictly enforce separation: checker never absorbs or overwrites origin:"model" notices
  const separatedModelNotices = (modelNotices || []).filter((n) => n?.origin === 'model');

  return {
    blocking: false,
    autoRetryTriggered: false,
    passedAllChecks: notices.length === 0,
    quotedDialogueRecall,
    notices,
    modelNotices: separatedModelNotices,
  };
}
