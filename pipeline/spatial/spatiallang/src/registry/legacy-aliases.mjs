/**
 * v3.8 pre-freeze mnemonic migration.
 *
 * The old spellings remain accepted forever, but parsing canonicalizes them to
 * target-tokenizer-verified codes so prompts and serialized memory do not keep
 * paying for fragmented tokens.
 */
export const LEGACY_OBJECT_CODE_ALIASES = Object.freeze({
  shk: 'cab',
  flr: 'pad',
  clg: 'cov',
  ctw: 'cat',
  btl: 'jug',
  phn: 'tel',
  brl: 'vat',
  wpn: 'gun',
  swk: 'sid',
  cwk: 'zeb',
  pkl: 'lot',
  bsp: 'hub',
  flw: 'fbd',
});

export const LEGACY_RELATION_CODE_ALIASES = Object.freeze({
  knl: 'kne',
  grb: 'gra',
});

export const LEGACY_POSE_CODE_ALIASES = Object.freeze({
  cbt: 'war',
});

export const LEGACY_RULE_CODE_ALIASES = Object.freeze({
  bld: 'hs',
  bds: 'bed',
});

export function canonicalObjectCode(code) {
  return LEGACY_OBJECT_CODE_ALIASES[code] ?? code;
}

export function canonicalRelationCode(code) {
  return LEGACY_RELATION_CODE_ALIASES[code] ?? code;
}

export function canonicalPoseCode(code) {
  return LEGACY_POSE_CODE_ALIASES[code] ?? code;
}

export function canonicalRuleCode(code) {
  return LEGACY_RULE_CODE_ALIASES[code] ?? code;
}

