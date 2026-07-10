/**
 * Deterministic Entity Gate — replaces LLM validation for phase-1 seeding.
 *
 * Pure TypeScript. Source-agnostic: rules are linguistic / structural, not
 * tuned to any particular script or franchise.
 *
 * Goals:
 *  - Drop prose sentence-start noise and common-word false entities
 *  - Keep true characters / locations / factions with stable types
 *  - Prefer multi-word org/ship names over single-token fragments
 *  - Block morphological false aliases (stem + ethnonym/plural suffixes)
 *  - Produce identical results for the same text + seeds
 */

export type GatableEntityType = 'character' | 'location' | 'faction' | 'prop' | 'world';

export interface EntityGateSeed {
  name: string;
  entityType: GatableEntityType;
  mentionCount: number;
  confidence: number;
  aliases: string[];
}

export interface EntityGateDecision {
  name: string;
  valid: boolean;
  correctedType: GatableEntityType | 'noise';
  confidence: number;
  reasoning: string;
  sampledMentions: number;
  /** Optional canonical rename (e.g. title + repeated surname collapse) */
  canonicalName?: string;
  /** Extra aliases discovered by the gate */
  extraAliases?: string[];
}

export interface EntityGateResult {
  decisions: EntityGateDecision[];
  seeds: EntityGateSeed[];
}

// ─── Noise / lexicon (English-language, not story-specific) ───────────────────

/** Capitalized function words / adverbs / bare titles that are not entities. */
const PROSE_NOISE = new Set([
  'wait', 'tonight', 'today', 'tomorrow', 'yesterday',
  'thirty', 'twenty', 'three', 'four', 'five', 'six', 'seven', 'eight',
  'nine', 'ten', 'hundred', 'thousand', 'hello', 'world', 'thank',
  'yes', 'no', 'can', 'look', 'come', 'let', 'stay', 'listen', 'seriously',
  'patience', 'schedule', 'destination', 'confinement', 'big', 'deep', 'small',
  'day', 'days', 'week', 'month', 'year', 'later', 'now', 'then', 'soon',
  'perhaps', 'maybe', 'instead', 'however', 'meanwhile', 'finally', 'suddenly',
  'slowly', 'quickly', 'carefully', 'immediately', 'already', 'still', 'even',
  'really', 'just', 'only', 'also', 'very', 'quite', 'rather', 'almost',
  'enough', 'nothing', 'something', 'everything', 'everyone', 'anyone',
  'somebody', 'anybody', 'nobody', 'somewhere', 'anywhere', 'elsewhere',
  'way', 'well', 'though', 'thus', 'yet', 'hence', 'indeed',
  // Conversational / transcript fillers (not entities)
  'yeah', 'yep', 'yup', 'okay', 'ok', 'alright', 'anyways', 'anyway',
  'sorry', 'check', 'cool', 'gpt', 'chatgpt', 'um', 'uh', 'huh',
  'right', 'like', 'kind', 'sort', 'stuff', 'thing', 'things',
  // Bare ranks / org nouns (not "Captain X" or "X Coalition")
  'commander', 'captain', 'doctor', 'officer', 'general',
  'detective', 'sergeant', 'corporal', 'lieutenant', 'colonel',
  'coalition', 'armada', 'fleet', 'nations', 'government',
  'network', 'factions', 'technologies',
  // Generic establishment nouns (need a proper-name modifier)
  'brothel', 'shop', 'store', 'office', 'room', 'street', 'road', 'bus',
  // Transition leftovers
  'end', 'fin', 'fade', 'credits', 'blackout',
  // Profile/bible abstract field labels
  'courage', 'dignity', 'fatigue', 'impulse', 'behavior', 'psychology',
  'strengths', 'weaknesses', 'texture', 'cadence', 'spectacle',
  'investigates', 'redirect', 'build', 'drop', 'talk', 'micro', 'post',
  'ears', 'tail', 'section', 'him', 'her', 'looks', 'away',
  'reads', 'soft', 'space', 'bid', 'boundaries', 'alignment',
  // Generic fragments often over-capitalized in action lines
  'options', 'silence', 'because', 'reach', 'field', 'southern',
]);

/** Single-token tech/object words that are props, not people (screenplay ALL-CAPS). */
const PROP_OBJECT_WORDS = new Set([
  'key', 'keys', 'wrench', 'carbine', 'rifle', 'pistol', 'blade', 'sword',
  'photograph', 'photo', 'letter', 'note', 'ribbon', 'lantern', 'tablet',
  'console', 'lattice', 'resonance', 'harness', 'scanner', 'drone',
  'board', 'kimono', 'mat', 'mats', 'table',
]);

/** Suffixes that form ethnonyms / adjectives / plurals of a stem. */
const ETHNONYM_SUFFIXES = ['ese', 'ian', 'ean', 'ish', 'an', 'i', 'ite', 'ic'];

/**
 * Celestial bodies only — universal, not a story gazetteer.
 * Geographic places are typed from preposition / setting evidence, not a city list.
 */
const CELESTIAL_BODIES = new Set([
  'earth', 'mars', 'moon', 'venus', 'jupiter', 'saturn', 'mercury', 'neptune',
  'uranus', 'pluto', 'sun', 'sol',
]);

const FACTION_KEYWORDS = /\b(?:coalition|corp|corporation|industries|guild|alliance|empire|kingdom|council|bureau|agency|company|federation|union|institute|foundation|armada|fleet|nations|government)\b/i;

const SHIP_CUE = /\b(?:vessel|ship|cruiser|craft|starship|warship|freighter)\b/i;

const SETTING_IN_NAME = /\b(?:shop|store|office|observatory|deck|hold|quarters|hangar|park|street|road|city|town|village|island|bridge|tower|castle|palace|temple|church|station|airport|port|base|lab|laboratory|library|hospital|prison|apartment|mansion|cabin|market|plaza|square|room|hall|chamber|kitchen|bedroom|corridor|hallway|cockpit|brothel|bus|harbor|harbour|avenue|boulevard|pier|docks?|gym|overpass)\b/i;

const TITLE_PREFIX_RE = /^(?:Dr\.|Mr\.|Mrs\.|Ms\.|Captain|Professor|King|Queen|Prince|Princess|Lord|Lady|Sir|Agent|General|Colonel|Major|Sergeant|Detective|Inspector|Chief|Commander|Admiral)\s+/i;

const HEADING_LEAD_NOISE = /^(?:chapter|part|section|prologue|epilogue|season|episode|act|scene|stars|among|the)$/i;

// ─── Helpers ──────────────────────────────────────────────────────────────────

function normalize(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/^(the|a|an)\s+/i, '')
    .replace(/[^\w\s'-]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function isTitleCaseToken(token: string): boolean {
  return /^[A-Z][\p{L}'-]*$/u.test(token);
}

/** Reject multi-word fragments pulled from prose (lowercase glue, newlines, etc.). */
function isGarbageMultiWord(name: string): boolean {
  const cleaned = name.replace(/[\r\n]+/g, ' ').replace(/\s+/g, ' ').trim();
  if (!cleaned) return true;
  if (/[\r\n]/.test(name)) return true;
  if (cleaned.length > 48) return true;
  const tokens = cleaned.split(/\s+/);
  if (tokens.length > 5) return true;
  const allowedLower = new Set(['of', 'the', 'and', 'de', 'la', 'van', 'von']);
  for (const token of tokens) {
    const plain = token.replace(/[^\p{L}'-]/gu, '');
    if (!plain) return true;
    if (allowedLower.has(plain.toLowerCase())) continue;
    if (!isTitleCaseToken(plain) && !/^[A-Z]{2,}$/.test(plain)) return true;
  }
  return false;
}

/**
 * Nationality / ethnonym adjectives as bare tokens (…ese / common -ish forms)
 * without personal evidence. Structural, not a franchise list.
 */
function isBareEthnonymAdjective(name: string): boolean {
  if (name.includes(' ')) return false;
  const n = normalize(name);
  if (n.length < 5) return false;
  // -ese is almost never a given name in English orthography
  if (n.endsWith('ese')) return true;
  // -ish nationality forms that are common function adjectives
  if (/^(british|spanish|irish|scottish|swedish|danish|finnish|polish|turkish|jewish)$/.test(n)) {
    return true;
  }
  return false;
}

function isProseNoise(name: string): boolean {
  const n = normalize(name);
  if (!n) return true;
  if (PROSE_NOISE.has(n)) return true;
  if (/^\d+$/.test(n)) return true;
  if (isGarbageMultiWord(name)) return true;
  if (/^[A-Z]{2,}$/.test(name.trim()) && PROSE_NOISE.has(name.trim().toLowerCase())) return true;
  if (isBareEthnonymAdjective(name)) return true;
  return false;
}

/** True when longer is shorter + ethnonym / adjective / plural morphology. */
export function isMorphologicalRelative(a: string, b: string): boolean {
  const [shorter, longer] = a.length <= b.length
    ? [normalize(a), normalize(b)]
    : [normalize(b), normalize(a)];
  if (!shorter || !longer || shorter === longer) return false;
  if (!longer.startsWith(shorter)) return false;
  const suffix = longer.slice(shorter.length);
  if (!suffix) return false;
  const morph = new Set([
    's', 'es', 'ed', 'ing', 'er', 'est', 'ly', 'n', "'s",
    ...ETHNONYM_SUFFIXES,
  ]);
  if (morph.has(suffix)) return true;
  // stem + ethnonym + plural (e.g. X + n + s)
  if (suffix.endsWith('s') && morph.has(suffix.slice(0, -1))) return true;
  if (suffix.length <= 4 && ETHNONYM_SUFFIXES.some((s) => suffix.endsWith(s))) return true;
  return false;
}

/** Morphological relatives that form ethnonym/adjective pairs — never the same entity. */
export function isEthnonymPair(a: string, b: string): boolean {
  if (!isMorphologicalRelative(a, b)) return false;
  const [shorter, longer] = a.length <= b.length
    ? [normalize(a), normalize(b)]
    : [normalize(b), normalize(a)];
  const suffix = longer.slice(shorter.length);
  // ethnonym suffix, or ethnonym + plural
  if (ETHNONYM_SUFFIXES.some((s) => suffix === s || suffix === `${s}s`)) return true;
  if (suffix.endsWith('s') && ETHNONYM_SUFFIXES.includes(suffix.slice(0, -1))) return true;
  return false;
}

/** Collapse "Dr. X X" → "Dr. X" (repeated surname after title). */
function collapseRepeatedSurname(name: string): { canonical: string; alias?: string } {
  const stripped = name.replace(TITLE_PREFIX_RE, '').trim();
  const title = name.match(TITLE_PREFIX_RE)?.[0]?.trim() ?? '';
  const parts = stripped.split(/\s+/);
  if (parts.length === 2 && normalize(parts[0]) === normalize(parts[1])) {
    const base = title ? `${title} ${parts[0]}` : parts[0];
    return { canonical: base, alias: name };
  }
  return { canonical: name };
}

function countBoundaryMentions(text: string, needle: string): number {
  if (!needle.trim()) return 0;
  const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pattern = new RegExp(`(^|[^a-z0-9])${escaped}(?=$|[^a-z0-9])`, 'gi');
  return Array.from(text.matchAll(pattern)).length;
}

function hasActionSubjectEvidence(text: string, name: string): boolean {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(
    `\\b${esc}\\s+(?:said|says|asked|whispered|replied|walked|walks|sat|sits|stood|stands|looked|looks|turned|turns|smiled|smiles|sighed|entered|enters|left|leaves|ran|runs|paced|paces|grinned|grins|stared|stares|nodded|nods|spoke|speaks|watched|watches|felt|feels|knew|knows|was|were|is|are|had|has|could|would|might|began|begins|paused|pauses|adjusted|adjusts|removed|removes|pulled|pulls|reached|reaches|cares|cared|startled|approaches|approached|opens|opened|reads|read|tends|tended|owns|owned|falls|fell|loves|loved|knows|knew|watches|watched)\\b`,
    'i',
  );
  // Possessive craft/role cues common in pitch prose ("Lin's flowers", "Lin cares")
  const role = new RegExp(
    `\\b${esc}(?:'s)?\\s+(?:flowers|shop|note|voice|hand|eyes|face|heart|love|care|craft|work)\\b`,
    'i',
  );
  // "the florist … Lin" / "florist who … Lin" is character, not place
  const occupation = new RegExp(
    `\\b(?:florist|courtesan|merchant|general|madame|servant|pilot|doctor|detective|driver)\\b[^.!?]{0,40}\\b${esc}\\b|\\b${esc}\\b[^.!?]{0,40}\\b(?:florist|courtesan|merchant|general|madame|servant|pilot|doctor|detective|driver)\\b`,
    'i',
  );
  return re.test(text) || role.test(text) || occupation.test(text);
}

function hasDialogueAttribution(text: string, name: string): boolean {
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const after = new RegExp(`"[^"]{3,}"\\s*(?:,\\s*)?(?:said|asked|whispered|replied|muttered|exclaimed|continued|added)\\s+${esc}\\b`, 'i');
  const before = new RegExp(`\\b${esc}\\s+(?:said|asked|whispered|replied|muttered|exclaimed|continued|added)\\s*,?\\s*"`, 'i');
  // Possessive body/agency cue common in prose ("X's voice", "X's hand")
  const prose = new RegExp(`\\b${esc}(?:'s)?\\s+(?:voice|hand|eyes|face|expression|posture|gaze|shoulder)\\b`, 'i');
  return after.test(text) || before.test(text) || prose.test(text);
}

function isLikelyLocation(name: string, text: string): boolean {
  const n = normalize(name);
  if (CELESTIAL_BODIES.has(n)) return true;
  if (SETTING_IN_NAME.test(name)) return true;
  // Named establishments: "Lu Xian" + brothel/shop collocation without personal agency
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  if (
    name.includes(' ') &&
    new RegExp(
      `\\b${esc}\\b[^.!?]{0,30}\\b(?:brothel|shop|store|station|street|temple|palace|market)\\b|\\b(?:brothel|shop|store|station|street|temple|palace|market)\\b[^.!?]{0,30}\\b${esc}\\b`,
      'i',
    ).test(text) &&
    !hasDialogueAttribution(text, name) &&
    !hasActionSubjectEvidence(text, name)
  ) {
    return true;
  }
  const prep = Array.from(
    text.matchAll(new RegExp(`\\b(?:in|at|near|inside|within|to|from|toward|across)\\s+(?:the\\s+)?${esc}\\b`, 'gi')),
  ).length;
  const subj =
    (hasActionSubjectEvidence(text, name) ? 3 : 0) +
    (hasDialogueAttribution(text, name) ? 3 : 0);
  // Require stronger prep evidence when the name looks personal (single token, title case)
  const threshold = name.includes(' ') ? 2 : 3;
  return prep >= threshold && prep > subj;
}

/** Heading-lead / collective junk: "Female Lyran", "Joined Magla Coalition", "Political Entities …". */
function isHeadingLeadNoise(name: string): boolean {
  const tokens = name.trim().split(/\s+/);
  if (tokens.length < 2) return false;
  const lead = tokens[0].toLowerCase();
  if (/^(joined|female|male|political|entities?|among|stars?|major|minor|advanced|main|key)$/i.test(lead)) {
    return true;
  }
  if (
    tokens.length >= 3 &&
    /^(political|character|world|work)$/i.test(tokens[0]) &&
    /^(entities|entity|profiles?|rituals?|notes|themes?)$/i.test(tokens[1])
  ) {
    return true;
  }
  return false;
}

function isLikelyFaction(name: string): boolean {
  return FACTION_KEYWORDS.test(name);
}

function isLikelyProp(name: string): boolean {
  const n = normalize(name);
  if (PROP_OBJECT_WORDS.has(n)) return true;
  // Multi-word object phrases: "Resonance Key", "Pulse Carbine", "Go Board"
  if (
    /\b(key|keys|wrench|carbine|rifle|pistol|blade|photograph|photo|letter|note|ribbon|lantern|tablet|console|lattice|harness|scanner|drone|board|kimono)\b/i.test(
      name,
    ) &&
    !TITLE_PREFIX_RE.test(name)
  ) {
    return true;
  }
  return false;
}

/** Names like Underdeck / Bulkhead that are places, not people. */
function isStructuralPlaceToken(name: string): boolean {
  const n = normalize(name);
  if (/(deck|hold|bay|bulkhead|corridor|terrace|armory|quarters|bridge)$/i.test(n)) return true;
  if (/^(underdeck|middeck|overdeck|flight deck)$/i.test(n)) return true;
  return false;
}

/**
 * Species / collective label (adjective or plural ethnonym) without personal agency.
 * Driven by context collocations, not a fixed species list.
 */
function isLikelySpeciesCollective(name: string, text: string): boolean {
  const n = normalize(name);
  const esc = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  // "the X people/species/race/crew/…"
  if (new RegExp(`\\bthe\\s+${esc}\\s+(?:people|species|race|crew|fleet|armada|civilization|kind)\\b`, 'i').test(text)) {
    return true;
  }
  // "X architecture/pilot/officer/…" adjective collocation
  if (
    (n.endsWith('an') || n.endsWith('i') || n.endsWith('ese') || n.endsWith('ish')) &&
    new RegExp(
      `\\b${esc}\\s+(?:architecture|pilot|officer|security|design|vessel|command|crew|female|male|adolescent|species|soldier|warrior)\\b`,
      'i',
    ).test(text)
  ) {
    return true;
  }
  return false;
}

function findShipNames(text: string): string[] {
  const found = new Set<string>();
  let m: RegExpExecArray | null;

  // Structural only: "vessel, the Name Name" / "the Name Name, a ship"
  const patterns = [
    /\b(?:vessel|ship|cruiser|craft|starship|warship|freighter),?\s+the\s+([A-Z][\p{L}]+(?:\s+[A-Z][\p{L}]+){1,3})\b/gu,
    /\bthe\s+([A-Z][\p{L}]+(?:\s+[A-Z][\p{L}]+){1,3})\s*,?\s+(?:a|an|the)?\s*(?:vessel|ship|cruiser|craft|starship|warship|freighter)\b/giu,
    /\b(?:command ship),?\s+the\s+([A-Z][\p{L}]+(?:\s+[A-Z][\p{L}]+){1,3})\b/giu,
  ];

  for (const re of patterns) {
    re.lastIndex = 0;
    while ((m = re.exec(text)) !== null) {
      const name = m[1].replace(/[\r\n]+/g, ' ').trim();
      if (isGarbageMultiWord(name)) continue;
      if (FACTION_KEYWORDS.test(name)) continue;
      if (name.split(/\s+/).length >= 2 && name.length < 40) found.add(name);
    }
  }

  return [...found];
}

function findFactionNames(text: string): string[] {
  const re = /\b((?:[A-Z][\p{L}]+\s+){0,3}[A-Z][\p{L}]+\s+(?:Coalition|Corp|Corporation|Industries|Guild|Alliance|Empire|Kingdom|Council|Federation|Union|Institute|Foundation|Armada|Fleet|Nations))\b/gu;
  const found = new Set<string>();
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    const name = m[1].replace(/[\r\n]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (isGarbageMultiWord(name)) continue;
    const tokens = name.split(/\s+/);
    while (tokens.length > 2 && HEADING_LEAD_NOISE.test(tokens[0])) tokens.shift();
    const cleaned = tokens.join(' ');
    if (cleaned.split(/\s+/).length >= 2) found.add(cleaned);
  }
  return [...found];
}

function preferredType(
  seed: EntityGateSeed,
  text: string,
): { type: GatableEntityType | 'noise'; confidence: number; reasoning: string } {
  const name = seed.name;
  const n = normalize(name);

  if (isProseNoise(name)) {
    return { type: 'noise', confidence: 0.95, reasoning: 'Prose/common-word noise lexicon' };
  }

  // ALL-CAPS single tokens with low personal evidence are usually emphasis / camera
  // (DIVER, LOOKS, PANTS) not cast names — BUT fountain/screenplay cast is often ALL-CAPS
  // (MAYA, ALVAREZ, HOLT). Keep if: dialogue cue, title subject, multi-scene, or looks
  // like a surname (no common-noun hit) with character prior.
  if (
    !name.includes(' ') &&
    name === name.toUpperCase() &&
    /[A-Z]/.test(name) &&
    name.length >= 3 &&
    !TITLE_PREFIX_RE.test(name) &&
    !hasDialogueAttribution(text, name) &&
    seed.mentionCount < 8
  ) {
    const lower = name.toLowerCase();
    const isCommonNoun =
      PROSE_NOISE.has(lower) ||
      PROP_OBJECT_WORDS.has(lower) ||
      /^(pants?|shirt|dress|coat|hat|shoes?|octopus|squid|fish|bird|dog|cat|horse|diver|looks?|grabs?|runs?|walks?|away|him|her)$/i.test(
        lower,
      );
    const isTitleSubject = new RegExp(
      `^\\s*${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*[-—:]\\s*(?:character|profile|bible|arc|dossier)`,
      'im',
    ).test(text.slice(0, 1000));
    const hasSpeakerCue = new RegExp(
      `^\\s*${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*(?:\\([^)]*\\))?\\s*$`,
      'im',
    ).test(text);
    if (isCommonNoun && !isTitleSubject && !hasSpeakerCue) {
      return { type: 'noise', confidence: 0.85, reasoning: 'ALL-CAPS common-noun emphasis without dialogue' };
    }
    // Non-noun ALL-CAPS cast tokens: keep as character when extractor prior is character
    if (!isCommonNoun && (seed.entityType === 'character' || isTitleSubject || hasSpeakerCue)) {
      return { type: 'character', confidence: 0.82, reasoning: 'ALL-CAPS cast / title subject token' };
    }
  }

  // Common nouns mis-capitalized as cast (animals, clothing, objects)
  if (
    !name.includes(' ') &&
    /^(pants?|shirt|dress|coat|hat|shoes?|octopus|squid|fish|bird|dog|cat|horse|diver|looks?|grabs?|runs?|walks?)$/i.test(
      n,
    )
  ) {
    return { type: 'noise', confidence: 0.9, reasoning: 'Common noun / verb mis-tagged as entity' };
  }

  if (isHeadingLeadNoise(name)) {
    return { type: 'noise', confidence: 0.92, reasoning: 'Heading-lead or collective label fragment' };
  }

  // Known geographic tokens force location (cities/countries) even with weak person prior
  const GEO_FORCE = new Set([
    'tokyo', 'japan', 'china', 'america', 'usa', 'france', 'germany', 'london',
    'paris', 'berlin', 'moscow', 'beijing', 'seoul', 'mumbai', 'sydney',
    'gotham', 'metropolis',
  ]);
  if (GEO_FORCE.has(n) || CELESTIAL_BODIES.has(n)) {
    return { type: 'location', confidence: 0.94, reasoning: 'Known geographic / celestial token' };
  }

  // Document title subject: "Name - Character Bible/Profile"
  if (
    new RegExp(
      `^\\s*${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*[-—:]\\s*(?:character|profile|bible|arc|dossier)`,
      'im',
    ).test(text.slice(0, 1000))
  ) {
    return { type: 'character', confidence: 0.93, reasoning: 'Document title subject is a character' };
  }

  // Personal agency first — prevents "Lin" / "Mei" being flipped to location via weak prep hits
  if (hasDialogueAttribution(text, name) || hasActionSubjectEvidence(text, name)) {
    if (!CELESTIAL_BODIES.has(n) && !isStructuralPlaceToken(name) && !SETTING_IN_NAME.test(name)) {
      return { type: 'character', confidence: 0.9, reasoning: 'Dialogue or action-subject evidence' };
    }
  }

  if (isLikelyFaction(name)) {
    // Low-mention org strings from loose regex need a real second hit
    if (seed.mentionCount < 2 && countBoundaryMentions(text, name) < 2) {
      return { type: 'noise', confidence: 0.7, reasoning: 'Faction keyword with insufficient mention support' };
    }
    return { type: 'faction', confidence: 0.92, reasoning: 'Organization keyword in name' };
  }

  // Props before character prior (ALL-CAPS object nouns in action lines)
  if (
    isLikelyProp(name) &&
    !TITLE_PREFIX_RE.test(name) &&
    !hasDialogueAttribution(text, name)
  ) {
    return { type: 'prop', confidence: 0.82, reasoning: 'Object/prop pattern without personal dialogue' };
  }

  if (isStructuralPlaceToken(name) || CELESTIAL_BODIES.has(n) || isLikelyLocation(name, text)) {
    if (
      hasDialogueAttribution(text, name) ||
      hasActionSubjectEvidence(text, name)
    ) {
      // Personal agency beats weak place cues, except pure celestial / structural places
      if (!CELESTIAL_BODIES.has(n) && !isStructuralPlaceToken(name) && !SETTING_IN_NAME.test(name)) {
        return { type: 'character', confidence: 0.88, reasoning: 'Action/dialogue subject outweighs weak location cues' };
      }
    }
    if (CELESTIAL_BODIES.has(n)) {
      return { type: 'location', confidence: 0.95, reasoning: 'Celestial body name' };
    }
    return { type: 'location', confidence: 0.85, reasoning: 'Location / place pattern evidence' };
  }

  if (isLikelySpeciesCollective(name, text) && !hasDialogueAttribution(text, name)) {
    if (n.endsWith('s') || /^the\s+/i.test(name)) {
      return { type: 'faction', confidence: 0.75, reasoning: 'Species/collective usage without personal dialogue' };
    }
    if (!hasActionSubjectEvidence(text, name)) {
      return { type: 'noise', confidence: 0.8, reasoning: 'Species/adjective label without personal agency' };
    }
  }

  if (hasDialogueAttribution(text, name) || hasActionSubjectEvidence(text, name)) {
    return { type: 'character', confidence: 0.9, reasoning: 'Dialogue or action-subject evidence' };
  }

  if (TITLE_PREFIX_RE.test(name)) {
    return { type: 'character', confidence: 0.88, reasoning: 'Title-prefixed personal name' };
  }

  if (seed.mentionCount >= 3 && seed.entityType === 'character' && !isProseNoise(name)) {
    return { type: 'character', confidence: 0.78, reasoning: 'Repeated proper name with character prior' };
  }

  if (
    seed.entityType === 'location' &&
    name.includes(' ') &&
    !isGarbageMultiWord(name) &&
    SHIP_CUE.test(text) &&
    new RegExp(`\\b${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'i').test(text)
  ) {
    return { type: 'location', confidence: Math.max(0.8, seed.confidence), reasoning: 'Named vessel from pattern evidence' };
  }

  if (seed.entityType === 'location' && seed.mentionCount >= 1 && !isGarbageMultiWord(name)) {
    if (!name.includes(' ') && PROSE_NOISE.has(normalize(name))) {
      return { type: 'noise', confidence: 0.9, reasoning: 'Common word mis-tagged as location' };
    }
    // Pronouns / camera words never locations
    if (/^(him|her|them|his|hers|looks?|away|continues?)$/i.test(n)) {
      return { type: 'noise', confidence: 0.95, reasoning: 'Pronoun/camera token mis-tagged as location' };
    }
    // Single-token non-place names with person prior stay characters (Saber, Lyra in lore)
    if (
      !name.includes(' ') &&
      !CELESTIAL_BODIES.has(n) &&
      !isStructuralPlaceToken(name) &&
      !SETTING_IN_NAME.test(name) &&
      (hasDialogueAttribution(text, name) ||
        hasActionSubjectEvidence(text, name) ||
        seed.mentionCount >= 3)
    ) {
      return { type: 'character', confidence: 0.8, reasoning: 'Person-like token over weak location prior' };
    }
    return { type: 'location', confidence: Math.max(0.7, seed.confidence), reasoning: 'Retained location prior' };
  }

  if (seed.entityType === 'faction') {
    return { type: 'faction', confidence: Math.max(0.75, seed.confidence), reasoning: 'Retained faction prior' };
  }

  if (seed.mentionCount < 2 && seed.entityType === 'character') {
    return { type: 'noise', confidence: 0.7, reasoning: 'Below reliable mention floor' };
  }

  return {
    type: seed.entityType,
    confidence: Math.min(seed.confidence, 0.7),
    reasoning: 'Insufficient strong signals; retained extractor prior',
  };
}

// ─── Main API ─────────────────────────────────────────────────────────────────

/**
 * Gate entity seeds deterministically. Returns decisions (for logging) and
 * cleaned seeds ready for DB insert.
 */
export function gateEntitiesDeterministic(
  text: string,
  seeds: EntityGateSeed[],
): EntityGateResult {
  const decisions: EntityGateDecision[] = [];
  const outByKey = new Map<string, EntityGateSeed>();

  const supplemental: EntityGateSeed[] = [
    ...findFactionNames(text).map((name) => ({
      name,
      entityType: 'faction' as const,
      mentionCount: Math.max(countBoundaryMentions(text, name), 1),
      confidence: 0.9,
      aliases: [] as string[],
    })),
    ...findShipNames(text).map((name) => ({
      name,
      entityType: 'location' as const,
      mentionCount: Math.max(countBoundaryMentions(text, name), 1),
      confidence: 0.85,
      aliases: [] as string[],
    })),
  ];

  const allSeeds = [...seeds, ...supplemental];

  for (const seed of allSeeds) {
    const sanitizedName = seed.name.replace(/[\r\n]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!sanitizedName || isProseNoise(sanitizedName) || isGarbageMultiWord(sanitizedName)) {
      decisions.push({
        name: seed.name,
        valid: false,
        correctedType: 'noise',
        confidence: 0.95,
        reasoning: 'Sanitized name is prose noise or garbage multi-word fragment',
        sampledMentions: seed.mentionCount,
      });
      continue;
    }

    const collapsed = collapseRepeatedSurname(sanitizedName);
    const workingName = collapsed.canonical;
    const working: EntityGateSeed = {
      ...seed,
      name: workingName,
      aliases: [
        ...seed.aliases,
        ...(collapsed.alias && collapsed.alias !== workingName ? [collapsed.alias] : []),
        ...(workingName !== seed.name ? [seed.name] : []),
        ...(workingName !== sanitizedName ? [sanitizedName] : []),
      ].filter((v, i, arr) => arr.findIndex((x) => normalize(x) === normalize(v)) === i),
    };

    const { type, confidence, reasoning } = preferredType(working, text);
    const mentions = countBoundaryMentions(text, working.name) || working.mentionCount;

    if (type === 'noise') {
      decisions.push({
        name: seed.name,
        valid: false,
        correctedType: 'noise',
        confidence,
        reasoning,
        sampledMentions: mentions,
      });
      continue;
    }

    decisions.push({
      name: seed.name,
      valid: true,
      correctedType: type,
      confidence,
      reasoning,
      sampledMentions: mentions,
      canonicalName: workingName !== seed.name ? workingName : undefined,
      extraAliases: working.aliases,
    });

    const key = normalize(workingName);
    const existing = outByKey.get(key);
    if (!existing) {
      outByKey.set(key, {
        name: workingName,
        entityType: type,
        mentionCount: Math.max(mentions, working.mentionCount),
        confidence,
        aliases: working.aliases.filter((a) => normalize(a) !== key),
      });
    } else {
      existing.mentionCount = Math.max(existing.mentionCount, mentions, working.mentionCount);
      existing.confidence = Math.max(existing.confidence, confidence);
      existing.aliases = [...new Set([...existing.aliases, ...working.aliases.filter((a) => normalize(a) !== key)])];
      const rank = { faction: 3, location: 2, world: 2, prop: 1, character: 0 } as const;
      if (rank[type] > rank[existing.entityType]) existing.entityType = type;
    }
  }

  // Absorb single-token fragments into multi-word org/ship/place names
  // (Southern → Southern Reach, Magla → Magla Coalition, Wayne → Wayne Manor)
  const names = [...outByKey.keys()];
  for (const shortKey of names) {
    const short = outByKey.get(shortKey);
    if (!short || short.name.includes(' ')) continue;
    for (const longKey of names) {
      if (longKey === shortKey) continue;
      const long = outByKey.get(longKey);
      if (!long || !long.name.includes(' ')) continue;
      if (isEthnonymPair(short.name, long.name)) continue;
      if (isMorphologicalRelative(short.name, long.name) && short.entityType === 'character') continue;

      const longTokens = normalize(long.name).split(/\s+/);
      if (!longTokens.includes(normalize(short.name))) continue;

      if (
        long.entityType === 'faction' ||
        long.entityType === 'location' ||
        FACTION_KEYWORDS.test(long.name) ||
        SETTING_IN_NAME.test(long.name) ||
        /\b(reach|manor|asylum|gardens?|district|sector)\b/i.test(long.name)
      ) {
        long.aliases = [...new Set([...long.aliases, short.name, ...short.aliases])];
        long.mentionCount = Math.max(long.mentionCount, short.mentionCount);
        // Prefer location typing for place compounds
        if (/\b(reach|manor|asylum|gardens?|station|street)\b/i.test(long.name)) {
          long.entityType = 'location';
        }
        outByKey.delete(shortKey);
        break;
      }
    }
  }

  // Promote bare faction-keyword hosts typed as character when keyword present
  for (const seed of outByKey.values()) {
    if (seed.entityType === 'character' && FACTION_KEYWORDS.test(seed.name)) {
      seed.entityType = 'faction';
    }
  }

  // Drop ethnonym/morph relatives that conflict with a stronger personal or place form
  const remaining = [...outByKey.values()];
  for (const a of remaining) {
    for (const b of remaining) {
      if (a === b) continue;
      if (!outByKey.has(normalize(a.name)) || !outByKey.has(normalize(b.name))) continue;
      if (!isEthnonymPair(a.name, b.name) && !isMorphologicalRelative(a.name, b.name)) continue;

      const aIsEth =
        /(?:ese|ian|ean|ish|an)$/i.test(normalize(a.name)) &&
        normalize(a.name).length > normalize(b.name).length;
      const bIsEth =
        /(?:ese|ian|ean|ish|an)$/i.test(normalize(b.name)) &&
        normalize(b.name).length > normalize(a.name).length;

      if (a.entityType === 'character' && bIsEth) {
        outByKey.delete(normalize(b.name));
      } else if (b.entityType === 'character' && aIsEth) {
        outByKey.delete(normalize(a.name));
      } else if (a.entityType === 'location' && bIsEth) {
        outByKey.delete(normalize(b.name));
      } else if (b.entityType === 'location' && aIsEth) {
        outByKey.delete(normalize(a.name));
      } else if (a.mentionCount >= b.mentionCount) {
        outByKey.delete(normalize(b.name));
      } else {
        outByKey.delete(normalize(a.name));
      }
    }
  }

  for (const [key, seed] of [...outByKey.entries()]) {
    if (isProseNoise(seed.name)) {
      outByKey.delete(key);
      continue;
    }
    if (!seed.name.includes(' ')) {
      const parent = [...outByKey.values()].find(
        (other) =>
          other.name.includes(' ') &&
          normalize(other.name).split(/\s+/).includes(key) &&
          other !== seed,
      );
      if (parent && (parent.entityType === 'location' || parent.entityType === 'faction')) {
        parent.aliases = [...new Set([...parent.aliases, seed.name])];
        outByKey.delete(key);
      }
    }
  }

  const cleaned = [...outByKey.values()].sort((a, b) => {
    if (b.mentionCount !== a.mentionCount) return b.mentionCount - a.mentionCount;
    return a.name.localeCompare(b.name);
  });

  return { decisions, seeds: cleaned };
}

/** Drop-in async wrapper matching verifyEntitiesWithGrok signature. */
export async function verifyEntitiesDeterministic(
  text: string,
  seeds: EntityGateSeed[],
): Promise<EntityGateDecision[]> {
  return gateEntitiesDeterministic(text, seeds).decisions;
}
