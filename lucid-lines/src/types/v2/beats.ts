/**
 * BEAT TYPES & OPERATORS — Zone A Symbolic Language
 *
 * 5 operators, 56 controlled verbs. All ship day one.
 * The user never sees any of this — backend system format only.
 */

// ============================================================
// OPERATORS
// ============================================================

/**
 * The 5 beat types / operators from Zone A.
 * Maps to: → ACTION, ◈ DIALOGUE, ◆ SETTING, ⊕ RELATION, ∅ STATE
 */
export type BeatType = 'action' | 'dialogue' | 'setting' | 'relation' | 'state';

/** Unicode operator symbols for shorthand beat lines (backend only) */
export const BEAT_OPERATORS: Record<BeatType, string> = {
  action: '→',
  dialogue: '◈',
  setting: '◆',
  relation: '⊕',
  state: '∅',
};

/** Map operator symbol back to beat type */
export const OPERATOR_TO_TYPE: Record<string, BeatType> = {
  '→': 'action',
  '◈': 'dialogue',
  '◆': 'setting',
  '⊕': 'relation',
  '∅': 'state',
};

// ============================================================
// CONTROLLED VERB VOCABULARY
// ============================================================

/** ACTION verbs (22) — entity does something */
export const ACTION_VERBS = [
  'MOVE', 'TAKE', 'GIVE', 'USE', 'ATTACK', 'DEFEND', 'CREATE', 'DESTROY',
  'OBSERVE', 'ENTER', 'EXIT', 'REVEAL', 'CONCEAL', 'PURSUE', 'FLEE',
  'TOUCH', 'BREAK', 'BUILD', 'SEARCH', 'WAIT', 'EXPRESS', 'LOSE',
] as const;

/** DIALOGUE verbs (10) — entity speaks */
export const DIALOGUE_VERBS = [
  'SAY', 'ASK', 'COMMAND', 'WHISPER', 'SHOUT', 'PLEAD',
  'THREATEN', 'CONFESS', 'LIE', 'NARRATE',
] as const;

/** SETTING verbs (5) — location described */
export const SETTING_VERBS = [
  'DESCRIBE', 'SHIFT', 'REVEAL', 'WEATHER', 'TIME',
] as const;

/** RELATION verbs (10) — relationship shifts */
export const RELATION_VERBS = [
  'ALLY', 'BETRAY', 'LOVE', 'FEAR', 'TRUST', 'DISTRUST',
  'SUBMIT', 'DOMINATE', 'FORGIVE', 'ABANDON',
] as const;

/** STATE verbs (9) — internal state changes */
export const STATE_VERBS = [
  'FEEL', 'REALIZE', 'DECIDE', 'REMEMBER', 'FORGET',
  'TRANSFORM', 'DOUBT', 'RESOLVE', 'ENDURE',
] as const;

/** All 56 canonical verbs */
export const ALL_VERBS = [
  ...ACTION_VERBS,
  ...DIALOGUE_VERBS,
  ...SETTING_VERBS,
  ...RELATION_VERBS,
  ...STATE_VERBS,
] as const;

export type ActionVerb = typeof ACTION_VERBS[number];
export type DialogueVerb = typeof DIALOGUE_VERBS[number];
export type SettingVerb = typeof SETTING_VERBS[number];
export type RelationVerb = typeof RELATION_VERBS[number];
export type StateVerb = typeof STATE_VERBS[number];
export type ControlledVerb = typeof ALL_VERBS[number];

/** Map verb to its operator/beat type */
export const VERB_TO_TYPE: Record<ControlledVerb, BeatType> = {
  // ACTION
  MOVE: 'action', TAKE: 'action', GIVE: 'action', USE: 'action',
  ATTACK: 'action', DEFEND: 'action', CREATE: 'action', DESTROY: 'action',
  OBSERVE: 'action', ENTER: 'action', EXIT: 'action',
  CONCEAL: 'action', PURSUE: 'action', FLEE: 'action',
  TOUCH: 'action', BREAK: 'action', BUILD: 'action', SEARCH: 'action',
  WAIT: 'action', EXPRESS: 'action', LOSE: 'action',
  // DIALOGUE
  SAY: 'dialogue', ASK: 'dialogue', COMMAND: 'dialogue', WHISPER: 'dialogue',
  SHOUT: 'dialogue', PLEAD: 'dialogue', THREATEN: 'dialogue',
  CONFESS: 'dialogue', LIE: 'dialogue', NARRATE: 'dialogue',
  // SETTING
  DESCRIBE: 'setting', SHIFT: 'setting', WEATHER: 'setting', TIME: 'setting',
  // RELATION
  ALLY: 'relation', BETRAY: 'relation', LOVE: 'relation', FEAR: 'relation',
  TRUST: 'relation', DISTRUST: 'relation', SUBMIT: 'relation',
  DOMINATE: 'relation', FORGIVE: 'relation', ABANDON: 'relation',
  // STATE
  FEEL: 'state', REALIZE: 'state', DECIDE: 'state', REMEMBER: 'state',
  FORGET: 'state', TRANSFORM: 'state', DOUBT: 'state', RESOLVE: 'state',
  ENDURE: 'state',
  // SHARED (REVEAL appears in both ACTION and SETTING — default to action,
  // tagger uses context to override to setting when subject is a location)
  REVEAL: 'action',
};

// ============================================================
// SCENE BOUNDARY
// ============================================================

export type SceneBoundaryReason =
  | 'LOCATION_CHANGE'
  | 'TIME_JUMP'
  | 'CHARACTER_FOCUS'
  | 'PARAGRAPH_COMPLETION';

// ============================================================
// ENTITY REFERENCE FORMAT
// ============================================================

/** Entity type prefixes used in shorthand beat lines */
export const ENTITY_TYPE_PREFIXES: Record<string, string> = {
  character: 'chr',
  location: 'loc',
  prop: 'prp',
  world: 'wld',
  world_detail: 'det',
};

/**
 * Format entity reference for shorthand: [chr:42]Marcus
 */
export function formatEntityRef(type: string, id: string, name: string): string {
  const prefix = ENTITY_TYPE_PREFIXES[type] || type.slice(0, 3);
  return `[${prefix}:${id}]${name}`;
}

/**
 * Format a complete beat line.
 * e.g., "→ [chr:42]Marcus USE [prp:15]sword"
 */
export function formatBeatLine(
  beatType: BeatType,
  itemRef: string,
  verb: string,
  objectRef?: string,
  attempted?: boolean,
): string {
  const op = BEAT_OPERATORS[beatType];
  let line = `${op} ${itemRef} ${verb}`;
  if (objectRef) line += ` ${objectRef}`;
  if (attempted) line += ' [attempted]';
  return line;
}

/**
 * Beat ID format: b_{scene_id}_{sequence_number}
 */
export function makeBeatId(sceneId: string, sequence: number): string {
  return `b_${sceneId}_${String(sequence).padStart(3, '0')}`;
}
