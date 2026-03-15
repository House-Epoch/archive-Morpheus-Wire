/**
 * Glyph Entity Extractor — Keyword-based entity field extraction
 *
 * Extracts character appearance (hair, build, clothing), location types,
 * props, and time period from script text using regex + keyword matching.
 * Maps directly to glyph-domain vocabulary.
 *
 * NO LLM dependency — pure pattern matching.
 */

// ─── Keyword vocabularies mapped to glyph domains ───────────────────────────

export const HAIR_LENGTH: Record<string, string> = {
  long: "long",
  flowing: "long",
  "past shoulders": "long",
  short: "short",
  cropped: "short",
  "close-cropped": "short",
  buzz: "buzz",
  shaved: "buzz",
  bald: "buzz",
  medium: "medium",
  shoulder: "medium",
  "shoulder-length": "medium",
  waist: "very_long",
  "waist-length": "very_long",
};

export const HAIR_STYLE: Record<string, string> = {
  curly: "curly",
  curls: "curly",
  ringlets: "curly",
  straight: "straight",
  sleek: "straight",
  flat: "straight",
  wavy: "wavy",
  waves: "wavy",
  tousled: "wavy",
  braided: "braided",
  braid: "braided",
  plaited: "braided",
  bun: "bun",
  knotted: "bun",
  topknot: "bun",
  flowing: "flowing",
  windswept: "flowing",
  loose: "flowing",
};

export const HAIR_COLOR: Record<string, string> = {
  black: "black",
  dark: "black",
  jet: "black",
  raven: "black",
  brown: "brown",
  brunette: "brown",
  chestnut: "brown",
  blonde: "yellow",
  blond: "yellow",
  golden: "yellow",
  fair: "yellow",
  red: "red",
  ginger: "red",
  auburn: "auburn",
  copper: "auburn",
  grey: "grey",
  gray: "grey",
  silver: "grey",
  white: "white",
};

export const BUILD_KEYWORDS: Record<string, string> = {
  tall: "tall",
  towering: "tall",
  elongated: "tall",
  heavy: "heavy",
  stocky: "heavy",
  broad: "heavy",
  massive: "heavy",
  imposing: "heavy",
  thick: "heavy",
  burly: "heavy",
  slender: "slender",
  thin: "slender",
  wiry: "slender",
  lean: "slender",
  narrow: "slender",
  slight: "slender",
  gaunt: "slender",
  athletic: "athletic",
  toned: "athletic",
  muscular: "athletic",
  fit: "athletic",
  petite: "petite",
  small: "petite",
  delicate: "petite",
  average: "average",
};

export const SKIN_KEYWORDS: Record<string, string> = {
  pale: "pale",
  porcelain: "pale",
  fair: "pale",
  light: "light",
  "light-skinned": "light",
  olive: "medium",
  tan: "medium",
  golden: "medium",
  dark: "dark",
  "deep brown": "dark",
  ebony: "dark",
  weathered: "weathered",
  "sun-worn": "weathered",
  rough: "weathered",
  lined: "weathered",
  aged: "weathered",
};

export const CLOTHING_KEYWORDS: Record<string, string> = {
  suit: "suit",
  suited: "suit",
  tuxedo: "suit",
  jacket: "jacket",
  blazer: "jacket",
  coat: "jacket",
  dress: "gown",
  gown: "gown",
  "evening dress": "gown",
  robe: "robe",
  robes: "robe",
  shirt: "shirt",
  "button-down": "shirt",
  uniform: "uniform",
  fatigues: "uniform",
  armor: "armor",
  armour: "armor",
  chainmail: "armor",
  cloak: "cloak",
  cape: "cloak",
  vest: "vest",
  waistcoat: "vest",
  boots: "boots",
  boot: "boots",
  hat: "hat",
  cap: "hat",
  helmet: "hat",
  gloves: "gloves",
  gauntlets: "gloves",
  leather: "leather",
  jeans: "pants",
  trousers: "pants",
  pants: "pants",
};

export const CLOTHING_STYLE: Record<string, string> = {
  formal: "formal",
  tailored: "formal",
  pressed: "formal",
  elegant: "formal",
  casual: "casual",
  relaxed: "casual",
  everyday: "casual",
  military: "military",
  tactical: "military",
  combat: "military",
  vintage: "vintage",
  retro: "vintage",
  period: "vintage",
  punk: "punk",
  ripped: "punk",
  studded: "punk",
  gothic: "gothic",
  dark: "gothic",
  western: "western",
  cowboy: "western",
  denim: "western",
  minimalist: "minimalist",
  clean: "minimalist",
  understated: "minimalist",
};

export const PROP_KEYWORDS: Record<string, string> = {
  sword: "long_blade",
  blade: "long_blade",
  saber: "long_blade",
  knife: "utility_knife",
  dagger: "utility_knife",
  gun: "device",
  pistol: "device",
  rifle: "device",
  weapon: "device",
  bow: "bow",
  arrow: "bow",
  staff: "staff",
  cane: "staff",
  "walking stick": "staff",
  lantern: "lantern",
  torch: "lantern",
  lamp: "lantern",
  key: "key",
  keys: "key",
  map: "map",
  chart: "map",
  compass: "compass",
  rope: "rope",
  chain: "rope",
  ring: "ring",
  signet: "ring",
  amulet: "amulet",
  pendant: "amulet",
  necklace: "amulet",
  book: "book",
  tome: "book",
  journal: "book",
  diary: "book",
  coin: "coin",
  coins: "coin",
  money: "coin",
  cash: "coin",
  contract: "letter",
  document: "letter",
  paper: "letter",
  letter: "letter",
  note: "letter",
  photograph: "letter",
  photo: "letter",
  photos: "letter",
};

export const LOCATION_TYPE: Record<string, string> = {
  bar: "interior",
  office: "interior",
  room: "interior",
  house: "interior",
  building: "interior",
  lobby: "interior",
  theatre: "interior",
  theater: "interior",
  studio: "interior",
  penthouse: "interior",
  headquarters: "interior",
  center: "interior",
  conference: "interior",
  street: "city",
  city: "city",
  strip: "city",
  boulevard: "city",
  urban: "city",
  downtown: "city",
  market: "city",
  forest: "forest",
  woods: "forest",
  trees: "forest",
  jungle: "forest",
  mountain: "mountain",
  cliff: "mountain",
  peak: "mountain",
  desert: "desert",
  sand: "desert",
  arid: "desert",
  ash: "desert",
  ocean: "ocean",
  sea: "ocean",
  beach: "ocean",
  shore: "ocean",
  cave: "cave",
  cavern: "cave",
  underground: "cave",
  field: "field",
  meadow: "field",
  grassland: "field",
  plains: "field",
  ruins: "ruins",
  rubble: "ruins",
  crumbling: "ruins",
};

export const ERA_KEYWORDS: Record<string, string> = {
  "1950s": "modern",
  "1955": "modern",
  "1960s": "modern",
  "1969": "modern",
  "1970s": "modern",
  "1976": "modern",
  "1980s": "modern",
  "1980": "modern",
  "1990s": "modern",
  "2000s": "modern",
  present: "modern",
  modern: "modern",
  contemporary: "modern",
  medieval: "medieval",
  "middle ages": "medieval",
  castle: "medieval",
  ancient: "ancient",
  roman: "ancient",
  greek: "ancient",
  renaissance: "renaissance",
  victorian: "industrial",
  industrial: "industrial",
  steam: "industrial",
  future: "future",
  "sci-fi": "future",
  futuristic: "future",
  "post-apocalyptic": "post_apocalyptic",
  wasteland: "post_apocalyptic",
};

export const MATERIAL_KEYWORDS: Record<string, string> = {
  leather: "leather",
  leathery: "leather",
  silk: "silk",
  silky: "silk",
  linen: "linen",
  wool: "wool",
  woolen: "wool",
  woollen: "wool",
  cotton: "cotton",
  metal: "metal",
  metallic: "metal",
  steel: "metal",
  iron: "metal",
  brass: "metal",
  stone: "stone",
  concrete: "stone",
  brick: "stone",
  marble: "stone",
  wood: "wood",
  wooden: "wood",
  timber: "wood",
  glass: "glass",
  crystal: "glass",
  fur: "fur",
  pelt: "fur",
  pelts: "fur",
  clay: "clay",
  ceramic: "clay",
  velvet: "velvet",
};

export const VOCAL_STYLE_KEYWORDS: Record<string, string> = {
  whispers: "whisper",
  whisper: "whisper",
  murmurs: "whisper",
  murmur: "whisper",
  shouts: "shout",
  shout: "shout",
  yells: "shout",
  yell: "shout",
  screams: "shout",
  gravelly: "gravelly",
  raspy: "gravelly",
  hoarse: "gravelly",
  booming: "booming",
  thunderous: "booming",
  resonant: "booming",
  warmly: "warm",
  "gentle voice": "warm",
  coldly: "cold",
  "icy tone": "cold",
  monotone: "monotone",
  deadpan: "monotone",
  "flat delivery": "monotone",
  sings: "singing",
  singing: "singing",
  chants: "singing",
  hums: "singing",
  stammers: "stutter",
  stutters: "stutter",
  hesitates: "stutter",
  stammer: "stutter",
  drawls: "drawl",
  drawl: "drawl",
  "voice breaks": "broken",
  "voice cracks": "broken",
  "broken voice": "broken",
  "silky voice": "silky",
  "smooth voice": "silky",
};

export const SPATIAL_CONTEXT_KEYWORDS: Record<string, string> = {
  facing: "facing",
  "face to face": "facing",
  "faces him": "facing",
  "faces her": "facing",
  "back to back": "back_to_back",
  "backs turned": "back_to_back",
  surrounded: "surrounded",
  encircled: "surrounded",
  "stands alone": "isolated",
  "alone in": "isolated",
  isolated: "isolated",
  elevated: "elevated",
  "above them": "elevated",
  "towers over": "elevated",
  below: "below",
  "kneels before": "below",
  "crouches below": "below",
  "leads the way": "leading",
  "steps ahead": "leading",
  cornered: "cornered",
  "backed into": "cornered",
  trapped: "cornered",
};

export const SCENE_DYNAMICS_KEYWORDS: Record<string, string> = {
  accelerates: "accelerate",
  quickens: "accelerate",
  rushes: "accelerate",
  slows: "decelerate",
  decelerates: "decelerate",
  "tense silence": "tension",
  "tension builds": "tension",
  release: "release",
  relief: "release",
  releases: "release",
  escalates: "escalate",
  "builds to": "escalate",
  climax: "climax",
  peaks: "climax",
  pinnacle: "climax",
  rhythmic: "rhythm",
  "steady rhythm": "rhythm",
  frantic: "chaos",
  chaotic: "chaos",
  pandemonium: "chaos",
  serenity: "calm",
  stillness: "calm",
  "crashes into": "impact",
  collision: "impact",
};

export const NARRATIVE_DEVICE_KEYWORDS: Record<string, string> = {
  flashback: "flashback",
  "flash back": "flashback",
  "memory fades": "flashback",
  foreshadow: "foreshadow",
  foreboding: "foreshadow",
  ominous: "foreshadow",
  parallel: "parallel",
  meanwhile: "parallel",
  simultaneously: "parallel",
  montage: "montage",
  "series of shots": "montage",
  voiceover: "voiceover",
  "voice over": "voiceover",
  "v.o.": "voiceover",
  narrates: "voiceover",
  memory: "memory",
  remembers: "memory",
  "in her mind": "memory",
  dream: "dream",
  nightmare: "dream",
  vision: "dream",
  reveal: "reveal",
  "it is revealed": "reveal",
  twist: "twist",
};

// ─── Data structures ────────────────────────────────────────────────────────

export interface EntityFields {
  name: string;
  entityType: string; // 'character', 'location', 'prop'
  hairLength: string | null;
  hairStyle: string | null;
  hairColor: string | null;
  build: string | null;
  skin: string | null;
  clothing: string[];
  clothingStyle: string | null;
  props: string[];
  locationType: string | null;
  era: string | null;
  ageDescriptor: string | null;
  materialContext: string[];
  vocalStyle: string | null;
  spatialContext: string | null;
  dynamics: string | null;
  narrativeDevice: string | null;
  rawDescription: string;
}

function createEntityFields(
  name: string,
  entityType: string
): EntityFields {
  return {
    name,
    entityType,
    hairLength: null,
    hairStyle: null,
    hairColor: null,
    build: null,
    skin: null,
    clothing: [],
    clothingStyle: null,
    props: [],
    locationType: null,
    era: null,
    ageDescriptor: null,
    materialContext: [],
    vocalStyle: null,
    spatialContext: null,
    dynamics: null,
    narrativeDevice: null,
    rawDescription: "",
  };
}

// ─── Extraction ──────────────────────────────────────────────────────────────

/** Find first matching keyword in text from vocabulary. */
export function searchKeywords(
  text: string,
  vocab: Record<string, string>
): string | null {
  const lower = text.toLowerCase();
  for (const [keyword, value] of Object.entries(vocab)) {
    if (lower.includes(keyword)) {
      return value;
    }
  }
  return null;
}

/** Find all matching keywords in text from vocabulary. */
export function searchAllKeywords(
  text: string,
  vocab: Record<string, string>
): string[] {
  const lower = text.toLowerCase();
  const found: string[] = [];
  const seen = new Set<string>();
  for (const [keyword, value] of Object.entries(vocab)) {
    if (lower.includes(keyword) && !seen.has(value)) {
      found.push(value);
      seen.add(value);
    }
  }
  return found;
}

/** Get text surrounding all mentions of a character name. */
export function getCharacterContext(
  name: string,
  text: string,
  window: number = 300
): string {
  const contexts: string[] = [];
  const lowerText = text.toLowerCase();
  const lowerName = name.toLowerCase();
  let pos = 0;
  while (pos < lowerText.length) {
    const idx = lowerText.indexOf(lowerName, pos);
    if (idx === -1) break;
    const start = Math.max(0, idx - window);
    const end = Math.min(text.length, idx + name.length + window);
    contexts.push(text.slice(start, end));
    pos = idx + name.length;
  }
  return contexts.join(" ");
}

/** Extract appearance fields for a character from surrounding text. */
export function extractCharacterFields(
  name: string,
  text: string
): EntityFields {
  const entity = createEntityFields(name, "character");

  // Find text near character mentions for context
  const context = getCharacterContext(name, text);
  entity.rawDescription = context.slice(0, 500);

  entity.hairLength = searchKeywords(context, HAIR_LENGTH);
  entity.hairStyle = searchKeywords(context, HAIR_STYLE);
  entity.hairColor = searchKeywords(context, HAIR_COLOR);
  entity.build = searchKeywords(context, BUILD_KEYWORDS);
  entity.skin = searchKeywords(context, SKIN_KEYWORDS);
  entity.clothing = searchAllKeywords(context, CLOTHING_KEYWORDS);
  entity.clothingStyle = searchKeywords(context, CLOTHING_STYLE);
  entity.props = searchAllKeywords(context, PROP_KEYWORDS);
  entity.era = searchKeywords(text, ERA_KEYWORDS);

  // Age detection
  const escapedName = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const agePattern = new RegExp(
    `${escapedName}.*?(\\b\\d{1,3}\\s*[-\u2013]\\s*year|\\b(?:young|old|elderly|teenage|middle-aged|seventy|sixty|fifty|forty|thirty|twenty)\\b)`,
    "is"
  );
  const ageMatch = text.match(agePattern);
  if (ageMatch) {
    entity.ageDescriptor = ageMatch[1].trim();
  }

  entity.materialContext = searchAllKeywords(context, MATERIAL_KEYWORDS);
  entity.vocalStyle = searchKeywords(context, VOCAL_STYLE_KEYWORDS);
  entity.spatialContext = searchKeywords(context, SPATIAL_CONTEXT_KEYWORDS);
  entity.dynamics = searchKeywords(text, SCENE_DYNAMICS_KEYWORDS);
  entity.narrativeDevice = searchKeywords(text, NARRATIVE_DEVICE_KEYWORDS);

  return entity;
}

/** Extract location type and era from text. */
export function extractLocationFields(
  location: string,
  text: string
): EntityFields {
  const entity = createEntityFields(location, "location");
  entity.locationType = searchKeywords(location + " " + text, LOCATION_TYPE);
  entity.era = searchKeywords(text, ERA_KEYWORDS);
  entity.props = searchAllKeywords(text, PROP_KEYWORDS);
  return entity;
}

/** Extract fields for all characters and locations. */
export function extractAllEntities(
  text: string,
  characters: string[],
  locations: string[]
): Record<string, EntityFields> {
  const entities: Record<string, EntityFields> = {};

  for (const char of characters) {
    entities[char] = extractCharacterFields(char, text);
  }

  for (const loc of locations) {
    entities[loc] = extractLocationFields(loc, text);
  }

  return entities;
}
