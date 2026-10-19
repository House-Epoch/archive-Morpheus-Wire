/**
 * Glyph Auto Prompter — Script text -> symbolic glyph prompts
 *
 * The KEY module: maps extracted fields to actual glyph IDs from the
 * LIBRARY dict in glyph-library.ts.
 *
 * Each frame prompt is ready to send with the legend PNG.
 *
 * Port of glyph_auto_prompter.py — all keyword-to-glyph mapping tables
 * and the prompt assembly logic.
 */

import { eq, inArray } from 'drizzle-orm';
import { PROMPT_SUFFIX } from './library.js';
import { CompositionEngine } from '../structure/composition-engine.js';
import type { SceneFrame as CanonicalSceneFrame } from '../types.js';
import {
  pointGlyphs as pointGlyphsSchema,
  entityGlyphs as entityGlyphsSchema,
  points as pointsSchema,
} from '../../db/schema.js';
import type { db as _dbRef } from '../../db/index.js';

type Db = typeof _dbRef;

// ═══════════════════════════════════════════════════════════════════════
// MEDIA STYLE PRESETS — map media_style value to prompt prefix
// Replaces the single MEDIA_PRESET constant when project has a style set
// ═══════════════════════════════════════════════════════════════════════

export const MEDIA_STYLE_PRESETS: Record<string, string> = {
  live_action: 'live action, cinematic compositional blocking for feature film television direction, large format film quality and grain',
  anime_hand_drawn: 'anime, classic hand drawn style',
  anime_modern: 'anime, modern cel shading, computer animated studio production',
  anime_stylized: 'Japanese animation style, expressive, anime, exaggerated line work, and visuals',
  '2d_animation': 'Traditional hand-drawn animation aesthetic, clean line art, fluid motion implied, painterly backgrounds, character design with appealing shapes, warm color palette, storybook quality',
  '3d_animation': 'Modern 3D CGI rendering, smooth subsurface scattering on skin, stylized but grounded character design, ambient occlusion, global illumination, cinematic camera angles',
  unreal_render: 'Unreal Engine 5 render, ray tracing, nanite geometry, photorealistic CGI, cinematic lighting, game-engine quality',
  mixed_reality: 'Hybrid visual style blending multiple mediums, creative compositing, artistic interpretation of reality, unique aesthetic fusion',
};

/**
 * Resolve the media type prompt prefix for a given style key.
 * Replaces the static MEDIA_PRESET insertion with a dynamic lookup.
 */
export function set_media_type(style?: string | null): string {
  if (!style) return MEDIA_STYLE_PRESETS.live_action;
  return MEDIA_STYLE_PRESETS[style] ?? MEDIA_STYLE_PRESETS.live_action;
}

// ═══════════════════════════════════════════════════════════════════════
// GLYPH LOOKUP TABLES — keyword value -> glyph ID
// These map the canonical values from entity extractor to actual library glyphs
// ═══════════════════════════════════════════════════════════════════════

// ── Environment ──────────────────────────────────────────────────────

export const ENV_GLYPH: Record<string, string> = {
  INT: '◈Ein',
  interior: '◈Ein',
  city: '◈Ect',
  forest: '◈Efr',
  desert: '◈Eds',
  mountain: '◈Emt',
  ocean: '◈Eoc',
  cave: '◈Ecv',
  field: '◈Efd',
  ruins: '◈Ern',
  swamp: '◈Esw',
};

export const INT_EXT_GLYPH: Record<string, string> = {
  INT: '◈Ein',
  EXT: '◈Ect',
  'INT/EXT': '◈Ein',
};

// ── Time ─────────────────────────────────────────────────────────────

export const TIME_GLYPH: Record<string, string> = {
  day: '◈Tmd',
  night: '◈Tnt',
  dawn: '◈Tdn',
  dusk: '◈Tdk',
  morning: '◈Tmr',
  afternoon: '◈Taf',
  sunset: '◈Tsk',
  storm: '◈Tst',
};

// ── Hair length ──────────────────────────────────────────────────────

export const HAIR_LENGTH_GLYPH: Record<string, string> = {
  long: '◈HlLg',
  short: '◈HlSh',
  medium: '◈HlMd',
  buzz: '◈HlBz',
  very_long: '◈HlXL',
};

// ── Hair style ───────────────────────────────────────────────────────

export const HAIR_STYLE_GLYPH: Record<string, string> = {
  curly: '◈HsCr',
  straight: '◈HsSt',
  wavy: '◈HsWv',
  braided: '◈HsBr',
  bun: '◈HsBn',
  flowing: '◈HsFl',
};

// ── Hair color (uses ◈C color domain) ────────────────────────────────

export const HAIR_COLOR_GLYPH: Record<string, string> = {
  black: '◈Cbk',
  brown: '◈Cbr',
  yellow: '◈Cyl',  // blonde
  red: '◈Crd',
  auburn: '◈Cau',
  grey: '◈Cgy',
  white: '◈Cwh',
};

// ── Body build ───────────────────────────────────────────────────────

export const BUILD_GLYPH: Record<string, string> = {
  tall: '◈BbTl',
  heavy: '◈BbHv',
  slender: '◈BbSl',
  athletic: '◈BbAt',
  petite: '◈BbPt',
  average: '◈BbAv',
};

// ── Skin ─────────────────────────────────────────────────────────────

export const SKIN_GLYPH: Record<string, string> = {
  pale: '◈BsPl',
  light: '◈BsLt',
  medium: '◈BsMd',
  dark: '◈BsDk',
  weathered: '◈BsWt',
};

// ── Clothing ─────────────────────────────────────────────────────────

export const CLOTHING_GLYPH: Record<string, string> = {
  suit: '◈CLoSu',
  jacket: '◈CLuJk',
  gown: '◈CLoGw',
  robe: '◈CLuRb',
  shirt: '◈CLuSh',
  uniform: '◈CLoUn',
  armor: '◈CLuAr',
  cloak: '◈CLuCk',
  vest: '◈CLuVs',
  boots: '◈CLfBt',
  hat: '◈CLaHt',
  gloves: '◈CLaGl',
  leather: '◈CLmLt',
  pants: '◈CLlPn',
  blouse: '◈CLuBl',
  tunic: '◈CLuTn',
};

export const CLOTHING_STYLE_GLYPH: Record<string, string> = {
  formal: '◈CLsFm',
  casual: '◈CLsCa',
  military: '◈CLsMl',
  vintage: '◈CLsVn',
  punk: '◈CLsPk',
  gothic: '◈CLsGo',
  western: '◈CLsWs',
  minimalist: '◈CLsMn',
};

// ── Props ────────────────────────────────────────────────────────────

export const PROP_GLYPH: Record<string, string> = {
  long_blade: '◈PRwSd',
  utility_knife: '◈PRwDg',
  device: '◈PRwGn',
  bow: '◈PRwBw',
  staff: '◈PRwSf',
  lantern: '◈PRtLn',
  key: '◈PRtKy',
  map: '◈PRtMp',
  compass: '◈PRtCp',
  rope: '◈PRtRp',
  ring: '◈PRaRg',
  amulet: '◈PRaAm',
  book: '◈PRaBk',
  coin: '◈PRaCn',
  letter: '◈SPfLt',
  orb: '◈PRaOr',
};

// ── Mood ─────────────────────────────────────────────────────────────

export const MOOD_GLYPH: Record<string, string> = {
  calm: '◈MOcm',
  tense: '◈MOtn',
  melancholic: '◈MOml',
  joyful: '◈MOjy',
  dramatic: '◈MOdr',
  mysterious: '◈MOms',
  grim: '◈MOgm',
  epic: '◈MOep',
};

// ── Emotion -> Mood mapping ──────────────────────────────────────────

export const EMOTION_TO_MOOD: Record<string, string> = {
  hostile: '◈MOgm',
  tense: '◈MOtn',
  fearful: '◈MOgm',
  warm: '◈MOjy',
  playful: '◈MOjy',
  reverent: '◈MOep',
  neutral: '◈MOdr',
};

// ── Action ───────────────────────────────────────────────────────────

export const ACTION_KEYWORDS: Record<string, string> = {
  standing: '◈Ast', stands: '◈Ast', stand: '◈Ast',
  sitting: '◈Asn', sits: '◈Asn', sit: '◈Asn', seated: '◈Asn',
  running: '◈Arn', runs: '◈Arn', run: '◈Arn', racing: '◈Arn',
  walking: '◈Awk', walks: '◈Awk', walk: '◈Awk', strides: '◈Awk',
  kneeling: '◈Akn', kneels: '◈Akn', kneel: '◈Akn',
  looking: '◈Alc', looks: '◈Alc', stares: '◈Alc', gazes: '◈Alc',
  holding: '◈Ahr', holds: '◈Ahr', grips: '◈Ahr', clutches: '◈Ahr',
  'arms crossed': '◈Ars', 'crossed arms': '◈Ars',
  reaching: '◈Arg', reaches: '◈Arg', extends: '◈Arg',
  leaning: '◈Aln', leans: '◈Aln', lean: '◈Aln',
  turning: '◈Ala', turns: '◈Ala', turn: '◈Ala', nods: '◈Ala', nod: '◈Ala',
  // Directional gaze/hold
  'looks right': '◈Alr', 'glances right': '◈Alr', 'faces right': '◈Alr', 'points right': '◈Alr',
  'looks left': '◈All', 'glances left': '◈All', 'faces left': '◈All', 'points left': '◈All',
  'holds with left': '◈Ahl', 'left hand holds': '◈Ahl', 'left-handed': '◈Ahl',
  // Extended action verbs mapped to closest existing glyphs
  climbs: '◈Arg', climb: '◈Arg', scales: '◈Arg',
  crawls: '◈Akn', crawl: '◈Akn', creeps: '◈Akn',
  dodges: '◈Aln', dodge: '◈Aln', ducks: '◈Aln',
  leaps: '◈Arn', leap: '◈Arn', jumps: '◈Arn', jump: '◈Arn',
  throws: '◈Arg', throw: '◈Arg', hurls: '◈Arg',
  catches: '◈Ahr', catch: '◈Ahr',
  pushes: '◈Arg', push: '◈Arg', shoves: '◈Arg',
  pulls: '◈Ahr', pull: '◈Ahr', drags: '◈Ahr',
  embraces: '◈Ars', embrace: '◈Ars', hugs: '◈Ars',
  gestures: '◈Arg', gesture: '◈Arg',
  points: '◈Alr', point: '◈Alr',
  waves: '◈Arg', wave: '◈Arg',
};

// ── Shot type ────────────────────────────────────────────────────────

export const SHOT_TYPE: Record<string, string> = {
  'close-up': '◈KsCU', 'close up': '◈KsCU', closeup: '◈KsCU',
  'extreme close': '◈KsEC',
  wide: '◈KsWS', establishing: '◈KsWS', panorama: '◈KsWS',
  medium: '◈KsMS',
  'full shot': '◈KsFS',
  'over-the-shoulder': '◈KsOS', 'over the shoulder': '◈KsOS',
  pov: '◈KsPV', 'first person': '◈KsPV',
};

// ── Era ──────────────────────────────────────────────────────────────

export const ERA_GLYPH: Record<string, string> = {
  modern: '◈NReMo',
  medieval: '◈NReMd',
  ancient: '◈NReAn',
  renaissance: '◈NReRn',
  industrial: '◈NReIn',
  future: '◈NReFu',
  post_apocalyptic: '◈NRePo',
};

// ── Lighting ─────────────────────────────────────────────────────────

export const LIGHTING_PRESETS: Record<string, string[]> = {
  night_interior: ['◈LdS', '◈LqS', '◈LtW'],
  day_exterior: ['◈LdF', '◈LqH', '◈LtN'],
  dawn: ['◈LdS', '◈LqS', '◈LtW'],
  dusk: ['◈LdB', '◈LqS', '◈LtW'],
  dramatic: ['◈LdS', '◈LqH', '◈LtC'],
  soft: ['◈LdF', '◈LqS', '◈LtN'],
  dark: ['◈LdB', '◈LqS', '◈LtC'],
};

// ── Scene event ──────────────────────────────────────────────────────

export const SCENE_EVENT_KEYWORDS: Record<string, string> = {
  confrontation: '◈SEtCn', confronts: '◈SEtCn', 'face off': '◈SEtCn',
  discovery: '◈SEtDs', discovers: '◈SEtDs', finds: '◈SEtDs', reveals: '◈SEtDs',
  escape: '◈SEtEs', escapes: '◈SEtEs', flees: '◈SEtEs',
  pursuit: '◈SEtPr', chasing: '◈SEtPr', chase: '◈SEtPr',
  betrayal: '◈SEtBt', betrays: '◈SEtBt', betrayed: '◈SEtBt',
  reunion: '◈SEtRn', reunited: '◈SEtRn',
  loss: '◈SEtLs', grieving: '◈SEtLs', dead: '◈SEtLs', death: '◈SEtLs',
  victory: '◈SEtVc', triumph: '◈SEtVc', wins: '◈SEtVc',
  sacrifice: '◈SEtSc',
  revelation: '◈SEtRv', truth: '◈SEtRv', realizes: '◈SEtRv',
  arrival: '◈SEtAr', arrives: '◈SEtAr', enters: '◈SEtAr',
  departure: '◈SEtDp', leaves: '◈SEtDp', 'walks out': '◈SEtDp',
  bonding: '◈SEtBd', connection: '◈SEtBd',
  standoff: '◈SEtDl',
};

// ── Dynamics ─────────────────────────────────────────────────────────

export const DYNAMICS_KEYWORDS: Record<string, string> = {
  tension: '◈DYrTn', strained: '◈DYrTn',
  intimate: '◈DYrIn', closeness: '◈DYrIn',
  dominance: '◈DYrDm', power: '◈DYrDm', towers: '◈DYrDm',
  submission: '◈DYrSb', yielding: '◈DYrSb',
  alliance: '◈DYrAl', allied: '◈DYrAl', together: '◈DYrAl',
  rivalry: '◈DYrRv', rivals: '◈DYrRv', competing: '◈DYrRv',
  protection: '◈DYrPr', protects: '◈DYrPr', shields: '◈DYrPr',
  ignoring: '◈DYrIg', ignores: '◈DYrIg', avoids: '◈DYrIg', dismisses: '◈DYrIg',
};

export const DY_EMOTION_KEYWORDS: Record<string, string> = {
  fear: '◈DYeFr', afraid: '◈DYeFr',
  anger: '◈DYeAn', angry: '◈DYeAn', furious: '◈DYeAn',
  sorrow: '◈DYeSr', sad: '◈DYeSr', mourns: '◈DYeSr',
  joy: '◈DYeJy', joyful: '◈DYeJy',
  shock: '◈DYeSk', shocked: '◈DYeSk', stunned: '◈DYeSk',
  determination: '◈DYeDt', determined: '◈DYeDt', resolute: '◈DYeDt',
  despair: '◈DYeDp', despairing: '◈DYeDp',
  hope: '◈DYeHp', hopeful: '◈DYeHp',
  contempt: '◈DYeCn', smirk: '◈DYeCn', dismissive: '◈DYeCn',
  exhaustion: '◈DYeEx', exhausted: '◈DYeEx', tired: '◈DYeEx',
};

// ═══════════════════════════════════════════════════════════════════════
// NEW DOMAIN MAPS — wiring 141 orphaned non-composition glyphs
// ═══════════════════════════════════════════════════════════════════════

// ── Material (◈M prefix — 12 glyphs) ────────────────────────────────

export const MATERIAL_MAP: Record<string, string> = {
  leather: '◈Mlt', leathery: '◈Mlt',
  silk: '◈Msk', silky: '◈Msk',
  linen: '◈Mln',
  wool: '◈Mwl', woolen: '◈Mwl', woollen: '◈Mwl',
  cotton: '◈Mct',
  metal: '◈Mmt', metallic: '◈Mmt', steel: '◈Mmt', iron: '◈Mmt', brass: '◈Mmt',
  'stone wall': '◈Mst', stonework: '◈Mst', concrete: '◈Mst', brick: '◈Mst',
  marble: '◈Mst',
  wooden: '◈Mwd', timber: '◈Mwd', oak: '◈Mwd', pine: '◈Mwd',
  glass: '◈Mgl', crystal: '◈Mgl',
  'fur coat': '◈Mfr', pelts: '◈Mfr', pelt: '◈Mfr',
  clay: '◈Mcl', ceramic: '◈Mcl', pottery: '◈Mcl',
  velvet: '◈Mvl',
};

// ── Vocal tone (◈VCt prefix — 6 glyphs) ─────────────────────────────

export const VOCAL_TONE_MAP: Record<string, string> = {
  'warm voice': '◈VCtWm', warmly: '◈VCtWm', 'gentle voice': '◈VCtWm',
  'cold voice': '◈VCtCd', coldly: '◈VCtCd', icy: '◈VCtCd',
  gravelly: '◈VCtGr', raspy: '◈VCtGr', hoarse: '◈VCtGr',
  'silky voice': '◈VCtSl', 'smooth voice': '◈VCtSl',
  'voice breaks': '◈VCtBk', 'voice cracks': '◈VCtBk', 'broken voice': '◈VCtBk',
  booming: '◈VCtBm', thunderous: '◈VCtBm', resonant: '◈VCtBm',
};

// ── Vocal pace/delivery (◈VCp prefix — 6 glyphs) ────────────────────

export const VOCAL_PACE_MAP: Record<string, string> = {
  whispers: '◈VCpWh', whisper: '◈VCpWh', murmurs: '◈VCpWh', murmur: '◈VCpWh',
  shouts: '◈VCpSh', shout: '◈VCpSh', yells: '◈VCpSh', yell: '◈VCpSh',
  screams: '◈VCpSh', scream: '◈VCpSh',
  monotone: '◈VCpMn', 'flat delivery': '◈VCpMn', deadpan: '◈VCpMn',
  sings: '◈VCpSg', singing: '◈VCpSg', hums: '◈VCpSg', chants: '◈VCpSg',
  stammers: '◈VCpSt', stammer: '◈VCpSt', stutters: '◈VCpSt', hesitates: '◈VCpSt',
  drawls: '◈VCpDw', drawl: '◈VCpDw',
};

// ── Spatial position (◈SPp prefix — 8 glyphs) ───────────────────────

export const SPATIAL_POSITION_MAP: Record<string, string> = {
  'face to face': '◈SPpFc', 'faces him': '◈SPpFc', 'faces her': '◈SPpFc',
  'facing each other': '◈SPpFc',
  'back to back': '◈SPpBb', 'backs turned': '◈SPpBb',
  'surrounded by': '◈SPpSr', encircled: '◈SPpSr',
  'stands alone': '◈SPpIs', 'alone in the': '◈SPpIs',
  elevated: '◈SPpEl', 'above them': '◈SPpEl', 'towers over': '◈SPpEl',
  'crouches below': '◈SPpBl', 'kneels before': '◈SPpBl', 'at his feet': '◈SPpBl',
  'leads the way': '◈SPpLd', 'steps ahead': '◈SPpLd', 'out in front': '◈SPpLd',
  'backed into': '◈SPpCr', cornered: '◈SPpCr', 'trapped against': '◈SPpCr',
};

// ── Spatial focal anchor (◈SPf prefix — 9 remaining orphans) ────────

export const SPATIAL_FOCAL_MAP: Record<string, string> = {
  'draws weapon': '◈SPfWp', 'raises gun': '◈SPfWp', brandishes: '◈SPfWp',
  unholsters: '◈SPfWp', 'draws a blade': '◈SPfWp',
  'door opens': '◈SPfDr', 'door swings': '◈SPfDr', 'through the door': '◈SPfDr',
  doorway: '◈SPfDr',
  flames: '◈SPfFr', burning: '◈SPfFr', fireplace: '◈SPfFr',
  'fire crackles': '◈SPfFr', bonfire: '◈SPfFr',
  'holds up': '◈SPfOb', 'raises the': '◈SPfOb', 'clutches the object': '◈SPfOb',
  mirror: '◈SPfMr', reflection: '◈SPfMr', 'her reflection': '◈SPfMr',
  bleeding: '◈SPfBd', wound: '◈SPfBd', 'blood on': '◈SPfBd',
  'casts a shadow': '◈SPfSh', 'shadow falls': '◈SPfSh', silhouette: '◈SPfSh',
  'locked door': '◈SPfLk', 'lock on': '◈SPfLk', 'bolt slides': '◈SPfLk',
  'the crown': '◈SPfCr', 'on the throne': '◈SPfCr', coronet: '◈SPfCr',
};

// ── Narrative beat type (◈NRb prefix — 7 glyphs) ────────────────────

export const NARRATIVE_BEAT_MAP: Record<string, string> = {
  'opens with': '◈NRbSt', establishes: '◈NRbSt', introduces: '◈NRbSt',
  'inciting incident': '◈NRbIn', catalyst: '◈NRbIn', 'set in motion': '◈NRbIn',
  'rising action': '◈NRbRs', escalates: '◈NRbRs', 'builds toward': '◈NRbRs',
  climactic: '◈NRbCx', showdown: '◈NRbCx', 'final confrontation': '◈NRbCx',
  'falling action': '◈NRbFl', 'winds down': '◈NRbFl', aftermath: '◈NRbFl',
  resolution: '◈NRbRe', resolves: '◈NRbRe', concludes: '◈NRbRe', 'final scene': '◈NRbRe',
  'unexpected twist': '◈NRbTw', 'sudden turn': '◈NRbTw', 'the twist': '◈NRbTw',
};

// ── Narrative scope (◈NRs prefix — 6 glyphs) ────────────────────────

export const NARRATIVE_SCOPE_MAP: Record<string, string> = {
  'close quarters': '◈NRsIt', 'intimate setting': '◈NRsIt', 'tight space': '◈NRsIt',
  'small room': '◈NRsRm', 'in the chamber': '◈NRsRm', 'in the cell': '◈NRsRm',
  'through the building': '◈NRsBd', 'down the corridor': '◈NRsBd', 'in the hall': '◈NRsBd',
  'on the street': '◈NRsSt', 'in the alley': '◈NRsSt', 'along the road': '◈NRsSt',
  'vast expanse': '◈NRsVs', 'wide open': '◈NRsVs', 'on the horizon': '◈NRsVs',
  'from above': '◈NRsAr', 'aerial view': '◈NRsAr', 'overhead shot': '◈NRsAr',
};

// ── Posture (◈Bp prefix — 5 glyphs) ─────────────────────────────────

export const POSTURE_GLYPH: Record<string, string> = {
  'stands upright': '◈BpUp', 'rigid posture': '◈BpUp', 'back straight': '◈BpUp',
  'straight-backed': '◈BpUp', 'at attention': '◈BpUp',
  'at ease': '◈BpRx', 'relaxed posture': '◈BpRx', loosely: '◈BpRx',
  stiffens: '◈BpTn', 'rigid with': '◈BpTn', 'body tense': '◈BpTn',
  hunched: '◈BpHn', stooped: '◈BpHn', slumped: '◈BpHn', slouches: '◈BpHn',
  'leans against': '◈BpLn', 'slouching against': '◈BpLn', 'propped against': '◈BpLn',
};

// ── Scene event intensity (◈SEi prefix — 5 glyphs) ──────────────────

export const SCENE_INTENSITY_MAP: Record<string, string> = {
  'in silence': '◈SEiQu', 'dead quiet': '◈SEiQu', 'barely a sound': '◈SEiQu',
  simmering: '◈SEiSm', uneasy: '◈SEiSm', 'undercurrent of': '◈SEiSm',
  'heated argument': '◈SEiHt', 'voices raised': '◈SEiHt', 'intense exchange': '◈SEiHt',
  erupts: '◈SEiEx', 'explodes into': '◈SEiEx', 'everything peaks': '◈SEiEx',
  'in the aftermath': '◈SEiAf', wreckage: '◈SEiAf', 'dust settles': '◈SEiAf',
};

// ── Lighting (individual keyword triggers incl. orphan glyphs) ───────

export const LIGHTING_KEYWORD_MAP: Record<string, string> = {
  spotlight: '◈LdT', 'top light': '◈LdT', 'overhead light': '◈LdT',
  'lit from above': '◈LdT',
  uplit: '◈LdU', 'under-lit': '◈LdU', 'light from below': '◈LdU',
  'ambient light': '◈LqAm', 'diffuse light': '◈LqAm', 'flat lighting': '◈LqAm',
  'fill light': '◈LqAm',
  backlit: '◈LdB', 'rim light': '◈LdB', 'back light': '◈LdB',
  neon: '◈LtC', 'neon glow': '◈LtC', fluorescent: '◈LtC',
  candlelight: '◈LtW', candlelit: '◈LtW', firelight: '◈LtW',
  moonlight: '◈LtC', moonlit: '◈LtC',
  'harsh light': '◈LqH', 'harsh shadows': '◈LqH', 'stark lighting': '◈LqH',
  'soft light': '◈LqS', 'softly lit': '◈LqS', diffused: '◈LqS',
};

// ── Color (extended — 7 orphan ◈C glyphs) ───────────────────────────

export const COLOR_GLYPH: Record<string, string> = {
  orange: '◈Cor', amber: '◈Cor', rust: '◈Cor', 'burnt orange': '◈Cor',
  green: '◈Cgn', olive: '◈Cgn', emerald: '◈Cgn', jade: '◈Cgn',
  blue: '◈Cbl', navy: '◈Cbl', cobalt: '◈Cbl', azure: '◈Cbl', sapphire: '◈Cbl',
  purple: '◈Cpr', violet: '◈Cpr', indigo: '◈Cpr', mauve: '◈Cpr',
  pink: '◈Cpk', rose: '◈Cpk', blush: '◈Cpk',
  tan: '◈Ctn', beige: '◈Ctn', khaki: '◈Ctn', sand: '◈Ctn',
  cream: '◈Ccr', ivory: '◈Ccr', 'off-white': '◈Ccr',
};

// ── Clothing — lower garments (◈CLl prefix) ──────────────────────────

export const CLOTHING_LOWER_GLYPH: Record<string, string> = {
  skirt: '◈CLlSk', 'midi skirt': '◈CLlSk', miniskirt: '◈CLlSk', 'pleated skirt': '◈CLlSk',
  shorts: '◈CLlSr', 'cut-offs': '◈CLlSr', 'short pants': '◈CLlSr',
  leggings: '◈CLlLg', tights: '◈CLlLg',
};

// ── Clothing — footwear (◈CLf prefix) ───────────────────────────────

export const CLOTHING_FEET_GLYPH: Record<string, string> = {
  shoes: '◈CLfSh', sneakers: '◈CLfSh', heels: '◈CLfSh', loafers: '◈CLfSh',
  flats: '◈CLfSh', oxfords: '◈CLfSh',
  sandals: '◈CLfSn', 'flip flops': '◈CLfSn', 'thong sandals': '◈CLfSn',
  barefoot: '◈CLfBr', 'bare feet': '◈CLfBr', 'without shoes': '◈CLfBr',
};

// ── Clothing — accessories (◈CLa prefix) ─────────────────────────────

export const CLOTHING_ACCESSORY_GLYPH: Record<string, string> = {
  scarf: '◈CLaSc', shawl: '◈CLaSc', 'wrap around neck': '◈CLaSc',
  belt: '◈CLaBt', 'holster belt': '◈CLaBt', cinched: '◈CLaBt',
  glasses: '◈CLaGs', sunglasses: '◈CLaGs', spectacles: '◈CLaGs', goggles: '◈CLaGs',
  mask: '◈CLaMk', 'face mask': '◈CLaMk', 'gas mask': '◈CLaMk',
  jewelry: '◈CLaJw', necklace: '◈CLaJw', bracelet: '◈CLaJw', earrings: '◈CLaJw',
  watch: '◈CLaWt', wristwatch: '◈CLaWt', timepiece: '◈CLaWt',
  bag: '◈CLaBg', satchel: '◈CLaBg', backpack: '◈CLaBg', purse: '◈CLaBg',
  cape: '◈CLaCp', mantle: '◈CLaCp',
  crown: '◈CLaCn', tiara: '◈CLaCn', circlet: '◈CLaCn', diadem: '◈CLaCn',
  veil: '◈CLaVl', veiled: '◈CLaVl',
  bandana: '◈CLaBd', headband: '◈CLaBd', 'head wrap': '◈CLaBd',
  sash: '◈CLaSs', ribbon: '◈CLaSs', 'waist sash': '◈CLaSs',
};

// ── Clothing — fit (◈CLx prefix) ─────────────────────────────────────

export const CLOTHING_FIT_GLYPH: Record<string, string> = {
  tailored: '◈CLxTl', bespoke: '◈CLxTl', 'perfectly fitted': '◈CLxTl',
  oversized: '◈CLxOs', baggy: '◈CLxOs', 'loose-fitting': '◈CLxOs',
  'form-fitting': '◈CLxFt', skintight: '◈CLxFt', 'tight-fitting': '◈CLxFt',
  'draped over': '◈CLxDr', 'draped in': '◈CLxDr',
  'layered clothing': '◈CLxLy', 'multiple layers': '◈CLxLy',
  distressed: '◈CLxDs', torn: '◈CLxDs', tattered: '◈CLxDs', frayed: '◈CLxDs',
  billowing: '◈CLxFl', 'flowing garment': '◈CLxFl',
  'structured jacket': '◈CLxSt', 'stiff collar': '◈CLxSt',
  'crop top': '◈CLxCr', cropped: '◈CLxCr',
  asymmetric: '◈CLxAs', 'one-shoulder': '◈CLxAs',
};

// ── Clothing — outfit sets (◈CLo prefix) ─────────────────────────────

export const CLOTHING_OUTFIT_GLYPH: Record<string, string> = {
  'tactical gear': '◈CLoTc', 'tactical vest': '◈CLoTc', 'tactical outfit': '◈CLoTc',
  'wedding dress': '◈CLoWd', 'bridal gown': '◈CLoWd', 'wedding attire': '◈CLoWd',
  'festival outfit': '◈CLoFv', 'festival wear': '◈CLoFv',
  'ritual garb': '◈CLoRt', 'ceremonial dress': '◈CLoRt', 'ritual clothing': '◈CLoRt',
  sportswear: '◈CLoSp', 'athletic wear': '◈CLoSp', tracksuit: '◈CLoSp',
  workwear: '◈CLoWk', overalls: '◈CLoWk', 'work clothes': '◈CLoWk',
  sleepwear: '◈CLoSl', pajamas: '◈CLoSl', nightgown: '◈CLoSl',
  swimwear: '◈CLoSm', swimsuit: '◈CLoSm', bikini: '◈CLoSm', wetsuit: '◈CLoSm',
  apron: '◈CLoAp',
  costume: '◈CLoCt', disguise: '◈CLoCt', 'in costume': '◈CLoCt',
  regalia: '◈CLoRg', 'royal regalia': '◈CLoRg', 'full regalia': '◈CLoRg',
};

// ── Clothing — fabric (◈CLm prefix) ─────────────────────────────────

export const CLOTHING_FABRIC_GLYPH: Record<string, string> = {
  'silk dress': '◈CLmSk', 'silk shirt': '◈CLmSk', silken: '◈CLmSk',
  denim: '◈CLmDn', jeans: '◈CLmDn',
  'linen shirt': '◈CLmLn', 'linen suit': '◈CLmLn',
  lace: '◈CLmLc', lacework: '◈CLmLc', 'lace trim': '◈CLmLc',
  'wool coat': '◈CLmWl', 'woolen coat': '◈CLmWl',
  'satin gown': '◈CLmSt', 'satin dress': '◈CLmSt', satiny: '◈CLmSt',
  'mesh top': '◈CLmMs', 'mesh shirt': '◈CLmMs', netting: '◈CLmMs',
  'fur trim': '◈CLmFr', 'fur-trimmed': '◈CLmFr', 'fur collar': '◈CLmFr',
  sequined: '◈CLmSq', sequins: '◈CLmSq', 'glittering gown': '◈CLmSq',
  tweed: '◈CLmTw', 'tweed jacket': '◈CLmTw',
  'velvet jacket': '◈CLmVl', 'velvet dress': '◈CLmVl', velveteen: '◈CLmVl',
  'cotton shirt': '◈CLmCt', 'cotton dress': '◈CLmCt',
  chiffon: '◈CLmCf', 'chiffon blouse': '◈CLmCf',
};

// ── Clothing — inner/base layer (◈CLi prefix) ────────────────────────

export const CLOTHING_INNER_GLYPH: Record<string, string> = {
  undershirt: '◈CLiUs', 't-shirt under': '◈CLiUs', 'undershirt beneath': '◈CLiUs',
  camisole: '◈CLiCm', cami: '◈CLiCm', 'tank top': '◈CLiCm',
  slip: '◈CLiSl', 'slip dress': '◈CLiSl',
  thermal: '◈CLiTh', 'thermal underwear': '◈CLiTh', 'long underwear': '◈CLiTh',
  'wrapped in': '◈CLiWr', 'wrapped around': '◈CLiWr',
};

// ── Clothing — style extended (◈CLs prefix) ──────────────────────────

export const CLOTHING_STYLE_EXTENDED: Record<string, string> = {
  streetwear: '◈CLsSw', 'street style': '◈CLsSw', 'urban streetwear': '◈CLsSw',
  bohemian: '◈CLsBo', boho: '◈CLsBo', hippie: '◈CLsBo',
  'haute couture': '◈CLsHc', 'high fashion': '◈CLsHc', couture: '◈CLsHc',
  tribal: '◈CLsTr', 'indigenous garment': '◈CLsTr',
  'romantic style': '◈CLsRo', 'soft feminine': '◈CLsRo', 'romantic dress': '◈CLsRo',
  preppy: '◈CLsPr', 'ivy league': '◈CLsPr', collegiate: '◈CLsPr',
  sporty: '◈CLsAt', 'athletic style': '◈CLsAt',
};


// ═══════════════════════════════════════════════════════════════════════
// KEYWORD MATCHING UTILITIES
// ═══════════════════════════════════════════════════════════════════════

/** Find first matching keyword in text. */
export function findKeyword(text: string, keywords: Record<string, string>): string | null {
  const lower = text.toLowerCase();
  for (const [keyword, glyph] of Object.entries(keywords)) {
    if (lower.includes(keyword)) {
      return glyph;
    }
  }
  return null;
}

/** Find all matching keywords in text, up to limit. */
export function findAllKeywords(
  text: string,
  keywords: Record<string, string>,
  limit: number = 3,
): string[] {
  const lower = text.toLowerCase();
  const found: string[] = [];
  const seen = new Set<string>();
  for (const [keyword, glyph] of Object.entries(keywords)) {
    if (lower.includes(keyword) && !seen.has(glyph)) {
      found.push(glyph);
      seen.add(glyph);
      if (found.length >= limit) break;
    }
  }
  return found;
}


// ═══════════════════════════════════════════════════════════════════════
// LIGHTING RESOLVER
// ═══════════════════════════════════════════════════════════════════════

export function getLighting(
  intExt: string,
  timeOfDay: string,
  mood: string,
): string[] {
  if (timeOfDay === 'night' && intExt === 'INT') return LIGHTING_PRESETS.night_interior;
  if (timeOfDay === 'dawn') return LIGHTING_PRESETS.dawn;
  if (timeOfDay === 'dusk' || timeOfDay === 'sunset') return LIGHTING_PRESETS.dusk;
  if (['grim', 'tense', 'mysterious'].includes(mood)) return LIGHTING_PRESETS.dramatic;
  if (['calm', 'joyful'].includes(mood)) return LIGHTING_PRESETS.soft;
  if (intExt === 'INT') return LIGHTING_PRESETS.night_interior;
  return LIGHTING_PRESETS.day_exterior;
}


// ═══════════════════════════════════════════════════════════════════════
// SHOT TYPE RESOLVER
// ═══════════════════════════════════════════════════════════════════════

export function getShotType(
  text: string,
  frameIndex: number,
  hasDialogue: boolean,
  numChars: number,
): string {
  const shot = findKeyword(text, SHOT_TYPE);
  if (shot) return shot;

  const lower = text.toLowerCase();
  if (lower.includes('montage') || lower.includes('rapid')) return '◈KsWS';
  if (frameIndex === 0 && numChars === 0) return '◈KsWS';
  if (hasDialogue && numChars <= 2) return '◈KsCU';
  if (hasDialogue && numChars > 2) return '◈KsMS';
  return '◈KsMS';
}


// ═══════════════════════════════════════════════════════════════════════
// FACTION UNIFORM + PROP INHERITANCE
// ═══════════════════════════════════════════════════════════════════════

/** Map a faction's uniform description to clothing glyph IDs. */
export function mapFactionUniformGlyphs(uniformText: string): string[] {
  if (!uniformText) return [];

  const glyphs: string[] = [];
  const seen = new Set<string>();
  const lower = uniformText.toLowerCase();

  const add = (g: string): void => {
    if (!seen.has(g)) {
      glyphs.push(g);
      seen.add(g);
    }
  };

  // Direct-match clothing tables
  const directTables = [
    CLOTHING_ACCESSORY_GLYPH, CLOTHING_FIT_GLYPH, CLOTHING_FABRIC_GLYPH,
    CLOTHING_LOWER_GLYPH, CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH,
    CLOTHING_STYLE_EXTENDED, CLOTHING_INNER_GLYPH,
  ];
  for (const table of directTables) {
    for (const [keyword, glyph] of Object.entries(table)) {
      if (lower.includes(keyword)) add(glyph);
    }
  }

  // Color from uniform
  for (const [keyword, glyph] of Object.entries(COLOR_GLYPH)) {
    if (lower.includes(keyword)) add(glyph);
  }

  // Material from uniform
  for (const [keyword, glyph] of Object.entries(MATERIAL_MAP)) {
    if (lower.includes(keyword)) add(glyph);
  }

  return glyphs;
}

/** Map a faction's equipment description to prop glyph IDs. */
export function mapFactionEquipmentGlyphs(equipmentText: string): string[] {
  if (!equipmentText) return [];

  const glyphs: string[] = [];
  const seen = new Set<string>();
  const lower = equipmentText.toLowerCase();

  // Direct prop matches
  for (const [keyword, glyph] of Object.entries(PROP_GLYPH)) {
    if (lower.includes(keyword) && !seen.has(glyph)) {
      glyphs.push(glyph);
      seen.add(glyph);
    }
  }

  return glyphs;
}

/**
 * Resolve faction inheritance for a character.
 *
 * If the character has explicit clothing in their fields, those take priority.
 * Otherwise, inherit the faction's uniform glyphs as defaults.
 *
 * Returns [clothingGlyphs, propGlyphs] inherited from faction.
 */
export function resolveCharacterFactionGlyphs(
  characterFields: Record<string, string>,
  factionFields: Record<string, string> | null,
): [string[], string[]] {
  if (!factionFields) return [[], []];

  let uniformGlyphs = mapFactionUniformGlyphs(factionFields.uniform ?? '');
  const equipGlyphs = mapFactionEquipmentGlyphs(factionFields.equipment ?? '');

  const charClothing = characterFields.clothing ?? '';
  if (charClothing && charClothing.length > 20) {
    uniformGlyphs = [];
  }

  return [uniformGlyphs, equipGlyphs];
}


// ═══════════════════════════════════════════════════════════════════════
// FRAME BUILDER — assemble glyph prompt for a single scene frame
//
// Assembly order:
//   environment -> time -> mood -> characters -> clothing -> action ->
//   spatial -> props -> dynamics -> composition -> lighting -> era
// ═══════════════════════════════════════════════════════════════════════

/** Entity fields extracted from script text. */
export interface EntityFields {
  hairLength?: string;
  hairStyle?: string;
  hairColor?: string;
  build?: string;
  skin?: string;
  clothing: string[];
  clothingStyle?: string;
  props: string[];
  era?: string;
  rawDescription?: string;
}

/** Scene frame data for prompt generation. */
export interface SceneFrame {
  sceneNumber: number;
  sceneHeading: string;
  intExt: string;
  location: string;
  timeOfDay: string;
  actionDescription: string;
  charactersPresent: string[];
  dialogueLines: Array<{ character: string; text: string }>;
  moodKeywords: string[];
}

/** Result of building a frame prompt. */
export interface FramePromptResult {
  frameNumber: number;
  prompt: string;
  characters: string[];
  location: string;
  mood: string;
  composition: string;
  glyphCount: number;
  glyphsUsed: string[];
}

/**
 * Convert local camelCase SceneFrame to canonical snake_case SceneFrame
 * used by CompositionEngine.
 */
function toCanonicalScene(scene: SceneFrame): CanonicalSceneFrame {
  return {
    scene_number: scene.sceneNumber,
    scene_heading: scene.sceneHeading,
    int_ext: scene.intExt,
    location: scene.location,
    time_of_day: scene.timeOfDay,
    action_description: scene.actionDescription,
    characters_present: scene.charactersPresent,
    dialogue_lines: scene.dialogueLines.map(dl => ({
      character: dl.character,
      text: dl.text,
      offset: 0,
    })),
    mood_keywords: scene.moodKeywords,
    raw_text: scene.actionDescription,
    offset: 0,
  };
}

/**
 * Build a single glyph prompt for a scene frame.
 *
 * Assembly order: environment -> time -> mood -> characters -> clothing ->
 * action -> spatial -> props -> dynamics -> composition -> lighting -> era
 *
 * When `scenes` is provided, CompositionEngine infers all 10 composition
 * glyphs (shot, angle, placement, grouping, blocking, movement, focus,
 * transition, lens, rule). Without it, falls back to getShotType() only.
 */
export function buildFramePrompt(
  scene: SceneFrame,
  entityFields: Record<string, EntityFields>,
  frameIndex: number = 0,
  mediaStyle?: string,
  scenes?: SceneFrame[],
  sceneIndex?: number,
): FramePromptResult {
  const glyphs: string[] = [];
  const allText =
    scene.actionDescription +
    ' ' +
    scene.dialogueLines.map(dl => dl.text).join(' ');

  // ── 1. Environment
  if (scene.intExt === 'INT') {
    glyphs.push('◈Ein');
  } else {
    const locLower = scene.location.toLowerCase();
    let envFound = false;
    for (const [keyword, glyph] of Object.entries(ENV_GLYPH)) {
      if (locLower.includes(keyword)) {
        glyphs.push(glyph);
        envFound = true;
        break;
      }
    }
    if (!envFound) {
      glyphs.push(INT_EXT_GLYPH[scene.intExt] ?? '◈Ect');
    }
  }

  // ── 2. Time
  glyphs.push(TIME_GLYPH[scene.timeOfDay] ?? '◈Tmd');

  // ── 3. Mood
  const primaryMood = scene.moodKeywords[0] ?? 'dramatic';
  glyphs.push(MOOD_GLYPH[primaryMood] ?? '◈MOdr');

  // ── 4. Character appearance (top 2 characters)
  const topChars = scene.charactersPresent.slice(0, 2);
  for (const char of topChars) {
    const ef = entityFields[char];
    if (!ef) continue;

    // Hair
    if (ef.hairLength && HAIR_LENGTH_GLYPH[ef.hairLength]) {
      glyphs.push(HAIR_LENGTH_GLYPH[ef.hairLength]);
    }
    if (ef.hairStyle && HAIR_STYLE_GLYPH[ef.hairStyle]) {
      glyphs.push(HAIR_STYLE_GLYPH[ef.hairStyle]);
    }
    if (ef.hairColor && HAIR_COLOR_GLYPH[ef.hairColor]) {
      glyphs.push(HAIR_COLOR_GLYPH[ef.hairColor]);
    }

    // Build
    if (ef.build && BUILD_GLYPH[ef.build]) {
      glyphs.push(BUILD_GLYPH[ef.build]);
    }

    // Skin
    if (ef.skin && SKIN_GLYPH[ef.skin]) {
      glyphs.push(SKIN_GLYPH[ef.skin]);
    }

    // Clothing (first 2)
    for (const cl of ef.clothing.slice(0, 2)) {
      if (CLOTHING_GLYPH[cl]) glyphs.push(CLOTHING_GLYPH[cl]);
    }

    // Clothing style
    if (ef.clothingStyle && CLOTHING_STYLE_GLYPH[ef.clothingStyle]) {
      glyphs.push(CLOTHING_STYLE_GLYPH[ef.clothingStyle]);
    }
  }

  // ── 4b. Extended clothing, posture, and vocal per character
  for (const char of topChars) {
    const ef = entityFields[char];
    if (!ef) continue;
    const ctx = ef.rawDescription ?? '';

    // Extended clothing maps
    for (const cl of ef.clothing) {
      for (const extMap of [CLOTHING_LOWER_GLYPH, CLOTHING_FEET_GLYPH, CLOTHING_OUTFIT_GLYPH]) {
        if (extMap[cl]) {
          glyphs.push(extMap[cl]);
          break;
        }
      }
    }

    // Scan character context for accessories, fit, fabric, inner, extended style
    if (ctx) {
      for (const g of findAllKeywords(ctx, CLOTHING_ACCESSORY_GLYPH, 2)) {
        glyphs.push(g);
      }
      const fit = findKeyword(ctx, CLOTHING_FIT_GLYPH);
      if (fit) glyphs.push(fit);
      const fabric = findKeyword(ctx, CLOTHING_FABRIC_GLYPH);
      if (fabric) glyphs.push(fabric);
      const inner = findKeyword(ctx, CLOTHING_INNER_GLYPH);
      if (inner) glyphs.push(inner);
      const styleExt = findKeyword(ctx, CLOTHING_STYLE_EXTENDED);
      if (styleExt) glyphs.push(styleExt);
      const posture = findKeyword(ctx, POSTURE_GLYPH);
      if (posture) glyphs.push(posture);
      const vocalTone = findKeyword(ctx, VOCAL_TONE_MAP);
      if (vocalTone) glyphs.push(vocalTone);
    }
  }

  // ── 5. Action
  const actionGlyphs = findAllKeywords(allText, ACTION_KEYWORDS, 2);
  glyphs.push(...actionGlyphs);
  if (actionGlyphs.length === 0) glyphs.push('◈Ast');  // default standing

  // ── 5b. Posture from scene text
  const postureScene = findKeyword(allText, POSTURE_GLYPH);
  if (postureScene) glyphs.push(postureScene);

  // ── 5c. Spatial position and focal anchors
  const spatialPos = findKeyword(allText, SPATIAL_POSITION_MAP);
  if (spatialPos) glyphs.push(spatialPos);
  const spatialFocal = findKeyword(allText, SPATIAL_FOCAL_MAP);
  if (spatialFocal) glyphs.push(spatialFocal);

  // ── 6. Props
  for (const char of topChars) {
    const ef = entityFields[char];
    if (ef) {
      for (const prop of ef.props.slice(0, 2)) {
        if (PROP_GLYPH[prop]) glyphs.push(PROP_GLYPH[prop]);
      }
    }
  }

  // ── 7. Scene event
  const event = findKeyword(allText, SCENE_EVENT_KEYWORDS);
  if (event) glyphs.push(event);

  // ── 8. Dynamics (emotion visible in body language)
  const dyEmotion = findKeyword(allText, DY_EMOTION_KEYWORDS);
  if (dyEmotion) glyphs.push(dyEmotion);
  const dyRel = findKeyword(allText, DYNAMICS_KEYWORDS);
  if (dyRel) glyphs.push(dyRel);

  // ── 8b. Scene event intensity
  const intensity = findKeyword(allText, SCENE_INTENSITY_MAP);
  if (intensity) glyphs.push(intensity);

  // ── 8c. Vocal delivery (from dialogue lines)
  const vocalPace = findKeyword(allText, VOCAL_PACE_MAP);
  if (vocalPace) glyphs.push(vocalPace);
  const vocalToneScene = findKeyword(allText, VOCAL_TONE_MAP);
  if (vocalToneScene) glyphs.push(vocalToneScene);

  // ── 8d. Material context (environment surfaces and textures)
  const mat = findKeyword(allText, MATERIAL_MAP);
  if (mat) glyphs.push(mat);

  // ── 8e. Narrative beat type and scope
  const beat = findKeyword(allText, NARRATIVE_BEAT_MAP);
  if (beat) glyphs.push(beat);
  const scope = findKeyword(allText, NARRATIVE_SCOPE_MAP);
  if (scope) glyphs.push(scope);

  // ── 8f. Scene-level color accent
  const colorAccent = findKeyword(allText, COLOR_GLYPH);
  if (colorAccent) glyphs.push(colorAccent);

  // ── 9. Composition (shot, angle, placement, grouping, blocking, movement,
  //        focus, transition, lens, rule) — inferred from scene structure
  let shot: string;
  if (scenes) {
    const idx = sceneIndex ?? frameIndex;
    const canonicalScenes = scenes.map(toCanonicalScene);
    const engine = new CompositionEngine();
    const comp = engine.inferComposition(canonicalScenes[idx], canonicalScenes, idx);
    const compGlyphs = [
      comp.shot, comp.angle, comp.placement, comp.grouping,
      comp.focus, comp.movement, comp.blocking, comp.transition,
      comp.lens, comp.rule,
    ].filter(Boolean);
    glyphs.push(...compGlyphs);
    shot = comp.shot;
  } else {
    // Fallback for callers that don't pass scenes
    shot = getShotType(
      scene.actionDescription + ' ' + scene.sceneHeading,
      frameIndex,
      scene.dialogueLines.length > 0,
      scene.charactersPresent.length,
    );
    glyphs.push(shot);
  }

  // ── 10. Lighting
  const lighting = getLighting(scene.intExt, scene.timeOfDay, primaryMood);
  glyphs.push(...lighting);

  // ── 10b. Specific lighting keywords
  const lightKw = findKeyword(allText, LIGHTING_KEYWORD_MAP);
  if (lightKw) glyphs.push(lightKw);

  // ── 11. Era
  for (const char of topChars) {
    const ef = entityFields[char];
    if (ef?.era && ERA_GLYPH[ef.era]) {
      glyphs.push(ERA_GLYPH[ef.era]);
      break;
    }
  }

  // ── Deduplicate while preserving order
  const seen = new Set<string>();
  const uniqueGlyphs: string[] = [];
  for (const g of glyphs) {
    if (!seen.has(g)) {
      seen.add(g);
      uniqueGlyphs.push(g);
    }
  }

  // ── Build prompt string with scope operators
  const glyphString = uniqueGlyphs.join(' \u2227 ');
  const mediaPrefix = set_media_type(mediaStyle);
  const prompt = `${mediaPrefix}\n\u25C9 scene:: ${glyphString} \u21D2 \u25C8Pi` + PROMPT_SUFFIX;

  return {
    frameNumber: frameIndex + 1,
    prompt,
    characters: [...topChars],
    location: scene.location,
    mood: primaryMood,
    composition: shot,
    glyphCount: uniqueGlyphs.length,
    glyphsUsed: uniqueGlyphs,
  };
}


// ═══════════════════════════════════════════════════════════════════════
// DB-BACKED FRAME PROMPT BUILDER
// ═══════════════════════════════════════════════════════════════════════

/**
 * Build a frame prompt by loading glyphs directly from the database.
 *
 * Assembly:
 *   1. pointGlyphs for pointId (most specific)
 *   2. Walk points.parentId chain → accumulate parent pointGlyphs (inherited)
 *   3. entityGlyphs for each entityId (character/entity characteristics)
 *   4. Deduplicate preserving first-occurrence order
 *   5. Assemble: MEDIA_PRESET + glyph chain + PROMPT_SUFFIX
 */
export async function buildFramePromptFromDB(
  pointId: string,
  entityIds: string[],
  db: Db,
  frameIndex: number = 0,
  mediaStyle?: string,
): Promise<FramePromptResult> {
  // Load glyphs for the current point
  const pointGlyphRows = await db
    .select({ glyphId: pointGlyphsSchema.glyphId })
    .from(pointGlyphsSchema)
    .where(eq(pointGlyphsSchema.pointId, pointId));

  // Walk parent chain to collect inherited glyphs
  const parentGlyphs: string[] = [];
  const visited = new Set<string>([pointId]);
  let currentId: string | null = pointId;

  while (currentId) {
    const ptRows: Array<{ parentId: string | null }> = await db
      .select({ parentId: pointsSchema.parentId })
      .from(pointsSchema)
      .where(eq(pointsSchema.id, currentId))
      .limit(1);

    const parentId: string | null = ptRows[0]?.parentId ?? null;
    if (!parentId || visited.has(parentId)) break;
    visited.add(parentId);

    const parentRows = await db
      .select({ glyphId: pointGlyphsSchema.glyphId })
      .from(pointGlyphsSchema)
      .where(eq(pointGlyphsSchema.pointId, parentId));

    for (const row of parentRows) {
      if (row.glyphId) parentGlyphs.push(row.glyphId);
    }
    currentId = parentId;
  }

  // Load entity glyphs for all provided entity IDs
  const entityGlyphRows = entityIds.length > 0
    ? await db
        .select({ glyphId: entityGlyphsSchema.glyphId })
        .from(entityGlyphsSchema)
        .where(inArray(entityGlyphsSchema.entityId, entityIds))
    : [];

  // Combine: current point → parent chain → entity glyphs
  const raw = [
    ...pointGlyphRows.map(r => r.glyphId),
    ...parentGlyphs,
    ...entityGlyphRows.map(r => r.glyphId),
  ].filter((g): g is string => Boolean(g));

  // Deduplicate preserving first-occurrence (domain) order
  const seen = new Set<string>();
  const glyphs: string[] = [];
  for (const g of raw) {
    if (!seen.has(g)) {
      seen.add(g);
      glyphs.push(g);
    }
  }

  const glyphString = glyphs.join(' \u2227 ');
  const mediaPrefix = set_media_type(mediaStyle);
  const prompt = `${mediaPrefix}\n\u25C9 scene:: ${glyphString} \u21D2 \u25C8Pi` + PROMPT_SUFFIX;

  return {
    frameNumber: frameIndex + 1,
    prompt,
    characters: [],
    location: '',
    mood: '',
    composition: '',
    glyphCount: glyphs.length,
    glyphsUsed: glyphs,
  };
}


// ═══════════════════════════════════════════════════════════════════════
// NATURAL LANGUAGE WEIGHT ENHANCER
// ═══════════════════════════════════════════════════════════════════════

/**
 * Enhance a prompt by inserting natural language weighted terms before the
 * glyph chain. Extracts mood and action keywords from the scene, wraps
 * controlling terms with SD-style attention weights, and inserts them
 * between the MEDIA_PRESET header and the ◉ scene:: line.
 *
 * Output format:
 *   MEDIA_PRESET
 *   (primary term:1.3), (secondary term:1.2),
 *   ◉ scene:: [glyphs] ⇒ ◈Pi
 *   PROMPT_SUFFIX
 */
export function enhancePromptWeights(prompt: string, scene: SceneFrame): string {
  const allText = scene.actionDescription + ' ' +
    scene.dialogueLines.map(dl => dl.text).join(' ');
  const lower = allText.toLowerCase();

  const terms: Array<{ term: string; weight: number }> = [];

  // Primary mood at highest weight
  const primaryMood = scene.moodKeywords[0];

  // Look for a scene event to build a compound term
  const matchedEvent = Object.keys(SCENE_EVENT_KEYWORDS).find(kw => lower.includes(kw));

  if (matchedEvent && primaryMood) {
    terms.push({ term: `${primaryMood} ${matchedEvent}`, weight: 1.3 });
  } else if (matchedEvent) {
    terms.push({ term: matchedEvent, weight: 1.3 });
  } else if (primaryMood) {
    terms.push({ term: primaryMood, weight: 1.3 });
  }

  // Secondary mood keyword
  const secondaryMood = scene.moodKeywords[1];
  if (secondaryMood) {
    terms.push({ term: secondaryMood, weight: 1.2 });
  }

  // Key action verb from scene text
  const matchedAction = Object.keys(ACTION_KEYWORDS).find(kw => lower.includes(kw));
  if (matchedAction) {
    terms.push({ term: matchedAction, weight: 1.2 });
  }

  // Dynamics (body language / relational emphasis)
  const matchedDyn = Object.keys(DYNAMICS_KEYWORDS).find(kw => lower.includes(kw));
  if (matchedDyn) {
    terms.push({ term: matchedDyn, weight: 1.2 });
  }

  // Emotional state
  const matchedEmotion = Object.keys(DY_EMOTION_KEYWORDS).find(kw => lower.includes(kw));
  if (matchedEmotion) {
    terms.push({ term: matchedEmotion, weight: 1.2 });
  }

  // Cap at 5 terms (~10-15 words total)
  const finalTerms = terms.slice(0, 5);
  if (finalTerms.length === 0) return prompt;

  const weightPhrase = finalTerms
    .map(({ term, weight }) => `(${term}:${weight})`)
    .join(', ');

  // Insert BEFORE the ◉ scene:: line (between \n and ◉)
  return prompt.replace(
    /\n(\u25C9 scene::)/,
    `\n${weightPhrase},\n$1`,
  );
}
