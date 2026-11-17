/**
 * Single-source dual schema compiler (`worker_input` vs `stored`) and
 * single `dependencyTable` returning `pending` + ordered `prerequisite_notice`s.
 */

export const STRIPPED_WORKER_OPERATIONAL_FIELDS = Object.freeze([
  'receipt',
  'attemptCount',
  'leaseToken',
  'activeEpoch',
  'deliveryStatus',
  'inputs',
  'prompt',
  'tag',
]);

const STORED_ONLY_PROPERTIES = {
  input_fingerprint: { type: 'string', pattern: '^[a-f0-9]{64}$' },
  output_hash: { type: ['string', 'null'], pattern: '^[a-f0-9]{64}$' },
  out_of_date: { type: 'boolean' },
};

function clone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

/**
 * Generates paired `worker_input` and `stored` closed JSON Schema 2020-12 definitions
 * from one canonical schema source.
 * - `worker_input` strips operational & engine-owned fields
 *   (`receipt, attemptCount, leaseToken, activeEpoch, deliveryStatus, inputs, prompt, tag`)
 *   and enforces `additionalProperties: false`.
 * - `stored` adds `input_fingerprint`, `output_hash`, and computed `out_of_date`.
 * @param {Record<string, unknown>} baseSchema
 * @returns {{ worker_input: Record<string, unknown>, stored: Record<string, unknown> }}
 */
export function buildDualSchemas(baseSchema) {
  const workerInput = clone(baseSchema);
  workerInput.$id = `${baseSchema.$id}#worker_input`;
  workerInput.additionalProperties = false;
  if (workerInput.properties) {
    for (const field of STRIPPED_WORKER_OPERATIONAL_FIELDS) {
      delete workerInput.properties[field];
    }
  }
  if (Array.isArray(workerInput.required)) {
    workerInput.required = workerInput.required.filter(
      (field) => !STRIPPED_WORKER_OPERATIONAL_FIELDS.includes(field),
    );
  }

  const stored = clone(baseSchema);
  stored.$id = `${baseSchema.$id}#stored`;
  stored.additionalProperties = false;
  stored.properties = {
    ...(stored.properties || {}),
    ...clone(STORED_ONLY_PROPERTIES),
  };
  const storedRequired = new Set(Array.isArray(stored.required) ? stored.required : []);
  storedRequired.add('input_fingerprint');
  storedRequired.add('output_hash');
  storedRequired.add('out_of_date');
  stored.required = Array.from(storedRequired);

  return { worker_input: workerInput, stored };
}

/**
 * Computes `out_of_date` deterministically from stored `input_fingerprint` & `output_hash`
 * against the freshly computed `currentInputFingerprint`.
 * @param {{ input_fingerprint?: string | null, output_hash?: string | null }} storedRecord
 * @param {string} currentInputFingerprint
 * @returns {boolean}
 */
export function computeOutOfDate(storedRecord, currentInputFingerprint) {
  if (!storedRecord || !storedRecord.output_hash) return true;
  return storedRecord.input_fingerprint !== currentInputFingerprint;
}

/**
 * Single authoritative prerequisite dependency table across Morpheus Wire contracts.
 * Ordered so upstream dependencies surface before downstream ones.
 */
export const DEPENDENCY_TABLE = Object.freeze({
  'story.time_graph_batch/1': Object.freeze([
    { order: 1, dependencyType: 'story.class_lexicon/1', field: 'frozenLexiconRevision', code: 'missing_frozen_class_lexicon', message: 'Step 1 Class Lexicon must be frozen before Step 2 Time Graph batch evaluation' },
  ]),
  'story.time_point/1': Object.freeze([
    { order: 1, dependencyType: 'media.asset_receipt/1', field: 'audio_anchor_asset_id', when: (item) => item.timeAnchorMode === 'audio_first_tts' || item.timeAnchorMode === 'supplied_audio', code: 'missing_audio_anchor_asset', message: 'Audio-anchored TimePoint requires a linked audio_anchor_asset_id' },
  ]),
  'media.shot_packet/1': Object.freeze([
    { order: 1, dependencyType: 'story.presentation_plan/1', field: 'presentationPlanRevision', code: 'missing_presentation_plan', message: 'ShotPacket requires an authored presentation_plan revision' },
    { order: 2, dependencyType: 'media.reference_manifest/1', field: 'requiredReferenceAssetIds', code: 'missing_reference_asset', message: 'ShotPacket requires approved identity/state/style reference assets' },
    { order: 3, dependencyType: 'media.asset_receipt/1', field: 'audioAnchorAssetId', when: (item) => item.timeAnchorMode === 'audio_first_tts' || item.timeAnchorMode === 'supplied_audio', code: 'missing_audio_anchor_asset', message: 'Audio-anchored ShotPacket requires generated or supplied audio asset' },
  ]),
  'media.comic_balloon_patch/1': Object.freeze([
    { order: 1, dependencyType: 'media.asset_receipt/1', field: 'page_shot_id', code: 'missing_comic_page_asset', message: 'Comic balloon patch requires the underlying Nano Banana 2.1 comic page asset' },
  ]),
  'media.comic_flipbook/1': Object.freeze([
    { order: 1, dependencyType: 'story.presentation_plan/1', field: 'presentation_plan_revision', code: 'missing_presentation_plan', message: 'Comic flipbook requires an authored presentation plan revision' },
    { order: 2, dependencyType: 'media.asset_receipt/1', field: 'requiredPageAssetIds', code: 'missing_comic_page_asset', message: 'Comic flipbook requires generated comic page assets' },
    { order: 3, dependencyType: 'media.asset_receipt/1', field: 'requiredAudioAssetIds', when: (item) => item.timeAnchorMode === 'audio_first_tts' || item.timeAnchorMode === 'supplied_audio', code: 'missing_audio_anchor_asset', message: 'Voiced comic flipbook requires linked page/dialogue audio assets' },
  ]),
  'media.assembly_recipe/1': Object.freeze([
    { order: 1, dependencyType: 'story.presentation_plan/1', field: 'presentationPlanRevision', code: 'missing_presentation_plan', message: 'Assembly recipe requires an authored presentation plan' },
    { order: 2, dependencyType: 'media.asset_receipt/1', field: 'requiredClipAssetIds', code: 'missing_clip_or_page_asset', message: 'Assembly recipe requires verified media clip or page assets' },
  ]),
});

/**
 * Evaluates dependencies for an out-of-order valid submission using the single `DEPENDENCY_TABLE`.
 * Never discards valid submissions; returns `pending` with ordered `prerequisite_notice`s when unmet.
 * @param {string} contractId
 * @param {Record<string, unknown>} item
 * @param {{ availableIds?: Set<string>, availableRevisions?: Record<string, number> }} context
 * @returns {{ status: 'ready' | 'pending', missingDependencies: string[], prerequisite_notice: Array<{ order: number, code: string, dependencyType: string, dependencyRef: string, blocking: boolean, message: string }> }}
 */
export function evaluateDependencies(contractId, item, context = {}) {
  const rules = DEPENDENCY_TABLE[contractId] || [];
  const availableIds = context.availableIds instanceof Set ? context.availableIds : new Set();
  const availableRevisions = context.availableRevisions || {};
  const notices = [];
  const missing = [];

  for (const rule of rules) {
    if (typeof rule.when === 'function' && !rule.when(item)) continue;
    const rawVal = item[rule.field];
    const refs = Array.isArray(rawVal) ? rawVal : rawVal !== undefined && rawVal !== null ? [rawVal] : [];

    if (refs.length === 0) {
      missing.push(rule.field);
      notices.push({
        order: rule.order,
        code: rule.code,
        dependencyType: rule.dependencyType,
        dependencyRef: rule.field,
        blocking: false,
        message: rule.message,
      });
      continue;
    }

    for (const ref of refs) {
      const isRevision = typeof ref === 'number';
      const satisfied = isRevision
        ? typeof availableRevisions[rule.dependencyType] === 'number' && availableRevisions[rule.dependencyType] >= ref
        : availableIds.has(String(ref));
      if (!satisfied) {
        missing.push(String(ref));
        notices.push({
          order: rule.order,
          code: rule.code,
          dependencyType: rule.dependencyType,
          dependencyRef: String(ref),
          blocking: false,
          message: `${rule.message} (missing: ${ref})`,
        });
      }
    }
  }

  notices.sort((a, b) => a.order - b.order);
  return {
    status: notices.length === 0 ? 'ready' : 'pending',
    missingDependencies: missing,
    prerequisite_notice: notices,
  };
}
