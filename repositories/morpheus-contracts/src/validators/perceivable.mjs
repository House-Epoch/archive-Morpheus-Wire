/**
 * Tier 2 Perceivable Validation (`contract.validation.perceivable/1`).
 * Enforces explicit `evidenceScope` and separates `not_run` from `passed` (`F17` / `T46`).
 */

export const PERCEIVABLE_EVIDENCE_SCOPES = Object.freeze([
  'fixture',
  'local_render',
  'provider_sample',
  'human_review',
]);

export const PERCEIVABLE_DIMENSIONS = Object.freeze([
  'comprehension_speech_rate_plausibility',
  'spatial_static_geometry',
  'spatial_seek_invariance',
  'spatial_rendered_visibility_12fps_jump',
  'zero_dead_frames_motion',
  'stapled_label_scaled_legibility',
  'whisper_dialogue_alignment_s14',
  'muted_mv_master_sync',
  'svg_comic_lettering_fit',
  'comic_graphical_normalization_contrast',
  'nine_dim_media_review',
  'ui_rendered_zero_ghost_copy_a11y',
]);

/**
 * Evaluates a `contract.validation.perceivable/1` receipt, ensuring `not_run` dimensions
 * never roll up into a `"passed"` overall status.
 * @param {{
 *   validationId: string,
 *   evidenceScope: 'fixture' | 'local_render' | 'provider_sample' | 'human_review',
 *   inputFingerprintSha256: string,
 *   outputSha256: string | null,
 *   dimensions: Array<{ check: string, result: 'passed' | 'failed' | 'not_run' | 'unsupported' | 'inconclusive', measuredValue?: number | string, notes?: string }>
 * }} receipt
 */
export function buildPerceivableReceipt(receipt) {
  if (!PERCEIVABLE_EVIDENCE_SCOPES.includes(receipt.evidenceScope)) {
    throw new RangeError(`Invalid evidenceScope "${receipt.evidenceScope}"`);
  }
  const dims = receipt.dimensions || [];
  let status = 'passed';
  if (dims.some((d) => d.result === 'failed')) {
    status = 'flagged';
  } else if (dims.length === 0 || dims.some((d) => d.result === 'not_run')) {
    status = 'not_run';
  } else if (dims.some((d) => d.result === 'inconclusive' || d.result === 'unsupported')) {
    status = 'inconclusive';
  }

  return {
    contract: 'contract.validation.perceivable/1',
    validationId: receipt.validationId,
    evidenceScope: receipt.evidenceScope,
    inputFingerprintSha256: receipt.inputFingerprintSha256,
    outputSha256: receipt.outputSha256 ?? null,
    status,
    dimensions: dims,
  };
}
